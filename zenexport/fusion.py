"""Write files with Fusion's export API."""

import zipfile

import adsk.core
import adsk.fusion


def export_file(app, design, mesh_quality, job, filename, logger):
    if job.format == "png":
        return app.activeViewport.saveAsImageFile(filename, 400, 400)
    manager = design.exportManager
    options = _export_options(manager, mesh_quality, job, filename)
    if options is None:
        raise RuntimeError(f"Fusion could not create {job.format} export options")
    if manager.execute(options):
        return True
    error = app.getLastError()
    # Fusion reports failure for a component sketched on another component's face,
    # yet writes a component archive that opens and stays editable.
    if job.format == "f3d" and job.geometry is not None and is_complete_archive(filename):
        logger.warning("Kept %s, which Fusion reported as failed: %s", job.path, error)
        return True
    raise RuntimeError(f"Fusion could not export {job.format}: {error}")


def _export_options(manager, mesh_quality, job, filename):
    if job.format == "stl":
        options = manager.createSTLExportOptions(job.geometry, filename)
        if options:
            # STL carries no units. Slicers interpret coordinates as mm,
            # while Fusion initializes this option from the design units.
            options.unitType = adsk.fusion.DistanceUnits.MillimeterDistanceUnits
            levels = adsk.fusion.MeshRefinementSettings
            options.meshRefinement = {"low": levels.MeshRefinementLow, "medium": levels.MeshRefinementMedium,
                                      "high": levels.MeshRefinementHigh}[mesh_quality]
            options.sendToPrintUtility = False
        return options
    create = manager.createFusionArchiveExportOptions if job.format == "f3d" else manager.createSTEPExportOptions
    return create(filename) if job.geometry is None else create(filename, job.geometry)


def is_complete_archive(path):
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.testzip() is None
    except (OSError, zipfile.BadZipFile):
        return False


class Progress:
    """Fusion's progress dialog, shown from the first file until close."""

    def __init__(self, ui):
        self.ui = ui
        self.dialog = None

    def update(self, index, total, path):
        if self.dialog is None:
            self.dialog = self.ui.createProgressDialog()
            self.dialog.cancelButtonText = "Stop after current file"
            self.dialog.isCancelButtonShown = True
            self.dialog.show("ZenExport", "Preparing export", 0, total, 0)
        self.dialog.progressValue = index
        self.dialog.message = f"{index + 1}/{total}: {path}"
        return not self.dialog.wasCancelled

    def close(self):
        if self.dialog:
            self.dialog.hide()


class Dialogs:
    """Every question and message ZenExport shows. A question returns None when the user cancels."""

    def __init__(self, ui):
        self.ui = ui

    def show(self, text):
        self.ui.messageBox(text, "ZenExport")

    def confirm(self, text):
        answer = self.ui.messageBox(text, "ZenExport", adsk.core.MessageBoxButtonTypes.OKCancelButtonType)
        return answer == adsk.core.DialogResults.DialogOK

    def ask(self, prompt, title="ZenExport", default=""):
        value, cancelled = self.ui.inputBox(prompt, title, default)
        return None if cancelled else value.strip()

    def pick_folder(self, title):
        dialog = self.ui.createFolderDialog()
        dialog.title = title
        return dialog.folder if dialog.showDialog() == adsk.core.DialogResults.DialogOK else None
