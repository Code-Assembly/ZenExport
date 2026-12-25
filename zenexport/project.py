"""A project folder: numbered versions in CAD, the latest STLs in Models, records in _Info.

A version is built in a hidden folder and appears under its own name only when it is
finished, so a crash can't leave a half-finished version.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

from . import __version__

ABANDONED_AFTER = 24 * 3600


def safe_name(name, fallback="Unnamed"):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip(" .")[:100].strip(" .") or fallback
    reserved = re.match(r"(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name, re.IGNORECASE)
    return f"_{name}" if reserved else name


def version_number(folder_name):
    match = re.match(r"v(\d+)(?=$|[ _-])", folder_name, re.IGNORECASE)
    return int(match[1]) if match else None


def unique_name(name, used):
    """name, or name__2 and so on; used holds lowercase names because disks often ignore case."""
    candidate, number = name, 2
    while candidate.casefold() in used:
        candidate, number = f"{name}__{number}", number + 1
    used.add(candidate.casefold())
    return candidate


def content_hash(path):
    value = hashlib.sha256()
    with open(path, "rb") as stream:
        while block := stream.read(1 << 20):
            value.update(block)
    return value.hexdigest()


def write_json(path, data):
    """Replace path in one step, so a crash leaves either the old file or the new one."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".zenexport-")
    try:
        with open(handle, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        reason = "it is not a JSON object"
    except ValueError as error:
        reason = error
    raise ValueError(f"Cannot read {path}: {reason}. Repair it or move it away.")


@dataclass
class File:
    """One file of a version. write(path) raises an error if it can't."""
    path: str
    write: object
    required: bool = True


@dataclass
class Result:
    folder: Path
    failures: dict
    kept: list
    models_updated: bool


class Stopped(Exception):
    """The user stopped the save."""


class Project:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.cad = self.folder / "CAD"
        self.models = self.folder / "Models"
        self.info = self.folder / "_Info"
        self.record = self.info / "project.json"
        self.previews = []  # Hashes that <name>_latest.png can have if the user didn't change it.
        if self.record.exists():
            data = read_json(self.record)
            self.designs, self.stls = data["designs"], data["stls"]
            self.previews = data.get("previews", [])
        else:
            self.designs, self.stls = _records_of_6_2(self.info)

    def write_record(self):
        self.info.mkdir(parents=True, exist_ok=True)
        write_json(self.record, {"designs": self.designs, "stls": self.stls, "previews": self.previews})

    def versions(self):
        """Every number in use, including those in the folders of earlier ZenExport versions."""
        old = self.folder / "Revisions"
        numbers = set()
        for parent in (self.cad, self.models, self.info, self.info / "version_reservations",
                       old, old / "_Info/version_reservations"):
            if parent.is_dir():
                numbers |= {version_number(path.name.removeprefix(".")) for path in parent.iterdir()
                            if path.suffix.lower() != ".stl"}
        return numbers - {None}

    def _start_version(self, after):
        """Claim the next number by creating its hidden folder."""
        self.cad.mkdir(parents=True, exist_ok=True)
        for leftover in self.cad.glob(".v*-saving"):
            if _age(leftover) > ABANDONED_AFTER:
                shutil.rmtree(leftover, ignore_errors=True)
        while True:
            number = max({after, *self.versions()}) + 1
            hidden = self.cad / f".v{number:02d}-saving"
            try:
                hidden.mkdir()
            except FileExistsError:
                continue
            # Another Fusion may have finished this number since versions() looked.
            if not any(version_number(path.name) == number for path in self.cad.iterdir()):
                return f"v{number:02d}", hidden
            hidden.rmdir()

    def save(self, design_id, plan, description="", keep_stls=False, after=0, progress=None, log=None):
        """Save one version. plan(label) lists its files; those in STL/ also go to Models.

        progress(index, total, path) returns False to stop. A failed file leaves the
        version incomplete, but a version without any file is an error.
        """
        started = time.perf_counter()
        label, hidden = self._start_version(after)
        try:
            files = plan(label)
            failures, optional = {}, {}
            for index, file in enumerate(files):
                if progress and not progress(index, len(files), file.path):
                    raise Stopped
                target = hidden / file.path
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    file.write(str(target))
                    if not target.is_file() or not target.stat().st_size:
                        raise RuntimeError("Fusion wrote no file")
                except Exception as error:
                    if log:
                        log.exception("Could not save %s", file.path)
                    (failures if file.required else optional)[file.path] = str(error) or type(error).__name__
                    target.unlink(missing_ok=True)
            if files and len(failures) + len(optional) == len(files):
                raise RuntimeError(f"No file could be saved. {next(iter((failures or optional).values()))}")
            stls = [file.path for file in files if file.path.startswith("STL/")]
            publish = bool(stls) and not failures.keys() & set(stls)
            saved = [file.path for file in files if file.path not in failures | optional]
            if publish and not keep_stls:
                saved = [path.replace("STL/", "Models/", 1) for path in saved]
            report = {"version": label, "description": description, "design": design_id, "zenexport": __version__,
                      "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "seconds": round(time.perf_counter() - started, 2),
                      "files": saved, "failed": failures | optional}
            (hidden / "save.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            note = re.sub(r"\s+", "-", safe_name(description, ""))[:60].strip(" ._-")
            folder = self.cad / (f"{label}_{note}" if note else label)
            hidden.rename(folder)
        except BaseException:
            shutil.rmtree(hidden, ignore_errors=True)
            for empty in (self.cad, self.folder):
                if empty.is_dir() and not any(empty.iterdir()):
                    empty.rmdir()
            raise
        # From here on the version exists, so a problem is reported instead of raised.
        result = Result(folder, failures, [], False)
        try:
            if design_id not in self.designs:
                self.designs.append(design_id)
                self.write_record()
            if publish:
                self._update_models(design_id, [folder / path for path in stls], keep_stls, result, log)
        except OSError as error:
            if log:
                log.exception("Could not update %s", self.folder)
            failures["Models"] = str(error)
        archive = next((file.path for file in files if "/" not in file.path and file.path.endswith(".f3d")), None)
        if archive:
            name = Path(archive).stem.removesuffix(f"_{label}")
            if archive in saved:
                self._link_latest(folder / archive, name, log)
            if "preview.png" in saved:
                self._copy_preview(folder / "preview.png", name, log)
        return result

    def _link_latest(self, archive, name, log):
        """Point <name>_latest.f3d in the project folder at archive, if the disk allows links."""
        link, temporary = self.folder / f"{name}_latest.f3d", self.folder / f".{name}_latest.f3d"
        try:
            if os.path.lexists(link) and not _is_latest_link(link):
                if log:
                    log.warning("%s is not ZenExport's link, so it was left alone", link)
                return
            temporary.unlink(missing_ok=True)
            # Relative, so that it still works after the project is moved or renamed.
            os.symlink(archive.relative_to(self.folder), temporary)
            os.replace(temporary, link)
            for old in self.folder.glob("*_latest.f3d"):
                if old.name not in (link.name, temporary.name) and _is_latest_link(old):
                    old.unlink()
        except OSError as error:
            # Windows needs Developer Mode for links, and some disks have none.
            if log:
                log.warning("Could not link %s: %s", link, error)

    def _copy_preview(self, preview, name, log):
        """Copy preview to <name>_latest.png in the project folder, unless the user has a file there."""
        target, temporary = self.folder / f"{name}_latest.png", self.folder / f".{name}_latest.png"
        try:
            ours = {path: value for path in self.folder.glob("*_latest.png")
                    if path.is_file() and (value := content_hash(path)) in self.previews}
            if os.path.lexists(target) and target not in ours:
                if log:
                    log.warning("%s is not ZenExport's picture, so it was left alone", target)
                return
            # Record first: after a crash the next save still recognises either picture.
            self.previews = sorted({*ours.values(), content_hash(preview)})
            self.write_record()
            try:
                shutil.copyfile(preview, temporary)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
            for old in ours.keys() - {target}:
                old.unlink(missing_ok=True)
        except OSError as error:
            if log:
                log.warning("Could not update %s: %s", target, error)

    def _update_models(self, design_id, stls, keep, result, log):
        """Put stls in Models in place of the design's previous ones, and move the user's files aside."""
        self.models.mkdir(exist_ok=True)
        previous = self.stls
        hashes = {path.name.casefold(): content_hash(path) for path in stls}
        # Record first: after a crash the next save still recognises whatever was replaced.
        self.stls = {**previous, **{key: {"design": design_id, "sha256": [*previous.get(key, {}).get("sha256", []), value]}
                                    for key, value in hashes.items()}}
        self.write_record()
        for path in stls:
            target, key = self.models / path.name, path.name.casefold()
            try:
                if target.exists() and not _is_ours(target, previous.get(key)):
                    used = {other.stem.casefold() for other in self.models.iterdir()}
                    aside = target.with_name(unique_name(f"{target.stem}__kept", used) + target.suffix)
                    target.rename(aside)
                    result.kept.append(aside.name)
                if keep:
                    copy = self.models / f".{path.name}"
                    try:
                        shutil.copyfile(path, copy)
                        copy.replace(target)
                    finally:
                        copy.unlink(missing_ok=True)
                else:
                    path.replace(target)
                self.stls[key]["sha256"] = [hashes[key]]
            except OSError as error:
                if log:
                    log.exception("Could not replace %s", target)
                result.failures[f"Models/{path.name}"] = str(error)
        result.models_updated = not any(path.startswith("Models/") for path in result.failures)
        if result.models_updated:
            for path in list(self.models.iterdir()):
                key = path.name.casefold()
                owner = self.stls.get(key, {}).get("design")
                if key not in hashes and owner in (None, design_id) and _is_ours(path, self.stls.get(key)):
                    path.unlink()
            self.stls = {key: value for key, value in self.stls.items()
                         if key in hashes or value["design"] not in (None, design_id)}
        if not keep and stls and not any(stls[0].parent.iterdir()):
            stls[0].parent.rmdir()
        self.write_record()


def _age(folder):
    try:
        return time.time() - max(path.stat().st_mtime for path in (folder, *folder.rglob("*")))
    except FileNotFoundError:
        return 0  # Another Fusion is working in it.


def _is_latest_link(path):
    return path.is_symlink() and Path(os.readlink(path)).parts[0] == "CAD"


def _is_ours(path, record):
    """Whether path still holds exactly what ZenExport wrote; a changed file is the user's."""
    if not record or not path.is_file():
        return False
    # Versions before 6.2 of this fork recorded only the size.
    return content_hash(path) in record["sha256"] or path.stat().st_size == record.get("size")


def _records_of_6_2(info):
    """The designs and STLs that ZenExport up to 6.2 recorded in this project."""
    designs, stls = [], {}
    ledgers = [path for path in info.glob("*/export_events.jsonl") if version_number(path.parent.name) is not None]
    for ledger in sorted(ledgers, key=lambda path: version_number(path.parent.name)):
        for line in ledger.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue  # A crash can leave a torn last line.
            design_id = event.get("context_id")
            if design_id and design_id not in designs:
                designs.append(design_id)
            path = Path(event.get("path", ""))
            if event.get("success") and path.parent == Path("Models"):
                known = {"sha256": [event["sha256"]]} if "sha256" in event else {"sha256": [], "size": event["bytes"]}
                stls[path.name.casefold()] = {"design": design_id, **known}
    return designs, stls


def _has_design(folder, design_id):
    try:
        return design_id in Project(folder).designs
    except (OSError, ValueError, KeyError):
        return False  # Not a project, or one we may not read.


def find_moved(picked, name, design_id):
    """The project in the picked folder, or directly below it under any name.

    Returns a folder to use and whether it is known to be right: the design's own
    project, or a place without versions.
    """
    folders = [picked, picked / name, *(path for path in picked.iterdir() if path.is_dir() and path.name != name)]
    own = [folder for folder in folders if _has_design(folder, design_id)]
    if own and (own[0] in folders[:2] or len(own) == 1):
        return own[0], True
    folder = picked if Project(picked).versions() else picked / name
    return folder, not Project(folder).versions()
