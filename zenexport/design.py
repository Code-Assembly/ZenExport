"""Read a Fusion design through duck-typed objects; no adsk import required."""

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import time
import uuid

from . import legacy
from .config import ATTRIBUTE_GROUP
from .names import NameAllocator


def attribute(owner, name):
    value = owner.attributes.itemByName(ATTRIBUTE_GROUP, name)
    return value.value if value else None


def file_identity(document):
    data_file = document.dataFile
    return data_file.id if data_file else None


def resolve_context(design, store):
    """The project this design was last saved to, or None for a design that is new to ZenExport."""
    root = design.rootComponent
    context_id = attribute(root, "ContextId")
    # The local store wins over older paths embedded in earlier archive versions.
    context = store.get(context_id, file_identity(design.parentDocument))
    if context:
        return context
    embedded = attribute(root, "LocalPath")
    if embedded:
        context = {"root": embedded, "name": attribute(root, "ProjectName") or root.name, "context_id": context_id}
    else:
        # Fork versions before 6.1 stored the project on the design, not on its root component.
        context = legacy.project_context(store, {"root": attribute(design, "root"),
                                                 "name": attribute(design, "name")})
    if context and Path(context["root"]).is_dir():
        return context
    return legacy.find_project(store, design.parentDocument.name, root.revisionId) or context


def bind_context(design, store, folder, name, context_id=None):
    root = design.rootComponent
    folder = str(Path(folder).resolve())
    context_id = context_id or attribute(root, "ContextId") or str(uuid.uuid4())
    # Bind before the first archive so a reopened v01 already carries its identity.
    for key, value in (("ContextId", context_id), ("LocalPath", folder), ("ProjectName", name)):
        if attribute(root, key) != value and not root.attributes.add(ATTRIBUTE_GROUP, key, value):
            raise RuntimeError(f"Fusion did not save design attribute {key}")
    store.bind(context_id, folder, name, file_identity(design.parentDocument))
    return context_id


@dataclass
class Part:
    folder: str
    component: object
    bodies: list = field(default_factory=list)
    names: NameAllocator = field(default_factory=NameAllocator)
    seen: dict = field(default_factory=dict)

    def add(self, body):
        # Names and revisions narrow the search; API entity equality decides identity.
        # Autodesk explicitly forbids using token string equality as entity identity.
        bucket = self.seen.setdefault((body.name, body.revisionId), [])
        if not any(body == previous for previous in bucket):
            bucket.append(body)
            self.bodies.append((self.names.allocate(body.name), body))


@dataclass
class Snapshot:
    """components starts with the root. Each native body appears once, whatever its number of instances."""
    components: list
    fingerprint: str
    occurrences_visited: int
    capture_seconds: float
    parts_collected: bool


def capture_snapshot(design, include_parts=True):
    """Collect every body that is visible in at least one instance.

    STL files use native component coordinates. Assembly placement lives in the
    full-design STEP/F3D. Occurrence proxies are used to test effective visibility.
    The fingerprint is diagnostic; it never authorizes skipping a backup.
    """
    started = time.perf_counter()
    folders = NameAllocator()
    parts = []
    parts_by_id = {}
    state = []
    visited = 0

    def part_for(component):
        # External revisions/copies can share an ID: compare actual API entities.
        bucket = parts_by_id.setdefault(component.id, [])
        for part in bucket:
            if part.component == component:
                return part
        part = Part(folders.allocate(component.name), component)
        bucket.append(part)
        parts.append(part)
        state.append(["component", component.id, component.name, component.revisionId])
        return part

    def add_bodies(part, bodies):
        for body in bodies:
            native = body.nativeObject or body
            visible = body.isVisible
            state.append(["body", part.folder, native.name, native.revisionId, visible])
            if visible:
                part.add(native)

    root = design.rootComponent
    root_part = part_for(root)
    pending = []
    if include_parts:
        add_bodies(root_part, root.bRepBodies)
        pending = list(root.occurrences)[::-1]
    while pending:
        occurrence = pending.pop()
        visited += 1
        visible = occurrence.isVisible
        state.append(["occurrence", occurrence.fullPathName, visible, occurrence.transform2.asArray()])
        if visible:
            add_bodies(part_for(occurrence.component), occurrence.bRepBodies)
            pending.extend(list(occurrence.childOccurrences)[::-1])
    state.extend(["parameter", p.name, p.expression, p.value] for p in (design.userParameters or ()))
    fingerprint = hashlib.sha256(json.dumps(state, ensure_ascii=False, sort_keys=True,
                                            allow_nan=False).encode("utf-8")).hexdigest()
    return Snapshot(parts, fingerprint, visited, time.perf_counter() - started, include_parts)
