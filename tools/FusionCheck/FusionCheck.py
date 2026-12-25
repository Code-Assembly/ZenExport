"""Fusion script: run ZenExport's real saves on test designs and write a report.

It loads its own copy of the code with its own settings, and refuses to save outside its
folder on the Desktop, so it can't touch your projects or the running add-in.
"""

import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import sys
import time
import traceback
import zipfile

import adsk.core
import adsk.fusion

REPOSITORY = Path(__file__).resolve().parents[2]
OUTPUT = Path.home() / "Desktop/ZenExportCheck"
OLD_PROJECT = Path.home() / "Desktop/ZenTest"
OLD_PROJECT_LIMIT = 300_000_000
BUTTONS = ("ZenExport_Cmd_v5", "ZenExport_ChooseDestination", "ZenExport_InsertPart", "ZenExport_Settings")
PACKAGE = "_zenexport_check"


def run(context):
    app = adsk.core.Application.get()
    try:
        check = Check(app)
        passed, total = check.run()
        app.userInterface.messageBox(f"{passed} of {total} checks passed.\n\nReport: {check.report}", "ZenExport check")
    except Exception:
        app.userInterface.messageBox("The check could not run:\n" + traceback.format_exc(), "ZenExport check")


class Skip(Exception):
    pass


def expect(condition, problem):
    if not condition:
        raise AssertionError(problem)


def load_addin():
    for name in list(sys.modules):
        if name.split(".")[0] == PACKAGE:
            del sys.modules[name]
    folder = REPOSITORY / "zenexport"
    spec = importlib.util.spec_from_file_location(PACKAGE, folder / "__init__.py",
                                                  submodule_search_locations=[str(folder)])
    package = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = package
    spec.loader.exec_module(package)
    return importlib.import_module(PACKAGE + ".addin")


def scripted_addin(module, state, workspace):
    """An add-in without buttons that takes its answers from lists instead of from the user."""

    class Scripted(module.ZenExportAddin):
        def __init__(self):
            previous = os.environ.get("ZENEXPORT_DATA_DIR")
            os.environ["ZENEXPORT_DATA_DIR"] = str(state)
            try:
                super().__init__(None)
            finally:
                if previous is None:
                    del os.environ["ZENEXPORT_DATA_DIR"]
                else:
                    os.environ["ZENEXPORT_DATA_DIR"] = previous
            self.log = logging.getLogger("zenexport-check")
            self.folders, self.texts, self.confirms, self.messages, self.picked = [], [], [], [], []
            self.memory.change({"open_folder": False, "ask_description": False})

        def find_project(self, design, cloud_file):
            return self.inside(super().find_project(design, cloud_file))

        def choose_new(self, document):
            return self.inside(super().choose_new(document))

        def inside(self, choice):
            if choice and workspace not in Path(choice[1]).resolve().parents:
                raise AssertionError(f"refused to save outside the check's folder: {choice[1]}")
            return choice

        def show(self, text):
            self.messages.append(text)

        def confirm(self, text):
            return self.answer(self.confirms, text)

        def ask(self, question, default=""):
            return self.answer(self.texts, question)

        def pick_folder(self, title):
            return self.answer(self.folders, title)

        def pick_parts(self):
            return self.picked

        def answer(self, answers, question):
            expect(answers, f"unexpected question: {question}")
            return answers.pop(0)

    return Scripted()


def triangles(path):
    """The corner points of a binary or text STL."""
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else -1
    if len(data) == 84 + 50 * count:
        return [struct.unpack_from("<3f", data, 84 + 50 * index + 12 + 12 * corner)
                for index in range(count) for corner in range(3)]
    return [tuple(map(float, line.split()[1:])) for line in data.decode("ascii", "replace").splitlines()
            if line.split()[:1] == ["vertex"]]


def size(path):
    points = triangles(path)
    expect(points, f"{path.name} has no triangles")
    return [round(max(axis) - min(axis), 2) for axis in zip(*points)]


def files(folder):
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*")
            if path.is_file() and path.name != ".DS_Store"}


def hashes(*folders):
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for folder in folders for path in folder.rglob("*") if path.is_file() and path.name != ".DS_Store"}


class Check:
    def __init__(self, app):
        self.app, self.ui = app, app.userInterface
        self.start_document = app.activeDocument
        self.documents = []
        OUTPUT.mkdir(parents=True, exist_ok=True)
        self.report = OUTPUT / "report.txt"
        self.report.write_text("", encoding="utf-8")
        self.work = (OUTPUT / time.strftime("run-%Y%m%d-%H%M%S")).resolve()
        self.work.mkdir()
        self.module = load_addin()
        self.log_file = self.work / "zenexport.log"
        log = logging.getLogger("zenexport-check")
        for handler in list(log.handlers):
            log.removeHandler(handler)
            handler.close()
        self.handler = logging.FileHandler(self.log_file, encoding="utf-8")
        self.handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(self.handler)
        log.setLevel(logging.INFO)
        log.propagate = False
        self.addin = scripted_addin(self.module, self.work / "state", self.work)
        self.project = self.work / "Clamp"

    def write(self, text):
        # Written line by line, so that a Fusion crash still leaves a report.
        with open(self.report, "a", encoding="utf-8") as stream:
            stream.write(str(text).replace(str(Path.home()), "~") + "\n")

    def run(self):
        self.write(f"ZenExport check of {self.commit()} on {time.strftime('%Y-%m-%d %H:%M')}")
        self.write(f"Fusion {self.app.version}, Python {platform.python_version()}, {platform.platform()}\n")
        passed = total = 0
        for name, action in (
                ("the add-in's buttons are there once", self.buttons),
                ("first save writes every file", self.first_save),
                ("STLs are in millimetres in an inch design", self.millimetres),
                ("F3D, STEP and preview files are valid", self.valid_files),
                ("a changed design gets the next version", self.second_save),
                ("the link in the project folder opens the newest F3D", self.latest_link),
                ("your own files in Models are kept", self.own_files),
                ("Stop leaves nothing behind", self.stopped),
                ("hidden bodies and components are left out", self.hidden),
                ("STLs of every version can be kept", self.keep_stls),
                ("a component on another component's face is saved", self.on_a_face),
                ("a reopened F3D is editable and continues its project", self.reopened),
                ("another computer continues from the F3D alone", self.other_computer),
                ("a renamed project is found from the folder above", self.renamed),
                ("Save as New Project is independent", self.new_project),
                ("local parts go into a Hybrid design", lambda: self.insert_parts("Hybrid")),
                ("local parts go into an Assembly design", lambda: self.insert_parts("Assembly")),
                ("a project of the old version continues", self.old_project)):
            started = time.perf_counter()
            self.addin.messages.clear()
            try:
                detail = action()
                result = "PASS"
                passed += 1
                total += 1
            except Skip as reason:
                result, detail = "SKIP", reason
            except Exception:
                result, detail = "FAIL", traceback.format_exc()
                total += 1
            self.write(f"{result}  {name} ({time.perf_counter() - started:.1f}s)")
            if detail:
                self.write("      " + str(detail).strip().replace("\n", "\n      "))
            if result == "FAIL" and self.addin.messages:
                self.write("      Messages: " + " | ".join(self.addin.messages))
            for answers in (self.addin.folders, self.addin.texts, self.addin.confirms):
                answers.clear()
        self.close_documents()
        self.write(f"\n{passed} of {total} checks passed\n\nLog:")
        self.handler.close()
        logging.getLogger("zenexport-check").removeHandler(self.handler)
        self.write(self.log_file.read_text(encoding="utf-8"))
        return passed, total

    def commit(self):
        git = REPOSITORY / ".git"
        try:
            head = (git / "HEAD").read_text().strip()
            if not head.startswith("ref: "):
                return head[:7]
            branch = head[5:]
            return f"{branch.removeprefix('refs/heads/')} {(git / branch).read_text().strip()[:7]}"
        except OSError:
            return "an unknown commit"

    def close_documents(self):
        for document in self.documents:
            try:
                if document.isValid:
                    document.close(False)
            except Exception as error:
                self.write(f"Could not close a test design: {error}")
        try:
            if self.start_document and self.start_document.isValid:
                self.start_document.activate()
        except Exception as error:
            self.write(f"Could not return to your design: {error}")

    # Test designs

    def design(self):
        return adsk.fusion.Design.cast(self.app.activeProduct)

    def new_design(self):
        self.documents.append(self.app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType))
        adsk.doEvents()
        return self.design()

    def open_copy(self, path):
        manager = self.app.importManager
        document = manager.importToNewDocument(manager.createFusionArchiveImportOptions(str(path)))
        expect(document, f"Fusion could not open {path.name}")
        self.documents.append(document)
        document.activate()
        adsk.doEvents()
        return self.design()

    def box(self, component, width, depth, height, sketch=None):
        """A box in cm, Fusion's internal unit; height can also be a parameter's name."""
        sketch = sketch or component.sketches.add(component.xYConstructionPlane)
        point = adsk.core.Point3D.create
        sketch.sketchCurves.sketchLines.addTwoPointRectangle(point(0, 0, 0), point(width, depth, 0))
        value = adsk.core.ValueInput
        height = value.createByString(height) if isinstance(height, str) else value.createByReal(height)
        operation = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
        return component.features.extrudeFeatures.addSimple(sketch.profiles.item(0), height, operation).bodies.item(0)

    def add_component(self, name):
        occurrence = self.design().rootComponent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        occurrence.component.name = name
        return occurrence

    def save(self, version, project=None, addin=None):
        """Save the active design and return its version folder, which must be the expected one."""
        addin, project = addin or self.addin, project or self.project
        addin.messages.clear()
        addin.save_active()
        found = [path for path in (project / "CAD").glob("v*")
                 if self.module.version_number(path.name) == version] if project.exists() else []
        expect(len(found) == 1, f"no version {version} in {project}: {addin.messages}")
        expect(addin.messages and addin.messages[-1].startswith("Saved"), f"not a good save: {addin.messages}")
        return found[0]

    def models(self, project=None):
        folder = (project or self.project) / "Models"
        return {path.name for path in folder.iterdir() if path.name != ".DS_Store"} if folder.exists() else set()

    # Checks, in order: later ones use the project of earlier ones

    def buttons(self):
        panels = self.ui.allToolbarPanels
        panels = [panels.item(index) for index in range(panels.count)]
        controls = {panel.id: [panel.controls.item(index).id for index in range(panel.controls.count)]
                    for panel in panels}
        found = [button for ids in controls.values() for button in set(ids)]
        if not any(button in found for button in BUTTONS):
            raise Skip("ZenExport is not running")
        counts = {button: found.count(button) for button in BUTTONS}
        expect(all(counts.values()), f"buttons found: {counts}")
        expect(all(ids.count(button) < 2 for ids in controls.values() for button in BUTTONS), "a button is there twice")
        places = [panel for panel, ids in controls.items() if "ZenExport_InsertPart" in ids]
        return f"Insert Part is in {places}; insert groups: {sorted(id for id in controls if 'insert' in id.lower())}"

    def first_save(self):
        design = self.new_design()
        design.fusionUnitsManager.distanceDisplayUnits = adsk.fusion.DistanceUnits.InchDistanceUnits
        value = adsk.core.ValueInput.createByString("1 cm")
        design.userParameters.add("Height", value, "cm", "")
        self.box(design.rootComponent, 2, 3, "Height").name = "Base"
        design.rootComponent.bRepBodies.item(0).name = "Body1"
        self.box(self.add_component("Lid").component, 1, 1, 1).name = "Body1"
        self.addin.memory.change({"ask_description": True})
        self.addin.folders, self.addin.texts = [self.work], ["Clamp", "first save"]
        folder = self.save(1)
        self.addin.memory.change({"ask_description": False})
        expect(folder.name == "v01_first-save", f"the folder is named {folder.name}")
        wanted = {"Clamp_v01.f3d", "Clamp_v01.step", "Components/Lid/Lid.f3d", "Components/Lid/Lid.step",
                  "preview.png", "save.json"}
        expect(files(folder) == wanted, f"files: {sorted(files(folder))}")
        expect(self.models() == {"Body1.stl", "Lid_Body1.stl"}, f"Models: {sorted(self.models())}")
        expect(self.app.activeDocument.name == "Clamp", f"the tab is named {self.app.activeDocument.name}")
        return f"Saved in {json.loads((folder / 'save.json').read_text(encoding='utf-8'))['seconds']}s"

    def millimetres(self):
        base, lid = (size(self.project / "Models" / name) for name in ("Body1.stl", "Lid_Body1.stl"))
        expect((base, lid) == ([20, 30, 10], [10, 10, 10]), f"sizes: base {base}, lid {lid}")
        return f"base {base}, lid {lid}"

    def valid_files(self):
        folder = self.project / "CAD/v01_first-save"
        for path in folder.rglob("*.f3d"):
            with zipfile.ZipFile(path) as archive:
                expect(archive.testzip() is None, f"{path.name} is damaged")
        for path in folder.rglob("*.step"):
            text = path.read_text(encoding="utf-8", errors="replace")
            expect(text.startswith("ISO-10303-21") and "END-ISO-10303-21" in text, f"{path.name} is incomplete")
        expect((folder / "preview.png").read_bytes().startswith(b"\x89PNG"), "preview.png is not a picture")

    def second_save(self):
        before = hashes(self.project / "CAD")
        self.design().userParameters.itemByName("Height").expression = "2 cm"
        adsk.doEvents()
        folder = self.save(2)
        after = hashes(self.project / "CAD")
        expect(all(after.get(path) == value for path, value in before.items()), "version 1 changed")
        base = size(self.project / "Models/Body1.stl")
        expect(base == [20, 30, 20], f"Models has the wrong size: {base}")
        picture = self.project / "Clamp_latest.png"
        expect(picture.is_file() and picture.read_bytes() == (folder / "preview.png").read_bytes(),
               "Clamp_latest.png is not the newest preview")

    def latest_link(self):
        link = self.project / "Clamp_latest.f3d"
        if not link.is_symlink():
            raise Skip("this computer or disk does not allow links")
        expect(link.resolve() == self.newest()[1].resolve(), f"it points at {os.readlink(link)}")
        height = self.open_copy(link).userParameters.itemByName("Height")
        expect(height and height.expression.startswith("2"), "it opened another version")
        self.documents.pop().close(False)
        self.documents[0].activate()
        adsk.doEvents()

    def own_files(self):
        models = self.project / "Models"
        (models / "Lid_Body1.stl").write_text("my edit")
        (models / "Mine.stl").write_text("mine")
        self.save(3)
        expect((models / "Lid_Body1__kept.stl").read_text() == "my edit", "the edited STL is gone")
        expect((models / "Mine.stl").read_text() == "mine", "the added STL is gone")
        expect(size(models / "Lid_Body1.stl") == [10, 10, 10], "the new STL was not saved")
        expect("Lid_Body1__kept.stl" in self.addin.messages[-1], "the message does not name the kept file")

    def stopped(self):
        before = hashes(self.project)
        original = self.module.Progress

        class StopAtThird(original):
            def update(self, index, total, path):
                return super().update(index, total, path) and index < 2
        self.module.Progress = StopAtThird
        try:
            self.addin.save_active()
        finally:
            self.module.Progress = original
        expect(self.addin.messages == ["Stopped. Nothing was saved."], f"messages: {self.addin.messages}")
        expect(hashes(self.project) == before, "the project changed")

    def hidden(self):
        root = self.design().rootComponent
        self.box(self.add_component("Ghost").component, 1, 1, 1)
        root.occurrences.item(root.occurrences.count - 1).isLightBulbOn = False
        extra = self.box(root, 1, 1, 1)
        extra.name = "Ghost body"
        extra.isLightBulbOn = False
        folder = self.save(4)
        everything = files(folder) | self.models()
        expect(not [name for name in everything if "Ghost" in name], f"files: {sorted(everything)}")

    def keep_stls(self):
        self.addin.memory.change({"keep_stls": True})
        folder = self.save(5)
        self.addin.memory.change({"keep_stls": False})
        kept = {path.name: path.read_bytes() for path in (folder / "STL").iterdir()}
        expect(len(kept) == 2, f"kept: {sorted(kept)}")
        expect(all((self.project / "Models" / name).read_bytes() == data for name, data in kept.items()),
               "Models differs from the kept STLs")

    def on_a_face(self):
        design = self.design()
        base = design.rootComponent.bRepBodies.itemByName("Body1")
        top = max(base.faces, key=lambda face: face.centroid.z)
        occurrence = self.add_component("Knob")
        try:
            sketch = occurrence.component.sketches.addWithoutEdges(top, occurrence)
            self.box(occurrence.component, 0.5, 0.5, 0.5, sketch)
        except Exception as error:
            occurrence.deleteMe()
            raise Skip(f"Fusion refused the test shape: {error}")
        folder = self.save(6)
        expect("Components/Knob/Knob.f3d" in files(folder), f"files: {sorted(files(folder))}")
        design = self.open_copy(folder / "Components/Knob/Knob.f3d")
        expect(design.rootComponent.bRepBodies.count or design.rootComponent.occurrences.count,
               "the component's F3D opens empty")
        self.documents.pop().close(False)
        self.documents[0].activate()
        adsk.doEvents()

    def newest(self):
        folder = max((self.project / "CAD").glob("v*"), key=lambda path: self.module.version_number(path.name))
        return self.module.version_number(folder.name), next(folder.glob("*.f3d"))

    def reopened(self):
        version, path = self.newest()
        design = self.open_copy(path)
        height = design.userParameters.itemByName("Height")
        expect(height, "the parameters are gone")
        height.expression = "3 cm"
        adsk.doEvents()
        self.save(version + 1)
        sizes = {name: size(self.project / "Models" / name) for name in self.models()
                 if "Body1" in name and "Lid" not in name and "Knob" not in name}
        expect([20, 30, 30] in sizes.values(), f"the change is not in the STLs: {sizes}")
        return f"reopened {path.name} with {design.timeline.count} timeline steps"

    def other_computer(self):
        version, _ = self.newest()
        other = scripted_addin(self.module, self.work / "other-state", self.work)
        self.save(version + 1, addin=other)
        self.addin.memory.projects = other.memory.projects

    def renamed(self):
        version, _ = self.newest()
        moved = self.work / "Moved clamp"
        self.project.rename(moved)
        self.project = moved
        self.addin.confirms, self.addin.folders = [True], [self.work]
        self.save(version + 1)
        self.save(version + 2)

    def new_project(self):
        before = files(self.project)
        self.addin.folders, self.addin.texts = [self.work], ["Copy"]
        self.addin.save_active(new_project=True)
        self.save(2, project=self.work / "Copy")
        expect(files(self.project) == before, "the first project changed")

    def insert_parts(self, kind):
        types = getattr(adsk.fusion, "DesignIntentTypes", None)
        if not types:
            raise Skip("this Fusion has no design types")
        version = self.project / "CAD/v01_first-save"
        bolt = self.work / "Bolt.step"
        shutil.copyfile(version / "Components/Lid/Lid.step", bolt)
        design = self.new_design()
        design.designIntent = getattr(types, f"{kind}DesignIntentType")
        root = design.rootComponent
        self.addin.picked = [version / "Clamp_v01.f3d", bolt]
        self.addin.insert_parts()
        if self.addin.messages:
            problem = list(self.addin.messages)
            if kind != "Hybrid":
                design.designIntent = types.HybridDesignIntentType
                self.addin.messages.clear()
                self.addin.insert_parts()
                problem.append(f"changed to Hybrid: {self.addin.messages or 'inserted'}")
            raise AssertionError(problem)
        parts = {occurrence.component.name: occurrence for occurrence in root.occurrences}
        expect(set(parts) == {"Clamp", "Bolt"}, f"components: {sorted(parts)}")
        expect(not parts["Clamp"].component.attributes.itemByName("ZenExport", "ContextId"),
               "the part still belongs to its old project")
        source = parts["Bolt"].component.attributes.itemByName("ZenExport", "Source")
        expect(source and source.value == str(bolt), "the part doesn't know its file")
        expect(parts["Clamp"].component.sketches.count, "the F3D lost its sketch")
        document = design.parentDocument
        expect(not document.isSaved and not document.documentReferences.count, "the design is linked to the cloud")
        self.addin.folders, self.addin.texts = [self.work], [kind]
        self.save(1, project=self.work / kind)
        sizes = {name: size(self.work / kind / "Models" / name) for name in self.models(self.work / kind)}
        expect(sizes.get("Clamp_Body1.stl") == [20, 30, 10], f"STL sizes: {sizes}")
        expect([10, 10, 10] in [value for name, value in sizes.items() if name.startswith("Bolt")],
               f"STL sizes: {sizes}")
        return f"STL sizes: {sizes}"

    def old_project(self):
        archives = [path for path in OLD_PROJECT.glob("CAD/v*/*.f3d") if re.search(r"_v\d+\.f3d$", path.name)]
        if not archives or not (OLD_PROJECT / "_Info").is_dir():
            raise Skip(f"no {OLD_PROJECT} to copy")
        if sum(path.stat().st_size for path in OLD_PROJECT.rglob("*") if path.is_file()) > OLD_PROJECT_LIMIT:
            raise Skip(f"{OLD_PROJECT} is too large to copy")
        original = hashes(OLD_PROJECT)
        copy = self.work / "OldProject"
        shutil.copytree(OLD_PROJECT, copy, symlinks=True)
        newest = max(archives, key=lambda path: self.module.version_number(path.parent.name))
        design = self.open_copy(copy / newest.relative_to(OLD_PROJECT))
        attributes = design.rootComponent.attributes
        identity, name = (attributes.itemByName("ZenExport", key) for key in ("ContextId", "ProjectName"))
        expect(identity and name, "the F3D has no ZenExport identity")
        # The F3D names the original folder, so point its project at the copy first.
        self.addin.memory.remember(identity.value, None, copy, name.value)
        before, models = hashes(copy / "CAD", copy / "_Info"), self.models(copy)
        numbers = self.module.Project(copy).versions()
        folder = self.save(max(numbers) + 1, project=copy)
        after = hashes(copy / "CAD", copy / "_Info")
        expect(all(after.get(path) == value for path, value in before.items()), "an old file changed")
        expect(hashes(OLD_PROJECT) == original, f"{OLD_PROJECT} itself changed")
        return (f"{newest.name} continued as {folder.name}\nModels before: {sorted(models)}"
                f"\nModels after: {sorted(self.models(copy))}")
