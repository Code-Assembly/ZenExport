"""Move projects from earlier layouts into matching CAD, Models and _Info revision folders."""

import hashlib
import json
import os
from pathlib import Path
import shutil

from .config import (CAD_DIRECTORY, EVENTS_FILENAME, INFO_DIRECTORY, MANIFEST_FILENAME, MODEL_DIRECTORY,
                     OLD_REVISION_DIRECTORY, PREVIEW_FILENAME)
from .files import atomic_json, json_line, same_content, unused_path
from .names import revision_label, revision_number

CAD_SUFFIXES = (".f3d", ".f3z", ".step", ".stp")
UNVERSIONED = "_Legacy_unversioned"
SCHEMA = 3


def migrate_layout(folder, flat_models=False):
    """Move only inside the project; never replace a conflicting file.

    All paths and conflicts are checked before the first move. Native files keep their
    bytes and original reports are backed up before their paths are updated. Empty old
    folders are removed without recursion. A journal lets a later save finish an
    interrupted migration.
    """
    folder = Path(folder).resolve()
    if not folder.is_dir():
        return {"moved": 0, "manifest_paths": {}}
    migration = Migration(folder)
    migration.add_old_revisions()
    if not flat_models:
        # With flat Models, the folder holds the current export and the user's own files.
        migration.add_loose_models()
    migration.add_strays()
    return migration.run()


class Migration:
    def __init__(self, folder):
        self.folder = folder
        self.moves = {}
        self.reports = {}  # target: (original bytes or None, new content)
        self.emptied = []
        self.journal = self.inside(folder / INFO_DIRECTORY / "_Migration/layout_moves.json")
        self.manifest_moves = {}
        if self.journal.is_file():
            saved = json.loads(self.journal.read_text(encoding="utf-8"))
            self.manifest_moves = dict(saved.get("manifest_paths", {}))
            for path in (*self.manifest_moves, *self.manifest_moves.values()):
                self.from_journal(path)
            for pending in saved.get("pending_rewrites", []):
                self.reports[self.from_journal(pending["target"])] = (None, pending["payload"])

    def inside(self, path):
        if self.folder not in path.resolve().parents:
            raise ValueError(f"Migration path is outside the project: {path}")
        return path

    def from_journal(self, path):
        if Path(path).is_absolute():
            raise ValueError(f"Migration journal path is not project-relative: {path}")
        return self.inside(self.folder / path)

    def relative(self, path):
        return path.relative_to(self.folder).as_posix()

    def move(self, source, target):
        if self.inside(source).resolve() != self.inside(target).resolve():
            self.moves[source] = target

    def add_old_revisions(self):
        for parent in (self.folder / OLD_REVISION_DIRECTORY, self.folder / CAD_DIRECTORY):
            for source in _revisions(parent):
                self.inside(source)
                # Already organized CAD-only history needs no recursive scan.
                if parent.name == OLD_REVISION_DIRECTORY or any(
                        (source / name).exists() for name in (MODEL_DIRECTORY, CAD_DIRECTORY, INFO_DIRECTORY,
                                                              MANIFEST_FILENAME, EVENTS_FILENAME, PREVIEW_FILENAME)):
                    self.add_revision(source)

    def add_revision(self, source):
        label = source.name
        for path in source.rglob("*"):
            if path.is_file():
                self.move(path, self.folder / _new_path(label, path.relative_to(source)))
        info = self.folder / INFO_DIRECTORY / label
        schema = 0
        manifest = next((path for path in (source / INFO_DIRECTORY / MANIFEST_FILENAME, source / MANIFEST_FILENAME)
                         if path.is_file()), None)
        if manifest:
            original = self.inside(manifest).read_bytes()
            report = json.loads(original.decode("utf-8-sig"))
            schema = report.get("schema_version", 1)
            if schema < SCHEMA:
                for item in report.get("files", []):
                    item["path"] = _new_path(label, item["path"]).as_posix()
            target = info / MANIFEST_FILENAME
            report.update(schema_version=SCHEMA, version=revision_label(revision_number(label)),
                          revision_folder=label, manifest=self.relative(target),
                          folders={"cad": f"{CAD_DIRECTORY}/{label}", "models": f"{MODEL_DIRECTORY}/{label}",
                                   "info": f"{INFO_DIRECTORY}/{label}"})
            self.manifest_moves[self.relative(manifest)] = self.relative(target)
            self.reports[target] = (original, report)
        for events in (source / EVENTS_FILENAME, source / INFO_DIRECTORY / EVENTS_FILENAME):
            if events.is_file():
                original = self.inside(events).read_bytes()
                items = [json.loads(line) for line in original.decode("utf-8-sig").splitlines() if line.strip()]
                if schema < SCHEMA:
                    for item in items:
                        item["path"] = _new_path(label, item["path"]).as_posix()
                self.reports[info / EVENTS_FILENAME] = (original, items)
        self.emptied.append(source)

    def add_loose_models(self):
        """Keep exports from before versioned STLs unversioned, rather than guess their revision."""
        models = self.folder / MODEL_DIRECTORY
        if not models.is_dir():
            return
        for child in models.iterdir():
            if child.name.startswith("_") or (child.is_dir() and revision_number(child.name) is not None):
                continue
            for path in [child] if child.is_file() else child.rglob("*"):
                suffix = path.suffix.lower()
                if path.is_file() and suffix in (".stl", *CAD_SUFFIXES):
                    category = MODEL_DIRECTORY if suffix == ".stl" else CAD_DIRECTORY
                    # Each switch away from flat Models retires STLs that can share a name.
                    self.move(path, unused_path(self.folder / category / UNVERSIONED / path.relative_to(models), path))
            if child.is_dir():
                self.emptied.append(child)

    def add_strays(self):
        info = self.folder / INFO_DIRECTORY
        preview = self.folder / PREVIEW_FILENAME
        if preview.is_file():
            self.move(preview, info / UNVERSIONED / PREVIEW_FILENAME)
        old = self.folder / OLD_REVISION_DIRECTORY
        claims = old / INFO_DIRECTORY / "version_reservations"
        if claims.is_dir():
            for path in claims.iterdir():
                if path.is_file():
                    self.move(path, info / claims.name / path.name)
        if old.is_dir():
            self.emptied.append(old)

    def run(self):
        self.check()
        if self.moves or self.reports:
            self.write_journal(self.reports)
            self.back_up_reports()
            for source, target in self.moves.items():
                _move(self.inside(source), self.inside(target))
            for target, (_, content) in self.reports.items():
                self.write_report(target, content)
        for source in self.emptied:
            self.remove_empty(source)
        if self.moves or self.reports:
            self.write_journal({})
        return {"moved": len(self.moves),
                "manifest_paths": {str(self.from_journal(old).resolve()): str(self.from_journal(new).resolve())
                                   for old, new in self.manifest_moves.items()}}

    def check(self):
        planned = {}
        for source, target in self.moves.items():
            if target in planned and not same_content(planned[target], source):
                raise FileExistsError(f"Different old exports map to the same destination: {target}")
            if target.exists() and not same_content(target, source):
                raise FileExistsError(f"A different file already exists at {target}")
            planned[target] = source

    def write_journal(self, reports):
        atomic_json(self.journal, {
            "schema_version": 1, "manifest_paths": self.manifest_moves,
            "pending_rewrites": [{"target": self.relative(target), "payload": content,
                                  "events": isinstance(content, list)}
                                 for target, (_, content) in reports.items()]})

    def back_up_reports(self):
        for target, (original, _) in self.reports.items():
            if original is None:
                continue
            name = f"{target.name}.{hashlib.sha256(original).hexdigest()[:12]}.bak"
            backup = self.inside(self.journal.parent / target.parent.name / name)
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                with backup.open("xb") as stream:
                    stream.write(original)
            elif backup.read_bytes() != original:
                raise FileExistsError(f"The original report backup has different content: {backup}")

    def write_report(self, target, content):
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, list):
            temporary = target.with_suffix(".migration.tmp")
            with temporary.open("w", encoding="utf-8") as stream:
                stream.writelines(map(json_line, content))
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(target)
            return
        for item in content.get("files", []):
            if item.get("success"):
                output = self.inside(self.folder / item["path"])
                if not output.is_file() or output.stat().st_size != item.get("bytes", output.stat().st_size):
                    raise OSError(f"A migrated output does not match its original report: {output}")
        atomic_json(target, content)

    def remove_empty(self, source):
        if not source.is_dir():
            return
        nested = [path for path in source.rglob("*") if path.is_dir()]
        for path in sorted([*nested, source], key=lambda item: len(item.parts), reverse=True):
            if not any(self.inside(path).iterdir()):
                path.rmdir()  # Empty only: never recursively delete a project directory.


def _revisions(parent):
    if not parent.is_dir():
        return []
    return [path for path in parent.iterdir() if path.is_dir() and revision_number(path.name) is not None]


def _new_path(label, old):
    """Where a file of an old revision folder belongs, relative to the project."""
    old = Path(old)
    if old.is_absolute() or ".." in old.parts or not old.parts:
        raise ValueError(f"Unsafe path in old report: {old}")
    category = old.parts[0] if len(old.parts) > 1 else None
    rest = Path(*old.parts[1:])
    suffix = old.suffix.lower()
    if suffix in CAD_SUFFIXES:
        if category == MODEL_DIRECTORY:
            return Path(CAD_DIRECTORY, label, "Components", rest)
        return Path(CAD_DIRECTORY, label, rest if category == CAD_DIRECTORY else old)
    if suffix == ".stl":
        return Path(MODEL_DIRECTORY, label, rest if category == MODEL_DIRECTORY else old)
    return Path(INFO_DIRECTORY, label, rest if category == INFO_DIRECTORY else old)


def _move(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not same_content(source, target):
            raise FileExistsError(f"Destination changed during migration: {target}")
    else:
        try:
            os.link(source, target)  # exclusive, byte-preserving, same-filesystem fast path
        except FileExistsError:
            raise
        except OSError:
            _copy(source, target)
    source.unlink()


def _copy(source, target):
    created = False
    try:
        with source.open("rb") as original, target.open("xb") as copy:
            created = True
            shutil.copyfileobj(original, copy)
            copy.flush()
            os.fsync(copy.fileno())
        if not same_content(source, target):
            raise OSError(f"Copied payload verification failed: {source}")
        shutil.copystat(source, target)
    except Exception:
        if created:
            target.unlink()
        raise
