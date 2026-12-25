"""Plan and run one save. Fusion's part is a single callback, so this runs without Fusion."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath
import time
import uuid

from .config import (CAD_DIRECTORY, INFO_DIRECTORY, MANIFEST_FILENAME, MODEL_DIRECTORY, PREVIEW_FILENAME,
                     PROFILES, VERSION)
from .files import atomic_json
from .names import NameAllocator, revision_label, revision_number, sanitize_filename
from .project import Project


@dataclass
class ExportJob:
    format: str
    path: str
    geometry: object = None
    required: bool = True


def stl_folder(revision, settings):
    """STLs of a flat Models folder wait beside the manifest until all of them have exported."""
    if settings["versioned_models"]:
        return PurePosixPath(MODEL_DIRECTORY, revision)
    return PurePosixPath(INFO_DIRECTORY, revision, "STL")


def plan_exports(snapshot, name, revision, settings):
    profile = PROFILES[settings["profile"]]
    if profile["parts"] and not snapshot.parts_collected:
        raise ValueError("Per-part export requires a complete assembly snapshot")
    cad = PurePosixPath(CAD_DIRECTORY, revision)
    stem = f"{sanitize_filename(name)}_{revision_label(revision_number(revision))}"
    jobs = [ExportJob("f3d", str(cad / f"{stem}.f3d"))]
    if profile["step"]:
        jobs.append(ExportJob("step", str(cad / f"{stem}.step")))
    if profile["parts"]:
        root, *others = snapshot.components
        stls = _stl_paths(snapshot, name, stl_folder(revision, settings), settings["versioned_models"])
        for part in (root, *others):
            jobs.extend(ExportJob("stl", str(next(stls)), body) for _, body in part.bodies)
            if part is not root:
                jobs.extend(ExportJob(extension, str(cad / "Components" / part.folder / f"{part.folder}.{extension}"),
                                      part.component) for extension in ("step", "f3d"))
    if settings["thumbnail"]:
        jobs.append(ExportJob("png", str(PurePosixPath(INFO_DIRECTORY, revision, PREVIEW_FILENAME)), required=False))
    return jobs


def _stl_paths(snapshot, name, folder, versioned):
    count = Counter(body_name.casefold() for part in snapshot.components for body_name, _ in part.bodies)
    names = NameAllocator()
    for index, part in enumerate(snapshot.components):
        for body_name, _ in part.bodies:
            if versioned:
                # The root is named after the document, e.g. "(Unsaved)"; its bodies need no folder.
                yield (folder / part.folder if index else folder) / f"{body_name}.stl"
                continue
            # Name every clashing body, so a file never becomes a different part
            # when components are reordered.
            if count[body_name.casefold()] > 1:
                body_name = f"{part.folder if index else name} {body_name}"
            yield folder / f"{names.allocate(body_name)}.stl"


def run_save(folder, name, snapshot, settings, export, progress=None, logger=None,
             description="", context_id=None, after=0):
    """Save one revision; return its CAD folder and its report.

    export(job, temporary_path) must return a truthful success boolean. Each output is
    staged beside its destination and then renamed. A partial revision is kept for
    inspection; the manifest, rather than a revision folder, defines success.
    """
    started = time.perf_counter()
    project = Project(folder)
    versioned = settings["versioned_models"]
    revision = project.reserve(description, models=versioned, after=after)
    jobs = plan_exports(snapshot, name, revision, settings)
    flat = not versioned and PROFILES[settings["profile"]]["parts"]
    stls = stl_folder(revision, settings)
    manifest = project.info / revision / MANIFEST_FILENAME
    report = {
        "schema_version": 3, "zenexport_version": VERSION,
        "started_at": _now(), "status": "in_progress",
        "project_name": name, "version": revision_label(revision_number(revision)),
        "revision_name": description.strip(), "revision_folder": revision,
        "manifest": project.relative(manifest),
        "folders": {"cad": f"{CAD_DIRECTORY}/{revision}",
                    "models": str(stls) if versioned or flat else MODEL_DIRECTORY,
                    "info": f"{INFO_DIRECTORY}/{revision}"},
        "profile": settings["profile"], "mesh_quality": settings["mesh_quality"],
        "fingerprint": snapshot.fingerprint,
        "snapshot_seconds": round(snapshot.capture_seconds, 4),
        "parts_collected": snapshot.parts_collected,
        "occurrences_visited": snapshot.occurrences_visited,
        "component_definitions": len(snapshot.components),
        "planned_files": len(jobs), "files": [],
    }
    atomic_json(manifest, report)
    cancelled = False
    for index, job in enumerate(jobs):
        if progress and not progress(index, len(jobs), job.path):
            cancelled = True
            break
        item = _export_file(project, job, export, logger)
        report["files"].append(item)
        project.record(revision, item)
    if flat and not cancelled:
        _publish(project, revision, report, context_id, logger)
    staging = project.folder / stls
    if flat and staging.is_dir() and not any(staging.iterdir()):
        staging.rmdir()
    # A cancelled save stays cancelled; an STL left behind in Models is as incomplete as one never written.
    failed = any(item["required"] and not item["success"] for item in report["files"])
    report["status"] = "cancelled" if cancelled else "partial" if failed else "success"
    report["seconds"] = round(time.perf_counter() - started, 4)
    report["finished_at"] = _now()
    atomic_json(manifest, report)
    return project.cad / revision, report


def _export_file(project, job, export, logger):
    started = time.perf_counter()
    target = project.folder / job.path
    temporary = target.with_name(f".zenexport-{uuid.uuid4().hex}{target.suffix}")
    item = {"format": job.format, "path": job.path, "required": job.required, "success": False}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not export(job, str(temporary)):
            raise RuntimeError("Fusion reported an unsuccessful export")
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError("Fusion did not create a non-empty output file")
        temporary.replace(target)
        item.update(success=True, bytes=target.stat().st_size)
    except Exception as error:
        item["error"] = str(error)
        if logger:
            logger.exception("Export failed: %s", job.path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError as error:
            item["cleanup_error"] = str(error)
            if logger:
                logger.exception("Could not remove staged file: %s", temporary)
    item["seconds"] = round(time.perf_counter() - started, 4)
    return item


def _publish(project, revision, report, context_id, logger):
    stls = [item for item in report["files"] if item["format"] == "stl"]
    if not all(item["success"] for item in stls):
        return
    kept, removed = project.publish(revision, stls, context_id, logger)
    if kept:
        report["kept_files"] = kept
    if removed is not None:
        report["removed_files"] = removed
        report["folders"]["models"] = MODEL_DIRECTORY


def _now():
    return datetime.now(timezone.utc).isoformat()
