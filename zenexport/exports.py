"""Read a Fusion design and write its files."""

from collections import Counter, defaultdict
from functools import partial
import zipfile

import adsk.fusion

from .project import File, safe_name, unique_name


def plan_files(app, design, name, version, settings, log):
    """Every file of one version; paths are relative to its folder."""
    export = partial(_export, app, design, log)
    files = [File(f"{name}_{version}.f3d", partial(export, "f3d", None))]
    if settings["export_step"]:
        files.append(File(f"{name}_{version}.step", partial(export, "step", None)))
    parts = _visible_parts(design) if settings["export_stls"] or settings["export_components"] else []
    if settings["export_components"]:
        for folder, component, _ in parts[1:]:
            files += [File(f"Components/{folder}/{folder}.{kind}", partial(export, kind, component))
                      for kind in ("f3d", "step")]
    if settings["export_stls"]:
        quality = settings["stl_quality"]
        files += [File(f"STL/{stl}.stl", partial(export, "stl", body, quality=quality))
                  for stl, body in _stl_names(name, parts)]
    if settings["preview"]:
        files.append(File("preview.png", partial(_export_preview, app), required=False))
    return files


def _visible_parts(design):
    """(folder name, component, visible bodies) of each component in use, the root first.

    Fusion returns a new object for every access, and copies of an external component can
    share an ID, so only == tells whether two components or bodies are the same. Grouping
    by ID and name first keeps large assemblies fast.
    """
    parts, used, same_id, same_name = [], set(), defaultdict(list), defaultdict(list)

    def add(component, bodies):
        part = next((part for part in same_id[component.id] if part[1] == component), None)
        if part is None:
            part = (unique_name(safe_name(component.name), used), component, [])
            parts.append(part)
            same_id[component.id].append(part)
        for body in bodies:
            native = body.nativeObject or body
            known = same_name[part[0], native.name]
            if body.isVisible and native not in known:
                known.append(native)
                part[2].append(native)

    def visit(occurrences):
        for occurrence in occurrences:
            if occurrence.isVisible:
                add(occurrence.component, occurrence.bRepBodies)
                visit(occurrence.childOccurrences)

    root = design.rootComponent
    add(root, root.bRepBodies)
    visit(root.occurrences)
    return parts


def _stl_names(name, parts):
    """Name every body that shares its name after its component too, so that reordering
    components never turns a file into a different part."""
    bodies = []
    for index, (folder, _, part_bodies) in enumerate(parts):
        used = set()
        bodies += [(name if index == 0 else folder, unique_name(safe_name(body.name), used), body)
                   for body in part_bodies]
    count = Counter(body_name.casefold() for _, body_name, _ in bodies)
    used = set()
    for part, body_name, body in bodies:
        full = f"{part} {body_name}" if count[body_name.casefold()] > 1 else body_name
        yield unique_name(full, used), body


def _export(app, design, log, kind, geometry, path, quality=None):
    if app.activeDocument != design.parentDocument:
        raise RuntimeError("Another document became active during the save")
    manager = design.exportManager
    if kind == "stl":
        options = manager.createSTLExportOptions(geometry, path)
        # STL has no units and slicers assume millimetres; Fusion defaults to the design's units.
        options.unitType = adsk.fusion.DistanceUnits.MillimeterDistanceUnits
        options.meshRefinement = getattr(adsk.fusion.MeshRefinementSettings, f"MeshRefinement{quality.title()}")
        options.sendToPrintUtility = False
    else:
        create = manager.createFusionArchiveExportOptions if kind == "f3d" else manager.createSTEPExportOptions
        options = create(path) if geometry is None else create(path, geometry)
    if manager.execute(options):
        return
    error = app.getLastError()
    # Fusion reports failure for a component sketched on another component's face,
    # although the archive it writes is complete.
    if not (kind == "f3d" and geometry is not None and _is_complete_archive(path)):
        raise RuntimeError(f"Fusion could not export it: {error}")
    log.warning("Kept %s, which Fusion reported as failed: %s", path, error)


def _is_complete_archive(path):
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.testzip() is None
    except (OSError, zipfile.BadZipFile):
        return False


def _export_preview(app, path):
    if not app.activeViewport.saveAsImageFile(path, 400, 400):
        raise RuntimeError("Fusion could not save the preview")
