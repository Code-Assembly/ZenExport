# Settings, projects and troubleshooting

You can use ZenExport without changing any settings. Start with the
[installation and first-save guide](README.md).

This version has only been tested on a Mac. Windows details below are untested.

## Settings

Everything is in **ZenExport: Settings**, under **Utilities → Add-Ins**. Changes apply
from the next save.

<img src="docs/images/settings.png" alt="The ZenExport settings dialog" width="800">

The picture shows one setup; the table lists the defaults.

| Setting | On by default | What it does |
| --- | --- | --- |
| Use Fusion's Save shortcut | Yes | Cmd+S / Ctrl+S makes a local save instead of a Fusion cloud save |
| Ask for a description | Yes | Asks what changed and adds it to the version's folder name |
| Open the folder after a save | Yes | Shows the project folder |
| Show a message after a good save | Yes | A save with a problem always shows a message |
| Export STEP | Yes | The whole design as STEP, next to its F3D |
| Export STLs | Yes | One STL for each visible body |
| Export each component | Yes | An F3D and a STEP for each component |
| Save a preview picture | Yes | A picture of the current view |
| Keep STLs of every version | No | Also keeps a set in `CAD/<version>/STL` |
| Record debug log | No | Logs every save, not only problems |
| STL quality | High | Low, medium or high |

## Project folders

```text
MyProject/
├── CAD/v15_wider-base/     F3D, STEP, Components/, preview.png, save.json
├── Models/                 the latest STLs
├── _Info/project.json      the project's designs, and which STLs ZenExport wrote
├── MyProject_latest.f3d    a link to the newest F3D
└── MyProject_latest.png    a copy of the newest preview
```

- A version appears only when it is finished. A stopped save or a crash leaves none
  behind; after a crash, a hidden `.v15-saving` folder is removed a day later.
- If Fusion can't export a file, the version is kept, and the message and `save.json`
  name the file.
- Spaces in a description become hyphens and a long one is shortened in the folder name.
  `save.json` has the full text.
- Fusion reports a failed F3D export for a component sketched on another component's
  face, although the file opens and can be edited. ZenExport keeps it when it is complete.

## The newest F3D and preview

- Each save points `<project>_latest.f3d` at its new F3D. If that F3D fails, the link stays
  on the last good one.
- It keeps working when you move or rename the project folder.
- If you delete the newest version, the link stops working until the next save.
- Opening it opens a copy, like any F3D. Saving makes the next version.
- Windows allows links only with Developer Mode on, and some disks and cloud folders don't
  support them. Saves work without it; the log says why there is no link.
- `<project>_latest.png` is a copy of the newest preview. It stays as it was when a save has
  no preview, for example with **Save a preview picture** off.
- Files or links of your own with these names are left alone.

## The Models folder

- When every STL exports, they replace the ones this design's earlier saves wrote.
  If one fails, or no body is visible, `Models` stays as it was.
- Your own files stay. If a new STL needs the name of a file you added or changed, yours
  is renamed to `<name>__kept.stl`.
- STLs are named `<component>_<body>.stl`, like `Wheel Axle_Body1.stl`. Top-level bodies, and
  bodies named like their component, use only the body's name.
- STLs that ZenExport saved under its earlier names are replaced on the next save.
- Two designs in one project folder don't remove each other's STLs, but bodies with the
  same name still replace each other. Use a folder per design.

## Inserting parts

**ZenExport: Insert Part**, in the **Insert** group on the ribbon, copies STEP (`.step`,
`.stp`) and F3D files from your disk into the open design. You can choose several at once.

- Each file becomes a component at the design's origin, named after the file without its
  version: `Clamp_v04.f3d` and `Clamp_latest.f3d` both become `Clamp`.
- It is a plain copy. Later changes to the file don't change your design.
- The part remembers the path of its file, which others can read if you share the design.
- An F3D keeps its sketches. A STEP file has none.
- The next save treats the part like any other component.
- Fusion refuses parts in a Part design. Use an Assembly or Hybrid design.
- F3Z files can't be inserted.

## Missing project folders

If the project folder is gone when you save, ZenExport asks what to do. **Cancel** saves
nothing, so you can reconnect a drive and save again. **OK** opens a folder picker:

- Pick the project folder, or the folder that contains it, if it was moved or renamed.
  If the folder contains several copies, pick the one to use.
- Pick any other folder to continue in a new project folder inside it. Numbering
  continues, so `v15` comes after `v14`. Earlier versions are not copied.
- If the folder has versions but none known to be of this design, ZenExport asks before
  using it.

## Projects from earlier versions

- Projects, F3Ds and settings from ZenExport 6.0 to 6.2 continue as they are. Their
  `config.json` is read once and left unchanged, so you can go back.
- Going back and forth is safe but untidy: each version treats STLs that the other wrote
  since as yours, and may rename them to `<name>__kept.stl`.
- Folder layouts from before 6.1 are not reorganized. Their files stay where they are,
  and numbering continues after them.
- The old `session_config.json` project list is not read. If ZenExport doesn't know a
  design's project, it asks for a folder.

## Data and log

`zenexport.json` (settings and known projects) and `zenexport.log` are in:

- Windows: `%LOCALAPPDATA%\ZenExport`
- macOS: `~/Library/Application Support/ZenExport`

STL units need Fusion's `STLExportOptions.unitType`, introduced in May 2025.

## Installation details

The automatic installer uses `%APPDATA%\Autodesk\FusionAddins\ZenExport` on Windows,
or `~/Library/Application Support/Autodesk/FusionAddins/ZenExport` on macOS.
It reuses one recognized installation in an older `Autodesk Fusion 360/API/AddIns`
or newer `Autodesk Fusion/API/AddIns` location if found. Source folders under `Scripts`
are left alone. It does not close Fusion or save/change open designs.

See [build, install and uninstall details](HOW_TO_BUILD_MSI.md)
for backups, ownership checks, unattended installation and uninstall commands.
