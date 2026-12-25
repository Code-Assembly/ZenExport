"""Versioned export orchestration with explicit outcomes and no Autodesk imports."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import uuid

from .config import (CAD_DIRECTORY, INFO_DIRECTORY, MANIFEST_FILENAME,
                     MODEL_DIRECTORY, PROFILES, VERSION)
from .layout import _digest, unused_path
from .paths import NameAllocator, reserve_version, revision_id, sanitize_filename
from .storage import atomic_json


@dataclass
class ExportJob:
    format: str
    relative_path: str
    geometry: object = None
    required: bool = True


def plan_exports(snapshot, name, version, settings, revision_folder=None):
    profile = PROFILES[settings["profile"]]
    if (profile["stl"] or profile["components"]) and not snapshot.parts_collected:
        raise ValueError("Per-part export requires a complete assembly snapshot")
    stem = f"{sanitize_filename(name)}_{version}"
    revision_folder = revision_folder or version
    cad = Path(CAD_DIRECTORY) / revision_folder
    versioned = settings["versioned_models"]
    models = Path(MODEL_DIRECTORY) / revision_folder if versioned else Path(MODEL_DIRECTORY)
    stl_names = NameAllocator()
    body_names = Counter(body_name.casefold() for target in snapshot.components for body_name, _ in target.bodies)
    info = Path(INFO_DIRECTORY) / revision_folder
    jobs = [ExportJob("f3d", (cad / (stem + ".f3d")).as_posix())]
    if profile["step"]:
        jobs.append(ExportJob("step", (cad / (stem + ".step")).as_posix()))
    for index, target in enumerate(snapshot.components):
        # The root is named after the document, e.g. "(Unsaved)"; its bodies need no folder.
        folder = models / target.folder if index else models
        if profile["stl"]:
            for body_name, body in target.bodies:
                if versioned:
                    path = folder / (body_name + ".stl")
                else:
                    # Name every clashing body, so a file never becomes a different part
                    # when components are reordered.
                    if body_names[body_name.casefold()] > 1:
                        body_name = f"{target.folder if index else name} {body_name}"
                    path = models / (stl_names.allocate(body_name) + ".stl")
                jobs.append(ExportJob("stl", path.as_posix(), body))
        if index and profile["components"]:
            component_cad = cad / "Components" / target.folder
            jobs.extend(ExportJob(fmt, (component_cad / (target.folder + "." + fmt)).as_posix(),
                                  target.component) for fmt in ("step", "f3d"))
    if settings["thumbnail"]:
        jobs.append(ExportJob("png", (info / "_preview.png").as_posix(), required=False))
    return jobs


def exported_stls(project):
    """Latest record of each STL that saves wrote directly in Models, by lowercase name."""
    ledgers = {}
    for ledger in (project / INFO_DIRECTORY).glob("*/export_events.jsonl"):
        try:
            ledgers[int(revision_id(ledger.parent.name)[1:])] = ledger
        except ValueError:
            continue
    found = {}
    for _, ledger in sorted(ledgers.items()):
        try:
            lines = ledger.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                item = json.loads(line)
            except ValueError:
                continue  # An interrupted save can leave a torn last line.
            path = Path(item["path"])
            if item["success"] and path.parent == Path(MODEL_DIRECTORY):
                found[path.name.casefold()] = item
    return found


def is_export(path, record):
    """Whether the file still holds what ZenExport wrote; anything else belongs to the user."""
    if record is None or not path.is_file() or path.stat().st_size != record["bytes"]:
        return False
    # Older records have no hash.
    return "sha256" not in record or _digest(path).hex() == record["sha256"]


def publish_models(project, report, ledger, context_id, logger):
    """Replace the STLs in Models with a complete staged set."""
    models = project / MODEL_DIRECTORY
    models.mkdir(exist_ok=True)
    previous = exported_stls(project)
    items = [item for item in report["files"] if item["format"] == "stl"]
    current = set()
    for item in items:
        staged = project / item["path"]
        target = models / staged.name
        current.add(target.name.casefold())
        try:
            if target.exists() and not is_export(target, previous.get(target.name.casefold())):
                kept = unused_path(target.with_name(f"{target.stem}__kept{target.suffix}"), target)
                target.replace(kept)
                report.setdefault("kept_files", []).append(kept.relative_to(project).as_posix())
            sha256 = _digest(staged).hex()
            staged.replace(target)
        except OSError as error:
            item.update(success=False, error=str(error))
            if logger:
                logger.exception("Could not replace %s", target)
            continue
        item["path"] = target.relative_to(project).as_posix()
        with ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(item, sha256=sha256, context_id=context_id),
                                    ensure_ascii=False) + "\n")
    if not all(item["success"] for item in items):
        return
    report["removed_files"] = []
    for stale in models.iterdir():
        record = previous.get(stale.name.casefold())
        # Another design can export to the same project folder.
        if (stale.name.casefold() not in current and is_export(stale, record)
                and record.get("context_id") in (None, context_id)):
            try:
                stale.unlink()
                report["removed_files"].append(stale.relative_to(project).as_posix())
            except OSError:
                if logger:
                    logger.exception("Could not remove old STL: %s", stale)


def execute_export(project_folder, name, snapshot, settings, export_file,
                   progress=None, logger=None, revision_name="", context_id=None, after=0):
    """export_file(job, temporary_path) must return a truthful success boolean.

    Each output is staged beside its destination and published with os.replace.
    A partial version is kept for inspection; it never advances last-success state.
    The manifest, rather than the existence of a version directory, defines success.
    Without per-revision STLs, they stay beside the manifest until every STL is exported.
    """
    project = Path(project_folder)
    versioned = settings["versioned_models"]
    flat = not versioned and PROFILES[settings["profile"]]["stl"]
    folder = reserve_version(project, revision_name, models=versioned, after=after)
    staging = project / INFO_DIRECTORY / folder.name / "STL"
    version = revision_id(folder.name)
    jobs = plan_exports(snapshot, name, version, settings, folder.name)
    manifest_relative = (Path(INFO_DIRECTORY) / folder.name / MANIFEST_FILENAME).as_posix()
    report = {
        "schema_version": 3, "zenexport_version": VERSION,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "in_progress", "project_name": name, "version": version,
        "revision_name": revision_name.strip(), "revision_folder": folder.name,
        "manifest": manifest_relative,
        "folders": {"cad": (Path(CAD_DIRECTORY) / folder.name).as_posix(),
                    "models": (Path(MODEL_DIRECTORY) / folder.name).as_posix() if versioned
                              else staging.relative_to(project).as_posix() if flat else MODEL_DIRECTORY,
                    "info": (Path(INFO_DIRECTORY) / folder.name).as_posix()},
        "profile": settings["profile"], "mesh_quality": settings["mesh_quality"],
        "fingerprint": snapshot.fingerprint,
        "snapshot_seconds": round(snapshot.capture_seconds, 4),
        "parts_collected": snapshot.parts_collected,
        "occurrences_visited": snapshot.occurrences_visited,
        "component_definitions": len(snapshot.components),
        "planned_files": len(jobs), "files": [],
    }
    manifest = project / manifest_relative
    ledger = manifest.parent / "export_events.jsonl"
    atomic_json(manifest, report)
    started = time.perf_counter()
    cancelled = False
    for index, job in enumerate(jobs):
        if progress and not progress(index, len(jobs), job.relative_path):
            cancelled = True
            break
        target = project / job.relative_path
        if flat and job.format == "stl":
            target = staging / target.name
        temporary = target.with_name(f".zenexport-{uuid.uuid4().hex}{target.suffix}")
        item_started = time.perf_counter()
        item = {"format": job.format, "path": target.relative_to(project).as_posix(), "required": job.required,
                "success": False}
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not export_file(job, str(temporary)):
                raise RuntimeError("Fusion reported an unsuccessful export")
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise RuntimeError("Fusion did not create a non-empty output file")
            temporary.replace(target)
            item.update(success=True, bytes=target.stat().st_size)
        except Exception as error:
            item["error"] = str(error)
            if logger:
                logger.exception("Export failed: %s", job.relative_path)
        finally:
            try:
                if temporary.exists():
                    temporary.unlink()
            except OSError as error:
                item["cleanup_error"] = str(error)
                if logger:
                    logger.exception("Could not remove staged file: %s", temporary)
        item["seconds"] = round(time.perf_counter() - item_started, 4)
        report["files"].append(item)
        # Append O(1) data per output; rewriting an ever-growing manifest is O(n²).
        with ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    required_failed = any(not item["success"] and item["required"] for item in report["files"])
    report["status"] = "cancelled" if cancelled else ("partial" if required_failed else "success")
    if flat:
        stls = [item for item in report["files"] if item["format"] == "stl"]
        if not cancelled and all(item["success"] for item in stls):
            publish_models(project, report, ledger, context_id, logger)
            if all(item["success"] for item in stls):
                report["folders"]["models"] = MODEL_DIRECTORY
            else:
                report["status"] = "partial"
        if staging.is_dir() and not any(staging.iterdir()):
            staging.rmdir()
    report["seconds"] = round(time.perf_counter() - started, 4)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    atomic_json(manifest, report)
    return folder, report
