"""ZenExport's buttons, its Save shortcut and the questions it asks."""

from contextlib import suppress
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

import adsk.core
import adsk.fusion

from . import __version__
from .exports import plan_files
from .project import Project, Stopped, content_hash, find_moved, safe_name, version_number
from .settings import QUALITIES, Memory, data_folder

SAVE = "ZenExport_Cmd_v5"  # Keeps the keyboard shortcuts users gave the button.
SAVE_AS_NEW = "ZenExport_ChooseDestination"
INSERT = "ZenExport_InsertPart"
SETTINGS = "ZenExport_Settings"
ADDINS_PANEL = "SolidScriptsAddinsPanel"
INSERT_PANELS = ("InsertPanel", "InsertAssemblePanel")  # The Solid tab's, and the Assembly tab's.
FUSION_SAVE = {"PLM360SaveCommand", "FusionSaveCommand", "FileSave", "Save"}
CHOICES = {
    "save_shortcut": "Use Fusion's Save shortcut",
    "ask_description": "Ask for a description",
    "open_folder": "Open the folder after a save",
    "show_result": "Show a message after a good save",
    "export_step": "Export STEP",
    "export_stls": "Export STLs",
    "export_components": "Export each component",
    "preview": "Save a preview picture",
    "keep_stls": "Keep STLs of every version",
    "debug_log": "Record debug log",
}


class ZenExportAddin:
    def __init__(self, _source_folder):
        self.app = adsk.core.Application.get()
        self.ui = self.app.userInterface
        self.folder = data_folder()
        self.memory = Memory(self.folder)
        self.log = logging.getLogger("zenexport")
        self.handlers = []
        self.buttons = []
        self.saving = None

    def start(self):
        handler = RotatingFileHandler(self.folder / "zenexport.log", maxBytes=2_000_000, backupCount=1,
                                      encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        self.log.addHandler(handler)
        self.log.propagate = False
        self.set_log_level()
        self.add_button(SAVE, "ZenExport Save", "Save a numbered version of this design on your disk.",
                        lambda command: self.on_execute(command, lambda _: self.save_active()))
        self.add_button(SAVE_AS_NEW, "ZenExport: Save as New Project", "Save this design in another project folder.",
                        lambda command: self.on_execute(command, lambda _: self.save_active(new_project=True)))
        self.add_button(INSERT, "ZenExport: Insert Part", "Add STEP or F3D files from your disk to this design.",
                        lambda command: self.on_execute(command, lambda _: self.insert_parts()), ribbon=True)
        self.add_button(SETTINGS, "ZenExport: Settings", "Choose what ZenExport saves and asks.", self.show_settings)
        self.on(self.ui.commandStarting, adsk.core.ApplicationCommandEventHandler, self.on_fusion_command)
        self.log.info("ZenExport %s started: %s", __version__, self.memory.settings)

    def stop(self):
        for event, handler in self.handlers:
            with suppress(Exception):  # Events of closed dialogs are gone.
                event.remove(handler)
        for item in self.buttons:
            if item.isValid:
                item.deleteMe()
        self.handlers, self.buttons = [], []
        for handler in list(self.log.handlers):
            self.log.removeHandler(handler)
            handler.close()

    def set_log_level(self):
        self.log.setLevel(logging.INFO if self.memory.settings["debug_log"] else logging.WARNING)

    def add_button(self, button_id, name, tooltip, on_created, ribbon=False):
        find = self.ui.allToolbarPanels.itemById
        panels = [panel for panel in map(find, INSERT_PANELS if ribbon else ()) if panel] or [find(ADDINS_PANEL)]
        for leftover in (*(panel.controls.itemById(button_id) for panel in panels),
                         self.ui.commandDefinitions.itemById(button_id)):
            if leftover:
                leftover.deleteMe()
        definition = self.ui.commandDefinitions.addButtonDefinition(
            button_id, name, tooltip, str(Path(__file__).with_name("insert_icon")) if ribbon else "")
        self.on(definition.commandCreated, adsk.core.CommandCreatedEventHandler, lambda args: on_created(args.command))
        for panel in panels:
            control = panel.controls.addCommand(definition)
            if ribbon:
                control.isPromoted = control.isPromotedByDefault = True
            self.buttons.append(control)
        self.buttons.append(definition)

    def on(self, event, base, action):
        addin = self

        class Handler(base):
            def notify(self, args):
                try:
                    action(args)
                except Exception as error:
                    addin.log.exception("ZenExport failed")
                    addin.show(f"ZenExport could not finish:\n{error}\n\nDetails: {addin.folder / 'zenexport.log'}")

        handler = Handler()
        event.add(handler)
        self.handlers.append((event, handler))  # Fusion doesn't keep handlers alive.

    def on_execute(self, command, action):
        command.isExecutedWhenPreEmpted = False
        self.on(command.execute, adsk.core.CommandEventHandler, action)

    def show_settings(self, command):
        inputs, settings = command.commandInputs, self.memory.settings
        for key, label in CHOICES.items():
            inputs.addBoolValueInput(key, label, True, "", settings[key])
        quality = inputs.addDropDownCommandInput("stl_quality", "STL quality",
                                                 adsk.core.DropDownStyles.TextListDropDownStyle)
        for name in QUALITIES:
            quality.listItems.add(name.title(), name == settings["stl_quality"], "")
        self.on_execute(command, lambda args: self.save_settings(args.command.commandInputs))

    def save_settings(self, inputs):
        self.memory.change({**{key: inputs.itemById(key).value for key in CHOICES},
                            "stl_quality": inputs.itemById("stl_quality").selectedItem.name.lower()})
        self.set_log_level()
        self.log.info("Settings saved: %s", self.memory.settings)

    def on_fusion_command(self, args):
        if args.commandId not in FUSION_SAVE or not self.memory.settings["save_shortcut"]:
            return
        document = self.app.activeDocument
        if self.saving is not None:
            args.isCanceled = document == self.saving
        elif adsk.fusion.Design.cast(self.app.activeProduct):
            args.isCanceled = True
            self.save_active()

    def save_active(self, new_project=False):
        design = adsk.fusion.Design.cast(self.app.activeProduct)
        # Exporting can trigger another Save before this one ends.
        if self.saving is not None or not design:
            return
        self.saving = design.parentDocument
        try:
            self.save(design, new_project)
        finally:
            self.saving = None

    def save(self, design, new_project):
        document, settings = design.parentDocument, self.memory.settings
        cloud_file = document.dataFile.id if document.dataFile else None
        choice = self.choose_new(document) if new_project else self.find_project(design, cloud_file)
        if not choice:
            return
        design_id, folder, name, last_version = choice
        description = ""
        if settings["ask_description"]:
            description = self.ask(f"What changed in {name}? (optional)")
            if description is None:
                return
        progress = Progress(self.ui)
        undo = self.mark(design, {"ContextId": design_id, "LocalPath": str(folder), "ProjectName": name})
        try:
            result = Project(folder).save(
                design_id, lambda version: plan_files(self.app, design, name, version, settings, self.log),
                description, settings["keep_stls"], last_version, progress.update, self.log)
        except Stopped:
            undo()
            self.show("Stopped. Nothing was saved.")
            return
        except BaseException:
            undo()
            raise
        finally:
            progress.close()
        self.log.info("Saved %s", result.folder)
        try:
            self.memory.remember(design_id, cloud_file, folder, name, version_number(result.folder.name))
            if not document.isSaved and document.name != name:
                document.name = name  # Fusion refuses this after the first cloud save.
        except Exception as error:
            self.log.exception("Saved %s, but could not remember it", result.folder)
            result.failures["Project name or location"] = str(error)
        self.report(result, settings)
        if settings["open_folder"]:
            open_folder(folder)

    def insert_parts(self):
        design = adsk.fusion.Design.cast(self.app.activeProduct)
        if not design:
            self.show("Open a design to insert parts into.")
            return
        types = getattr(adsk.fusion, "DesignIntentTypes", None)  # Older Fusion versions have no design types.
        if types and getattr(design, "designIntent", None) == types.PartDesignIntentType:
            self.show("Fusion can't insert parts into a Part design.\nUse an Assembly or Hybrid design.")
            return
        failures = []
        for path in self.pick_parts():
            try:
                self.insert(path, design.rootComponent)
                self.log.info("Inserted %s", path)
            except Exception as error:
                self.log.exception("Could not insert %s", path)
                failures.append(f"Not inserted: {path.name} ({error})")
        if failures:
            self.show("\n".join(failures))

    def insert(self, path, root):
        manager, before, source_hash = self.app.importManager, len(root.occurrences), content_hash(path)
        create = (manager.createFusionArchiveImportOptions if path.suffix.lower() == ".f3d"
                  else manager.createSTEPImportOptions)
        if not manager.importToTarget(create(str(path)), root):
            raise RuntimeError(self.app.getLastError())
        added = [occurrence.component for occurrence in list(root.occurrences)[before:]]
        for component in added:
            # Saved on its own, the part would otherwise continue the project it came from.
            for key in ("ContextId", "LocalPath", "ProjectName"):
                if item := component.attributes.itemByName("ZenExport", key):
                    item.deleteMe()
            component.attributes.add("ZenExport", "Source", str(path))
            component.attributes.add("ZenExport", "SourceHash", source_hash)
        if len(added) == 1:
            try:
                added[0].name = _base_name(path.stem)
            except Exception as error:
                self.log.warning("Kept the name %s for %s: %s", added[0].name, path, error)

    def report(self, result, settings):
        lines = [f"{'Incomplete' if result.failures else 'Saved'}: {result.folder}"]
        lines += [f"Not saved: {path} ({error})" for path, error in result.failures.items()]
        if settings["export_stls"] and result.failures and not result.models_updated:
            lines.append("Models still holds the STLs of an earlier version.")
        lines += [f"Your own file in Models is now {name}" for name in result.kept]
        if len(lines) > 1 or settings["show_result"]:
            self.show("\n".join(lines))

    def mark(self, design, values):
        """Store the project in the design, so the exported F3D knows it. Returns an undo."""
        attributes = design.rootComponent.attributes
        old = {key: _attribute(design.rootComponent, key) for key in values}

        def write(new):
            for key, value in new.items():
                if value is not None:
                    if not attributes.add("ZenExport", key, value):
                        raise RuntimeError(f"Fusion did not store {key} in the design")
                elif item := attributes.itemByName("ZenExport", key):
                    item.deleteMe()

        write(values)
        return lambda: write(old)

    def find_project(self, design, cloud_file):
        """(design ID, folder, name, last version) of the design's project; asks when it has none."""
        root = design.rootComponent
        design_id, project = self.memory.find(_attribute(root, "ContextId"), cloud_file)
        if not project:
            # A design from another computer, or from a fork version before 6.1.
            folder = _attribute(root, "LocalPath") or _attribute(design, "root")
            if not folder:
                return self.choose_new(design.parentDocument)
            name = _attribute(root, "ProjectName") or _attribute(design, "name") or Path(folder).name
            project = {"folder": folder, "name": safe_name(name), "version": 0}
            design_id = design_id or str(uuid.uuid4())
        folder, name = Path(project["folder"]), project["name"]
        if not folder.is_dir():
            folder = self.find_missing(folder, name, design_id)
        return folder and (design_id, folder, name, project["version"])

    def choose_new(self, document):
        name = safe_name(_base_name(document.name))
        parent = self.pick_folder(f"Where should the {name} project folder go?")
        name = parent and self.ask("Project name:", name)
        if not name:
            return None
        name = safe_name(name)
        return str(uuid.uuid4()), parent / name, name, 0

    def find_missing(self, folder, name, design_id):
        if not self.confirm(f"The folder of {name} is missing:\n{folder}\n\nClick OK to choose where it is now, "
                            "or a new place to continue.\nClick Cancel to stop, for example to reconnect a drive."):
            return None
        picked = self.pick_folder(f"Choose the {name} folder, or a place for a new one")
        if not picked:
            return None
        found, certain = find_moved(picked, name, design_id)
        if certain or self.confirm(f"This folder has versions, but none known to be of {name}:\n{found}\n\n"
                                   "Click OK only if it belongs to this design."):
            return found
        return None

    # Fusion's dialogs. A question returns None when the user cancels.

    def show(self, text):
        self.ui.messageBox(text, "ZenExport")

    def confirm(self, text):
        answer = self.ui.messageBox(text, "ZenExport", adsk.core.MessageBoxButtonTypes.OKCancelButtonType)
        return answer == adsk.core.DialogResults.DialogOK

    def ask(self, question, default=""):
        text, cancelled = self.ui.inputBox(question, "ZenExport", default)
        return None if cancelled else text.strip()

    def pick_folder(self, title):
        dialog = self.ui.createFolderDialog()
        dialog.title = title
        return Path(dialog.folder) if dialog.showDialog() == adsk.core.DialogResults.DialogOK else None

    def pick_parts(self):
        dialog = self.ui.createFileDialog()
        dialog.title = "Choose the parts to insert"
        dialog.filter = "STEP and Fusion files (*.step *.stp *.f3d)"
        dialog.isMultiSelectEnabled = True
        return [Path(name) for name in dialog.filenames] if dialog.showOpen() == adsk.core.DialogResults.DialogOK else []


class Progress:
    def __init__(self, ui):
        self.ui = ui
        self.dialog = None

    def update(self, index, total, path):
        if not self.dialog:
            self.dialog = self.ui.createProgressDialog()
            self.dialog.cancelButtonText = "Stop"
            self.dialog.isCancelButtonShown = True
            self.dialog.show("ZenExport", "Saving", 0, total, 0)
        self.dialog.progressValue = index
        self.dialog.message = f"{index + 1} of {total}: {path}"
        return not self.dialog.wasCancelled

    def close(self):
        if self.dialog:
            self.dialog.hide()


def _base_name(name):
    return re.sub(r"[\s_](v\d+|latest)$", "", name, flags=re.IGNORECASE)


def _attribute(owner, name):
    item = owner.attributes.itemByName("ZenExport", name)
    return item.value if item else None


def open_folder(folder):
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open", str(folder)])
