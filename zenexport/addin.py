"""ZenExport's commands, Save interception and the steps of a save inside Fusion."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import uuid

import adsk.core
import adsk.fusion

from . import legacy
from .config import (COMMAND_ID, COMMAND_NAME, DESTINATION_COMMAND_ID, PANEL_ID, SAVE_COMMANDS,
                     SETTING_TOGGLES, SETTINGS_COMMAND_ID, VERSION)
from .design import bind_context, capture_snapshot, file_identity, resolve_context
from .fusion import Dialogs, Progress, export_file
from .migration import migrate_layout
from .names import design_display_name, sanitize_filename
from .project import last_revision, locate_project
from .saving import run_save
from .store import Store, close_logger, create_logger, runtime_directory


@dataclass
class Destination:
    folder: Path
    name: str
    context_id: str = None
    after: int = 0


class ZenExportAddin:
    def __init__(self, source_directory):
        self.app = adsk.core.Application.get()
        self.ui = self.app.userInterface
        self.dialogs = Dialogs(self.ui)
        self.directory = runtime_directory()
        self.store = Store(self.directory)
        self.logger = create_logger(self.directory, self.store.settings["debug_log"])
        self.bindings = []
        self.command_definitions = []
        self.controls = []
        self.running = False
        self.exporting_document = None
        self.import_old_projects(Path(source_directory) / "session_config.json")

    def import_old_projects(self, path):
        if not path.is_file():
            return
        try:
            legacy.import_projects(self.store, path)
        except (OSError, ValueError) as error:
            self.logger.exception("Could not import %s", path)
            self.dialogs.show(f"ZenExport started without the older project list:\n{path}\n{error}\n\n"
                              "Repair or remove that file, then restart ZenExport.")

    # Commands and events

    def start(self):
        if not self.logger.handlers:
            self.logger = create_logger(self.directory, self.store.settings["debug_log"])
        self.running = True
        try:
            self.add_command(COMMAND_ID, COMMAND_NAME, "Create a versioned local design backup.",
                             lambda args: self.on_save_created(args, False))
            self.add_command(DESTINATION_COMMAND_ID, "ZenExport: Choose Destination",
                             "Create a versioned local design backup.",
                             lambda args: self.on_save_created(args, True))
            try:
                self.add_command(SETTINGS_COMMAND_ID, "ZenExport: Settings",
                                 "Choose what ZenExport does on each save.", self.on_settings_created)
            except Exception:
                # Settings are optional: Save interception must still start without them.
                self.logger.exception("Could not add the ZenExport: Settings command")
            if self.store.settings["intercept_native_save"]:
                self.attach(self.ui.commandStarting, adsk.core.ApplicationCommandEventHandler,
                            self.on_command_starting)
            self.logger.info("ZenExport %s started; settings=%s", VERSION, self.store.settings)
        except Exception:
            self.stop()
            raise

    def stop(self):
        self.running = False
        for binding in self.bindings[::-1]:
            self.detach(binding)
        for item in self.controls + self.command_definitions:
            try:
                if item and item.isValid:
                    item.deleteMe()
            except Exception:
                self.logger.exception("Could not remove command UI")
        self.controls.clear()
        self.command_definitions.clear()
        self.logger.info("ZenExport stopped")
        close_logger(self.logger)

    def add_command(self, command_id, name, tooltip, on_created):
        panel = self.ui.allToolbarPanels.itemById(PANEL_ID)
        # A crashed or older ZenExport can leave its button and command behind.
        for leftover in (panel and panel.controls.itemById(command_id),
                         self.ui.commandDefinitions.itemById(command_id)):
            if leftover:
                leftover.deleteMe()
        definition = self.ui.commandDefinitions.addButtonDefinition(command_id, name, tooltip, "")
        self.command_definitions.append(definition)
        self.attach(definition.commandCreated, adsk.core.CommandCreatedEventHandler, on_created)
        if panel:
            self.controls.append(panel.controls.addCommand(definition))

    def attach(self, event, base, callback, command=None):
        addin = self

        class Handler(base):
            def __init__(self):
                super().__init__()

            def notify(self, args):
                if not addin.running:
                    return
                try:
                    callback(args)
                except Exception as error:
                    addin.logger.exception("Event handler failed")
                    addin.dialogs.show(f"ZenExport could not complete the request:\n{error}\n\n"
                                       f"See {addin.directory / 'zenexport.log'}")

        handler = Handler()
        if not event.add(handler):
            raise RuntimeError("Fusion refused an event subscription")
        # Fusion keeps no reference to a handler, so it must stay alive here.
        self.bindings.append((event, handler, command))

    def detach(self, binding):
        event, handler, _ = binding
        try:
            if not event.remove(handler):
                self.logger.warning("Fusion did not remove an event handler")
        except Exception:
            self.logger.exception("Could not detach event")
        self.bindings.remove(binding)

    def attach_command(self, command, on_execute):
        def release(_):
            for binding in [item for item in self.bindings if item[2] is command]:
                self.detach(binding)

        self.attach(command.execute, adsk.core.CommandEventHandler, on_execute, command)
        self.attach(command.destroy, adsk.core.CommandEventHandler, release, command)

    def on_save_created(self, args, new_project):
        args.command.isExecutedWhenPreEmpted = False
        self.attach_command(args.command, lambda _: self.request_save(new_project))

    def on_settings_created(self, args):
        for key, label in SETTING_TOGGLES:
            args.command.commandInputs.addBoolValueInput(key, label, True, "", self.store.settings[key])
        self.attach_command(args.command, lambda event: self.save_settings(event.command.commandInputs))

    def save_settings(self, inputs):
        changes = {key: inputs.itemById(key).value for key, _ in SETTING_TOGGLES}
        self.store.update_settings(changes)
        self.logger = create_logger(self.directory, self.store.settings["debug_log"])
        self.logger.info("Settings saved: %s", changes)

    def on_command_starting(self, args):
        if args.commandId in SAVE_COMMANDS:
            self.request_save(self.shift_held(), args)

    def shift_held(self):
        if sys.platform != "win32":
            return False
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x10) & 0x8000)

    # Saving

    def request_save(self, new_project=False, native_save=None):
        """Save the active design; return whether ZenExport took the request.

        Fusion calls this on its main thread, and its exporters can trigger another
        Save while one is running.
        """
        design = adsk.fusion.Design.cast(self.app.activeProduct) if self.running else None
        document = self.app.activeDocument if design else None
        if not document or not document.isValid:
            return False
        if self.exporting_document is not None:
            # Another document keeps Fusion's own Save.
            repeated = self.exporting_document == document
            if repeated and native_save:
                native_save.isCanceled = True
            self.logger.info("Ignored reentrant save request; same_document=%s", repeated)
            return repeated
        # Cancel only a valid design's Save, and do so before any dialog or
        # translator can reenter Fusion.
        if native_save:
            native_save.isCanceled = True
        self.exporting_document = document
        try:
            self.logger.info("Starting export; trigger=%s; document=%s; profile=%s",
                             "native_save" if native_save else "toolbar", document.name,
                             self.store.settings["profile"])
            self.save(design, document, new_project)
        finally:
            self.exporting_document = None
        return True

    def save(self, design, document, new_project):
        settings = self.store.settings
        destination = self.find_destination(design, document, new_project)
        if destination is None:
            return
        folder, name = destination.folder, destination.name
        description = ""
        if settings["prompt_revision_name"]:
            description = self.dialogs.ask(
                f"Revision description for {name} (optional):\n"
                "Example: M6 holes or wider base. Leave empty for a numbered revision.", "ZenExport - Revision")
            if description is None:
                return
        migration = migrate_layout(folder, flat_models=not settings["versioned_models"])
        self.store.relocate_manifests(migration["manifest_paths"])
        if migration["moved"]:
            self.logger.info("Organized %d existing files into paired revision folders", migration["moved"])
        context_id = bind_context(design, self.store, folder, name, destination.context_id)
        self.rename_tab(document, name)
        snapshot = capture_snapshot(design, include_parts=settings["profile"] == "full")

        def export(job, filename):
            if not document.isValid or self.app.activeDocument != document:
                raise RuntimeError("The active document changed during export")
            return export_file(self.app, design, settings["mesh_quality"], job, filename, self.logger)

        progress = Progress(self.ui)
        try:
            revision_folder, report = run_save(folder, name, snapshot, settings, export, progress.update, self.logger,
                                               description, context_id, destination.after)
        finally:
            progress.close()
        if report["status"] == "success":
            self.store.record_success(context_id, folder / report["manifest"], snapshot.fingerprint,
                                      file_identity(document))
        self.logger.info("Export %s: %s (%.4fs)", revision_folder, report["status"], report["seconds"])
        self.show_result(revision_folder, report)
        if settings["open_folder"]:
            self.open_folder(folder)

    def find_destination(self, design, document, new_project):
        if new_project:
            return self.ask_destination(document, str(uuid.uuid4()))
        try:
            context = resolve_context(design, self.store)
        except legacy.AmbiguousProject as error:
            context = self.ask_candidate(error)
            if context is None:
                return None
        if context is None:
            return self.ask_destination(document)
        name = sanitize_filename(context.get("name") or design_display_name(document.name))
        destination = Destination(Path(context["root"]), name, context.get("context_id"))
        if not destination.folder.is_dir():
            return self.replace_missing(destination, context)
        self.logger.info("Resuming saved project: %s", destination.folder)
        return destination

    def ask_destination(self, document, context_id=None):
        name = design_display_name(document.name)
        parent = self.dialogs.pick_folder(f"ZenExport: Select parent folder for {name}")
        if parent is None:
            return None
        name = self.dialogs.ask("Project folder name:", default=name)
        if name is None:
            return None
        name = sanitize_filename(name, fallback="")
        if not name:
            self.dialogs.show("Enter a project name containing at least one valid character.")
            return None
        return Destination((Path(parent) / name).resolve(), name, context_id)

    def ask_candidate(self, error):
        options = "\n".join(f"{number}: {item['root']}" for number, item in enumerate(error.candidates, 1))
        choice = self.dialogs.ask(f"Multiple saved folders match '{error.name}'.\n{options}\n\n"
                                  "Enter the number of the existing project to continue:", default="1")
        if choice is None:
            return None
        if choice not in map(str, range(1, len(error.candidates) + 1)):
            self.dialogs.show("Select one of the listed project numbers.")
            return None
        return error.candidates[int(choice) - 1]

    def replace_missing(self, destination, context):
        """Ask where a project whose folder is gone should continue."""
        name = destination.name
        if not self.dialogs.confirm(
                f"The saved project folder is unavailable:\n{destination.folder}\n\n"
                "Click OK to choose the folder if it moved, or a new place to continue.\n"
                "Click Cancel to stop, for example to reconnect the drive. Nothing has been saved yet."):
            return None
        picked = self.dialogs.pick_folder(f"ZenExport: Select the {name} folder, or a parent folder for a new one")
        if picked is None:
            return None
        folder, certain = locate_project(Path(picked).resolve(), name, context)
        if not certain and not self.dialogs.confirm(
                f"This folder has revisions, but not the last save of {name}:\n{folder}\n\n"
                "Click OK to continue there only if it belongs to this design."):
            return None
        self.logger.info("Moved project %s from %s to %s", name, destination.folder, folder)
        return Destination(folder, name, destination.context_id, last_revision(context))

    def rename_tab(self, document, name):
        # Fusion allows renaming only before the first cloud save.
        try:
            if not document.isSaved and document.name != name:
                document.name = name
        except Exception:
            self.logger.exception("Could not rename the tab to %s", name)

    def show_result(self, revision_folder, report):
        saved = sum(item["success"] for item in report["files"])
        title = {"success": "Complete", "partial": "Incomplete", "cancelled": "Cancelled"}[report["status"]]
        kept = "".join(f"Kept your own file as: {path}\n" for path in report.get("kept_files", ()))
        self.dialogs.show(f"ZenExport: {title}\n{revision_folder}\n\n"
                          f"Files: {saved}/{report['planned_files']} saved; {len(report['files']) - saved} failed.\n"
                          f"Duration: {report['seconds']:.1f}s\n"
                          f"Models: {report['folders']['models']}\n{kept}"
                          f"Details: {report['manifest']}")

    def open_folder(self, folder):
        try:
            if sys.platform == "win32":
                os.startfile(str(folder))
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
        except Exception:
            self.logger.exception("Could not open export folder")
