"""What ZenExport remembers between sessions: settings, and the folder of each project."""

import os
from pathlib import Path
import sys

from .project import read_json, version_number, write_json

QUALITIES = ("low", "medium", "high")
DEFAULTS = {
    "save_shortcut": True,
    "ask_description": True,
    "open_folder": True,
    "show_result": True,
    "export_step": True,
    "export_stls": True,
    "export_components": True,
    "preview": True,
    "keep_stls": False,
    "stl_quality": "high",
    "debug_log": False,
}


def data_folder():
    if "ZENEXPORT_DATA_DIR" in os.environ:
        return Path(os.environ["ZENEXPORT_DATA_DIR"])
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"], "ZenExport")
    return Path.home() / "Library/Application Support/ZenExport"


class Memory:
    def __init__(self, folder):
        self.path = folder / "zenexport.json"
        folder.mkdir(parents=True, exist_ok=True)
        old = folder / "config.json"
        if self.path.exists():
            data = read_json(self.path)
        else:
            data = _from_6_2(read_json(old)) if old.exists() else {}
        self.settings = {key: _valid(key, data.get("settings", {}).get(key)) for key in DEFAULTS}
        self.projects = data.get("projects", {})
        self.cloud_files = data.get("cloud_files", {})

    def save(self):
        write_json(self.path, {"settings": self.settings, "projects": self.projects,
                               "cloud_files": self.cloud_files})

    def change(self, settings):
        previous, self.settings = self.settings, {**self.settings, **settings}
        try:
            self.save()
        except OSError:
            self.settings = previous
            raise

    def find(self, project_id, cloud_file):
        """The ID and record of a known project."""
        for key in (project_id, self.cloud_files.get(cloud_file)):
            if key in self.projects:
                return key, self.projects[key]
        return project_id, None

    def remember(self, project_id, cloud_file, folder, name, version=0):
        self.projects[project_id] = {"folder": str(folder), "name": name, "version": version}
        if cloud_file:
            self.cloud_files[cloud_file] = project_id
        self.save()


def _valid(key, value):
    if key == "stl_quality":
        return value if value in QUALITIES else DEFAULTS[key]
    return value if isinstance(value, bool) else DEFAULTS[key]


def _from_6_2(config):
    """Settings and projects of ZenExport 6.0 to 6.2. Their config.json is only read."""
    old = config.get("settings", {})
    profile = old.get("profile", "full")
    settings = {"save_shortcut": old.get("intercept_native_save"), "ask_description": old.get("prompt_revision_name"),
                "open_folder": old.get("open_folder"), "keep_stls": old.get("versioned_models"),
                "preview": old.get("thumbnail"), "stl_quality": old.get("mesh_quality"),
                "debug_log": old.get("debug_log"), "export_step": profile != "backup",
                "export_stls": profile == "full", "export_components": profile == "full"}
    projects, cloud_files = {}, {}
    for key, context in config.get("contexts", {}).items():
        kind, _, value = key.partition(":")
        if kind == "file":
            cloud_files[value] = context["context_id"]
        else:
            last = Path(context.get("last_success_manifest") or "").parent.name
            projects[value] = {"folder": context["root"], "name": context["name"], "version": version_number(last) or 0}
    return {"settings": settings, "projects": projects, "cloud_files": cloud_files}
