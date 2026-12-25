"""Writes that never leave a half-written or overwritten file."""

import hashlib
import json
import os
from pathlib import Path
import tempfile


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".zenexport-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def json_line(data):
    return json.dumps(data, ensure_ascii=False) + "\n"


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def same_content(first, second):
    return first.is_file() and second.is_file() and digest(first) == digest(second)


def unused_path(path, source):
    """A name for source beside path that never replaces different content."""
    candidate, number = path, 2
    while candidate.exists() and not same_content(candidate, source):
        candidate = path.with_name(f"{path.stem}__{number}{path.suffix}")
        number += 1
    return candidate
