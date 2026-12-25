"""Per-user state: settings and the project folder of each design."""

import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys

from .config import validate_settings
from .files import atomic_json


def runtime_directory():
    override = os.environ.get("ZENEXPORT_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "ZenExport"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/ZenExport"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "ZenExport"


def create_logger(directory, debug=False):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ZenExport")
    logger.setLevel(logging.INFO if debug else logging.WARNING)
    logger.propagate = False
    close_logger(logger)
    # delay: with debug off, the file only appears once a warning or error is logged.
    handler = RotatingFileHandler(directory / "zenexport.log", maxBytes=2_000_000,
                                  backupCount=3, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def close_logger(logger):
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def path_key(path):
    return os.path.normcase(str(Path(path).resolve()))


class Store:
    """config.json. Each project is kept under its context ID and, once it has one, its cloud file ID."""

    def __init__(self, directory):
        self.path = Path(directory) / "config.json"
        if self.path.exists():
            with self.path.open(encoding="utf-8") as stream:
                self.data = json.load(stream)
            if not isinstance(self.data, dict) or self.data.get("schema_version") != 1:
                raise ValueError(f"Unsupported config schema: {self.path}")
            if not isinstance(self.data.get("contexts"), dict):
                raise ValueError(f"Invalid contexts in {self.path}")
            self.settings = validate_settings(self.data.get("settings", {}))
            self.data["settings"] = self.settings
        else:
            self.settings = validate_settings({})
            self.data = {"schema_version": 1, "settings": self.settings, "contexts": {}}
            self.save()

    def save(self):
        atomic_json(self.path, self.data)

    def update_settings(self, changes):
        settings = validate_settings(dict(self.settings, **changes))
        # Write first: a failed save must leave the running settings unchanged.
        atomic_json(self.path, dict(self.data, settings=settings))
        self.settings = self.data["settings"] = settings

    def get(self, context_id, file_id=None):
        contexts = self.data["contexts"]
        context = contexts.get("context:" + context_id) if context_id else None
        if context is None and file_id:
            context = contexts.get("file:" + file_id)
        if context is None:
            return None
        if not isinstance(context, dict) or not isinstance(context.get("root"), str):
            raise ValueError("Invalid saved project context")
        return dict(context)

    def _put(self, context, file_id):
        self.data["contexts"]["context:" + context["context_id"]] = context
        if file_id:
            self.data["contexts"]["file:" + file_id] = context

    def bind(self, context_id, root, name, file_id=None):
        context = dict(self.get(context_id, file_id) or {}, root=str(root), name=name, context_id=context_id)
        self._put(context, file_id)
        self.data["last_save_directory"] = str(Path(root).parent)
        self.save()

    def record_success(self, context_id, manifest_path, fingerprint, file_id=None):
        context = self.get(context_id, file_id)
        if context is None:
            raise ValueError("Cannot record success without a bound context")
        context.update(context_id=context_id, last_success_manifest=str(manifest_path), fingerprint=fingerprint)
        self._put(context, file_id)
        self.save()

    def relocate_manifests(self, moves):
        moves = {path_key(old): new for old, new in moves.items()}
        changed = False
        for context in self.data["contexts"].values():
            old = context.get("last_success_manifest")
            new = moves.get(path_key(old)) if old else None
            if new and new != old and Path(new).is_file():
                context["last_success_manifest"] = new
                changed = True
        if changed:
            self.save()
