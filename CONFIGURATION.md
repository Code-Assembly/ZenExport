# Optional settings, older projects and troubleshooting

You can use ZenExport without editing any settings. Start with the
[installation and first-save guide](README.md).

## Optional settings

The on/off settings are in **ZenExport: Settings**, under **Utilities → Add-Ins**;
changes apply from the next save. The other settings are edited in the file.
Settings are created on first run. Stop ZenExport before editing them, then restart it.

- Windows: `%LOCALAPPDATA%\ZenExport\config.json`
- macOS: `~/Library/Application Support/ZenExport/config.json`

Edit the existing `settings` section and preserve your saved project contexts:

```json
"settings": {
  "intercept_native_save": true,
  "profile": "full",
  "mesh_quality": "high",
  "thumbnail": true,
  "open_folder": true,
  "prompt_revision_name": true,
  "versioned_models": false,
  "debug_log": false
}
```

| Setting | What it controls |
| --- | --- |
| `intercept_native_save` | Route native Save, including CTRL + S on Windows, through ZenExport |
| `profile` | Choose `full`, `cad`, or `backup` |
| `mesh_quality` | Choose `low`, `medium`, or `high` |
| `thumbnail` | Save a viewport preview |
| `open_folder` | Open the project folder after a completed export |
| `prompt_revision_name` | Ask for an optional revision description |
| `versioned_models` | Keep STLs in `Models/<revision>/<component>/`; when off (default), only the latest STLs sit directly in `Models/` |
| `debug_log` | Record informational messages in `zenexport.log`, not only warnings and errors |

Set `intercept_native_save` to `false` to keep Fusion's native/cloud Save and invoke
ZenExport separately through its toolbar command. Set `prompt_revision_name` to
`false` for numbered revisions without the description prompt.

| Profile | Whole-design F3D | Whole-design STEP | Body STLs | Component F3D/STEP |
| --- | --- | --- | --- | --- |
| `full` | Yes | Yes | Yes | Yes |
| `cad` | Yes | Yes | No | No |
| `backup` | Yes | No | No | No |

Fusion reports a failed F3D export for a component sketched on another component's face,
although the file it writes opens and can be edited. ZenExport keeps that file when it is
a complete archive and notes it in the log. The whole-design F3D keeps the link between
the components.

On Windows, holding Shift while invoking native Save chooses a new destination.
The separate **ZenExport: Choose Destination** toolbar command works without that shortcut.
Use it when a copied design should start an independent project instead of inheriting
the original project's context.

## Revision names

Leave the description blank for a numbered revision, or cancel to leave without
creating one. Spaces become hyphens, unsafe filename characters are replaced and
long folder descriptions are shortened; the full description remains in the report.
Existing revisions cannot be renamed through a dedicated command yet. No automatic retention deletes revisions.

With `versioned_models` off:

- When every STL exports, they replace the STLs that the design's earlier saves wrote in `Models`.
- If an STL fails or you stop the save, nothing in `Models` changes. The finished STLs
  are in `_Info/<revision>/STL/`. A failed F3D or STEP file does not hold back the STLs.
- If another program locks an STL in `Models`, that file stays old while the others are
  replaced, and the save is reported as incomplete.
- Your own files and folders stay. If a new STL needs the name of a file you added or
  changed, your file is kept as `<name>__kept.stl`.
- When bodies in different components share a name, each STL starts with its component
  name; bodies of the top-level component start with the project name.
- Two designs saved to one project folder don't remove each other's STLs, but bodies
  with the same name still replace each other. Use a folder per design.

## Older projects

ZenExport can recover older destination bindings and reorganize supported older
layouts into matching CAD, Models and _Info revision folders.

Migration checks for conflicting files, preserves native file contents and keeps
copies of original reports. Interrupted metadata updates can resume from a journal.
Exports without reliable revision information are retained under `_Legacy_unversioned`.
With `versioned_models` off, everything in `Models` stays where it is. With it on, STLs
outside a revision folder move to `Models/_Legacy_unversioned`.
Only empty old folders are removed.

Existing `session_config.json` bindings are imported without changing the original.
Ambiguous matches offer a choice of saved destinations.

## Missing project folders

If the project folder is gone when you save, ZenExport asks what to do. **Cancel** saves
nothing, so you can reconnect a drive and save again. **OK** opens a folder picker:

- Pick the project folder, or the folder that contains it, if it was moved or renamed.
  The project continues there. If the folder contains several copies, pick the one to use.
- Pick any other folder to continue in a new project folder inside it. Numbering follows
  the last successful save, so `v15` comes after `v14`. Earlier revisions are not copied.
- If the folder holds revisions but not this design's last save, ZenExport asks before
  using it. It may belong to another design or be an older copy.

Later saves use the new folder, even if the old one comes back.

## Reports and logs

Each revision's `_Info` folder contains:

- `export_manifest.json`: the export summary and file results.
- `export_events.jsonl`: completed per-file outcomes, useful after interruption.
- `_preview.png`: the optional viewport image.

`_Info` also contains helpers for numbering and migration; keep these with the project.
The rotating application log, `zenexport.log`, lives beside `config.json`.
Configuration writes use atomic replacement; invalid configuration is reported
instead of silently discarding remembered destinations.

A failed or interrupted attempt can leave a partial revision. Retrying uses a new
number. The last-success marker advances only when every required export succeeds;
an optional preview failure is recorded separately. Cancellation takes effect between
export files when Fusion delivers it. Full snapshots consume additional disk space.

Independent concurrent Fusion runtimes should use separate `ZENEXPORT_DATA_DIR` locations.
STL units require Fusion's `STLExportOptions.unitType` API, introduced in May 2025.
ZenExport does not change Autodesk's licensing requirements or limits.

## Installation details

The automatic installer uses `%APPDATA%\Autodesk\FusionAddins\ZenExport` on Windows,
or `~/Library/Application Support/Autodesk/FusionAddins/ZenExport` on macOS.
It reuses one recognized installation in an older `Autodesk Fusion 360/API/AddIns`
or newer `Autodesk Fusion/API/AddIns` location if found. Source folders under `Scripts`
are left alone. It does not close Fusion or save/change open designs.

See [build, install and uninstall details](HOW_TO_BUILD_MSI.md)
for backups, ownership checks, unattended installation and uninstall commands.
