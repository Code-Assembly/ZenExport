"""Names, folders and settings that every other module shares."""

from . import __version__

VERSION = __version__
COMMAND_ID = "ZenExport_Cmd_v5"  # Preserve existing Fusion command customizations.
COMMAND_NAME = "ZenExport Save"
DESTINATION_COMMAND_ID = "ZenExport_ChooseDestination"
SETTINGS_COMMAND_ID = "ZenExport_Settings"
PANEL_ID = "SolidScriptsAddinsPanel"
SAVE_COMMANDS = frozenset(("PLM360SaveCommand", "FusionSaveCommand", "FileSave", "Save"))
ATTRIBUTE_GROUP = "ZenExport"

CAD_DIRECTORY = "CAD"
MODEL_DIRECTORY = "Models"
INFO_DIRECTORY = "_Info"
OLD_REVISION_DIRECTORY = "Revisions"
MANIFEST_FILENAME = "export_manifest.json"
EVENTS_FILENAME = "export_events.jsonl"
PREVIEW_FILENAME = "_preview.png"

PROFILES = {
    "full": {"step": True, "parts": True},
    "cad": {"step": True, "parts": False},
    "backup": {"step": False, "parts": False},
}
CHOICES = {"profile": tuple(PROFILES), "mesh_quality": ("low", "medium", "high")}
DEFAULT_SETTINGS = {
    "intercept_native_save": True,
    "profile": "full",
    "mesh_quality": "high",
    "thumbnail": True,
    "open_folder": True,
    "prompt_revision_name": True,
    "versioned_models": False,
    "debug_log": False,
}
SETTING_TOGGLES = (
    ("open_folder", "Open folder after save"),
    ("prompt_revision_name", "Notes on save"),
    ("versioned_models", "Keep STLs per revision"),
    ("debug_log", "Record debug log"),
)


def validate_settings(settings):
    if not isinstance(settings, dict):
        raise ValueError("settings must be a JSON object")
    result = dict(DEFAULT_SETTINGS)
    for key in DEFAULT_SETTINGS.keys() & settings.keys():
        value = settings[key]
        if key in CHOICES:
            if value not in CHOICES[key]:
                raise ValueError(f"Invalid {key}: {value!r}")
        elif not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        result[key] = value
    return result
