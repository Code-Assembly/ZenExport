"""A small stand-in for Fusion's API."""

import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import uuid
import zipfile


class Attributes:
    def __init__(self):
        self.values = {}

    def itemByName(self, group, name):
        if (group, name) in self.values:
            return SimpleNamespace(value=self.values[group, name],
                                   deleteMe=lambda: self.values.pop((group, name)))
        return None

    def add(self, group, name, value):
        self.values[group, name] = value
        return self.itemByName(group, name)


class Body:
    def __init__(self, name, visible=True):
        self.name, self.isVisible, self.nativeObject = name, visible, None


class Component:
    def __init__(self, name, *bodies):
        self.name, self.id = name, str(uuid.uuid4())
        self.bRepBodies, self.occurrences, self.attributes = list(bodies), [], Attributes()


class Occurrence:
    def __init__(self, component, visible=True, children=()):
        self.component, self.isVisible, self.childOccurrences = component, visible, list(children)
        self.bRepBodies = component.bRepBodies


class Exporter:
    """Writes text files; fail(kind, filename) picks the ones Fusion can't export."""

    def __init__(self):
        self.fail = lambda kind, path: False
        self.on_export = lambda path: None
        self.content = lambda path: f"content of {Path(path).name}"
        self.options = []

    def _options(self, kind, path, geometry=None):
        return SimpleNamespace(kind=kind, path=path, geometry=geometry)

    def createFusionArchiveExportOptions(self, path, geometry=None):
        return self._options("f3d", path, geometry)

    def createSTEPExportOptions(self, path, geometry=None):
        return self._options("step", path, geometry)

    def createSTLExportOptions(self, geometry, path):
        return self._options("stl", path, geometry)

    def execute(self, options):
        self.options.append(options)
        self.on_export(options.path)
        failure = self.fail(options.kind, options.path)
        if failure == "complete":
            with zipfile.ZipFile(options.path, "w") as archive:
                archive.writestr("design", "complete")
        elif failure:
            Path(options.path).write_text("half a file")
        else:
            Path(options.path).write_text(self.content(options.path), encoding="utf-8")
        return not failure


class Importer:
    """Adds a component for each file, named the way Fusion does; fail maps a file name to Fusion's reason."""

    def __init__(self):
        self.fail = {}
        self.marks = {}

    def createSTEPImportOptions(self, path):
        return SimpleNamespace(kind="step", path=Path(path))

    def createFusionArchiveImportOptions(self, path):
        return SimpleNamespace(kind="f3d", path=Path(path))

    def importToTarget(self, options, target):
        reason = self.fail.get(options.path.name)
        if reason:
            raise RuntimeError(reason)
        if reason is not None:
            return False
        component = Component("(Unsaved) (1)" if options.kind == "step" else options.path.stem, Body("Body1"))
        if options.kind == "f3d":
            component.attributes.values = dict(self.marks)
        target.occurrences.append(Occurrence(component))
        return True


class Event:
    def __init__(self):
        self.handlers = []

    def add(self, handler):
        self.handlers.append(handler)
        return True

    def remove(self, handler):
        self.handlers.remove(handler)
        return True

    def fire(self, args):
        for handler in list(self.handlers):
            handler.notify(args)


class Registry(dict):
    """A Fusion collection whose items remove themselves with deleteMe."""

    def itemById(self, key):
        return self.get(key)

    def _add(self, key, item):
        item.isValid = True
        item.deleteMe = lambda: self.pop(key, None)
        self[key] = item
        return item

    def addButtonDefinition(self, key, name, tooltip, resources):
        return self._add(key, SimpleNamespace(id=key, name=name, icons=resources, commandCreated=Event()))

    def addCommand(self, definition):
        return self._add(definition.id, SimpleNamespace(definition=definition))


class Inputs(dict):
    def itemById(self, key):
        return self[key]

    def addBoolValueInput(self, key, name, checkbox, resources, value):
        self[key] = SimpleNamespace(name=name, value=value)

    def addDropDownCommandInput(self, key, name, style):
        dropdown = SimpleNamespace(name=name, selectedItem=None)

        def add(item_name, selected, icon):
            if selected:
                dropdown.selectedItem = SimpleNamespace(name=item_name)
        dropdown.listItems = SimpleNamespace(add=add)
        self[key] = dropdown
        return dropdown


class Fusion:
    """One open design. Answers are taken from the lists; an unexpected question fails."""

    def __init__(self, name="Clamp", *bodies):
        self.exporter = Exporter()
        self.importer = Importer()
        self.folders, self.texts, self.confirms, self.picked = [], [], [], []
        self.messages, self.questions = [], []
        self.stop_at = None
        self.ui = SimpleNamespace(
            commandDefinitions=Registry(), commandStarting=Event(), panel=Registry(), insert_panel=Registry(),
            assembly_panel=Registry(),
            messageBox=self._message, inputBox=self._input, createFolderDialog=self._folder_dialog,
            createFileDialog=self._file_dialog, createProgressDialog=self._progress)
        panels = {"SolidScriptsAddinsPanel": self.ui.panel, "InsertPanel": self.ui.insert_panel,
                  "InsertAssemblePanel": self.ui.assembly_panel}
        self.ui.allToolbarPanels = SimpleNamespace(
            itemById=lambda key: SimpleNamespace(controls=panels[key]) if panels.get(key) is not None else None)
        self.panels = panels
        self.app = SimpleNamespace(userInterface=self.ui, getLastError=lambda: (3, "translator failed"),
                                   importManager=self.importer,
                                   activeViewport=SimpleNamespace(saveAsImageFile=self._image))
        self.open(name, *bodies)

    def open(self, name, *bodies, attributes=None, cloud_file=None):
        """Open another design, or a reopened one when it brings its attributes."""
        document = SimpleNamespace(name=name, isSaved=cloud_file is not None,
                                   dataFile=SimpleNamespace(id=cloud_file) if cloud_file else None)
        self.root = Component("(Unsaved)", *(bodies or [Body("Body")]))
        if attributes:
            self.root.attributes.values = dict(attributes)
        self.design = SimpleNamespace(rootComponent=self.root, attributes=Attributes(), parentDocument=document,
                                      exportManager=self.exporter)
        self.app.activeProduct, self.app.activeDocument, self.document = self.design, document, document

    def _message(self, text, title="", buttons=None):
        if buttons is None:
            self.messages.append(text)
            return 0
        self.questions.append(text)
        return 0 if self.confirms.pop(0) else 1

    def _input(self, question, title, default):
        self.questions.append(question)
        answer = self.texts.pop(0) if self.texts else ""
        return ("", True) if answer is None else (default if answer is ... else answer, False)

    def _folder_dialog(self):
        folder = self.folders.pop(0)
        return SimpleNamespace(folder=str(folder), showDialog=lambda: 1 if folder is None else 0)

    def _file_dialog(self):
        return SimpleNamespace(filenames=[str(path) for path in self.picked],
                               showOpen=lambda: 0 if self.picked else 1)

    def _progress(self):
        fusion = self

        class Dialog:
            progressValue = 0

            @property
            def wasCancelled(self):
                return fusion.stop_at is not None and self.progressValue >= fusion.stop_at

            def show(self, *args):
                pass

            hide = show
        return Dialog()

    def _image(self, path, width, height):
        Path(path).write_text("picture")
        return True

    def install(self):
        """Make this the Fusion that a freshly imported add-in sees; returns its module."""
        core, fusion, adsk = ModuleType("adsk.core"), ModuleType("adsk.fusion"), ModuleType("adsk")
        core.Application = SimpleNamespace(get=lambda: self.app)
        for name in ("ApplicationCommandEventHandler", "CommandCreatedEventHandler", "CommandEventHandler"):
            setattr(core, name, type(name, (), {}))
        core.MessageBoxButtonTypes = SimpleNamespace(OKCancelButtonType=1)
        core.DialogResults = SimpleNamespace(DialogOK=0, DialogCancel=1)
        core.DropDownStyles = SimpleNamespace(TextListDropDownStyle=1)
        fusion.Design = SimpleNamespace(cast=lambda product: product)
        fusion.DesignIntentTypes = SimpleNamespace(PartDesignIntentType=0, AssemblyDesignIntentType=1,
                                                   HybridDesignIntentType=2)
        fusion.DistanceUnits = SimpleNamespace(MillimeterDistanceUnits="mm")
        fusion.MeshRefinementSettings = SimpleNamespace(MeshRefinementLow="low", MeshRefinementMedium="medium",
                                                        MeshRefinementHigh="high")
        adsk.core, adsk.fusion = core, fusion
        sys.modules.update({"adsk": adsk, "adsk.core": core, "adsk.fusion": fusion})
        for name in ("zenexport.addin", "zenexport.exports"):
            sys.modules.pop(name, None)
        return importlib.import_module("zenexport.addin")

    def press_save(self):
        """Use Fusion's Save shortcut; returns whether ZenExport took it over."""
        args = SimpleNamespace(commandId="PLM360SaveCommand", isCanceled=False)
        self.ui.commandStarting.fire(args)
        return args.isCanceled

    def click(self, button_id, change=lambda inputs: None):
        command = SimpleNamespace(execute=Event(), commandInputs=Inputs())
        self.ui.commandDefinitions[button_id].commandCreated.fire(SimpleNamespace(command=command))
        change(command.commandInputs)
        command.execute.fire(SimpleNamespace(command=command))
        return command
