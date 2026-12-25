"""One project folder on disk: its revisions, its records and the STLs it owns."""

import json
from pathlib import Path

from .config import (CAD_DIRECTORY, EVENTS_FILENAME, INFO_DIRECTORY, MANIFEST_FILENAME, MODEL_DIRECTORY,
                     OLD_REVISION_DIRECTORY)
from .files import digest, json_line, unused_path
from .names import revision_folder_name, revision_label, revision_number


class Project:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.cad = self.folder / CAD_DIRECTORY
        self.models = self.folder / MODEL_DIRECTORY
        self.info = self.folder / INFO_DIRECTORY
        self.reservations = self.info / "version_reservations"

    def relative(self, path):
        return path.relative_to(self.folder).as_posix()

    def has_revisions(self):
        return any(path.is_dir() and revision_number(path.name) is not None
                   for parent in (self.cad, self.folder / OLD_REVISION_DIRECTORY) if parent.is_dir()
                   for path in parent.iterdir())

    def holds_last_save(self, context):
        """Whether this folder has the last successful save of context, wherever it was saved."""
        recorded = context.get("last_success_manifest")
        if not recorded:
            return False
        manifest = self.info / Path(recorded).parent.name / MANIFEST_FILENAME
        try:
            report = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(report, dict) and report.get("fingerprint") == context.get("fingerprint")

    def reserve(self, description="", models=True, after=0):
        """Claim the next revision number, then create the revision's folders; return their name.

        CAD, Models, metadata and older Revisions folders share one sequence. The
        reservation files keep concurrent saves with different descriptions from
        claiming the same number. Numbers start above after, the last revision of a
        project that is now elsewhere.
        """
        self.reservations.mkdir(parents=True, exist_ok=True)
        old = self.folder / OLD_REVISION_DIRECTORY
        used = [after]
        for parent in (self.cad, self.models, self.info, self.reservations, old,
                       old / INFO_DIRECTORY / self.reservations.name):
            if parent.is_dir():
                # A flat Models folder can hold files such as "V8 engine.stl".
                used.extend(revision_number(path.name) or 0 for path in parent.iterdir()
                            if path.suffix.lower() != ".stl")
        number = max(used) + 1
        while True:
            try:
                (self.reservations / revision_label(number)).touch(exist_ok=False)
                break
            except FileExistsError:
                number += 1
        name = revision_folder_name(number, description)
        for parent in (self.cad, self.info) + ((self.models,) if models else ()):
            (parent / name).mkdir(parents=True)
        return name

    def record(self, revision, event):
        # Append O(1) data per output; rewriting an ever-growing manifest is O(n²).
        with (self.info / revision / EVENTS_FILENAME).open("a", encoding="utf-8") as stream:
            stream.write(json_line(event))

    def published_stls(self):
        """The latest record of each STL that saves wrote directly in Models, by lowercase name."""
        ledgers = [(revision_number(ledger.parent.name), ledger)
                   for ledger in self.info.glob("*/" + EVENTS_FILENAME)]
        found = {}
        for _, ledger in sorted(item for item in ledgers if item[0] is not None):
            try:
                lines = ledger.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue  # An interrupted save can leave a torn last line.
                path = Path(event["path"])
                if event["success"] and path.parent == Path(MODEL_DIRECTORY):
                    found[path.name.casefold()] = event
        return found

    def publish(self, revision, items, context_id=None, logger=None):
        """Replace the STLs in Models with a complete staged set.

        Updates each item with its new path or its error. Returns the new names of the
        user's own files that were in the way, and the old STLs removed, or None in
        place of those if an STL could not be replaced.
        """
        self.models.mkdir(exist_ok=True)
        published = self.published_stls()
        kept, current = [], set()
        for item in items:
            staged = self.folder / item["path"]
            target = self.models / staged.name
            key = target.name.casefold()
            current.add(key)
            try:
                if target.exists() and not _is_unchanged(target, published.get(key)):
                    aside = unused_path(target.with_name(f"{target.stem}__kept{target.suffix}"), target)
                    target.replace(aside)
                    kept.append(self.relative(aside))
                sha256 = digest(staged)
                staged.replace(target)
            except OSError as error:
                item.update(success=False, error=str(error))
                if logger:
                    logger.exception("Could not replace %s", target)
                continue
            item["path"] = self.relative(target)
            self.record(revision, dict(item, sha256=sha256, context_id=context_id))
        if not all(item["success"] for item in items):
            return kept, None
        removed = []
        for path in list(self.models.iterdir()):
            event = published.get(path.name.casefold())
            # Another design can export to the same project folder.
            if (path.name.casefold() in current or not _is_unchanged(path, event)
                    or event.get("context_id") not in (None, context_id)):
                continue
            try:
                path.unlink()
                removed.append(self.relative(path))
            except OSError:
                if logger:
                    logger.exception("Could not remove old STL: %s", path)
        return kept, removed


def _is_unchanged(path, event):
    """Whether the file still holds what ZenExport wrote; anything else belongs to the user."""
    if event is None or not path.is_file() or path.stat().st_size != event["bytes"]:
        return False
    # Older records have no hash.
    return "sha256" not in event or digest(path) == event["sha256"]


def last_revision(context):
    recorded = context.get("last_success_manifest")
    return revision_number(Path(recorded).parent.name) or 0 if recorded else 0


def locate_project(picked, name, context):
    """Where a missing project continues when the user picks a folder.

    Returns the folder and whether it is safe to use without asking: the project was
    found in it, directly or one level down under any name, or it has no revisions.
    """
    named = picked / name
    for folder in (picked, named):
        if Project(folder).holds_last_save(context):
            return folder, True
    moved = [folder for folder in picked.iterdir() if Project(folder).holds_last_save(context)]
    if len(moved) == 1:
        return moved[0], True
    folder = picked if Project(picked).has_revisions() else named
    return folder, not Project(folder).has_revisions()
