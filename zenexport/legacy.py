"""Find projects that versions before 6.1 saved. Nothing here runs for a design saved since."""

import json
from pathlib import Path
import uuid

from .names import design_display_name, sanitize_filename
from .store import path_key


class AmbiguousProject(ValueError):
    def __init__(self, name, candidates):
        super().__init__(f"Multiple saved project folders match {name!r}")
        self.name = name
        self.candidates = candidates


def import_projects(store, path):
    """Copy the project list of an old session_config.json into the store, keeping the original."""
    with Path(path).open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or not isinstance(data.get("contexts"), dict):
        raise ValueError(f"Invalid legacy contexts: {path}")
    current = saved_projects(store)
    merged = dict(current)
    for key, value in data["contexts"].items():
        if (isinstance(value, dict) and isinstance(value.get("name"), str)
                and isinstance(value.get("root"), str) and value["root"]):
            # The old hash is intentionally not imported as a success marker.
            merged[key] = {"root": value["root"], "name": value["name"]}
    if merged != current:
        store.data["legacy_contexts"] = merged
        store.save()


def saved_projects(store):
    projects = store.data.get("legacy_contexts", {})
    if not isinstance(projects, dict):
        raise ValueError("Invalid legacy_contexts in config.json")
    return projects


def project_context(store, value):
    """A context for an old root and name. Its ID follows from the root, so reopening gives the same one."""
    if not isinstance(value, dict) or not isinstance(value.get("root"), str):
        return None
    path = Path(value["root"]).expanduser()
    if not path.is_absolute():
        return None
    context_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "zenexport:legacy:" + path_key(path)))
    return store.get(context_id) or {"root": str(path.resolve()), "name": value.get("name") or path.name,
                                     "context_id": context_id}


def find_project(store, document_name, revision_id=None):
    """Match a design to the old project list by its exact revision, then by its name."""
    projects = saved_projects(store)
    by_revision = project_context(store, projects.get(revision_id))
    if by_revision and Path(by_revision["root"]).is_dir():
        return by_revision

    full_name = _comparable(document_name)
    base_name = _comparable(design_display_name(full_name)) if full_name else ""
    if base_name in ("", "untitled", "unnamed"):
        return by_revision
    # Exact project names win before stripping a trailing Fusion version.
    for alias in dict.fromkeys((full_name, base_name)):
        matches = {}
        for key, value in projects.items():
            if isinstance(value, dict) and alias in (_comparable(key), _comparable(value.get("name", ""))):
                context = project_context(store, value)
                if context:
                    matches.setdefault(path_key(context["root"]), context)
        candidates = [item for item in matches.values() if Path(item["root"]).is_dir()] or list(matches.values())
        if len(candidates) > 1:
            raise AmbiguousProject(document_name, candidates)
        if candidates:
            return candidates[0]
    return by_revision


def _comparable(name):
    name = str(name).strip()
    if name.lower().endswith((".f3d", ".f3z")):
        name = name[:-4]
    return sanitize_filename(name, fallback="").casefold()
