# ZenExport: a clean implementation

## Purpose

Press Save in Fusion and get a numbered copy of the design on your own disk, with the
latest STLs ready for the slicer. Never lose a file, and never need to think about it.

ZenExport is EsKay-Labs' idea and work. This is an experiment to see whether a clean
implementation can do it better, using what the original and its testing taught us. It
stays on its own branch unless it wins.

## What better means

Compared with `main`, using the same designs:

- **Safer:** a crash, a stop or a full disk at any point leaves earlier saves and your own
  files untouched, and no half-finished version. Tested by interrupting it at every step.
- **Simpler to use:** fewer questions, and every setting in one dialog.
- **Simpler inside:** clearly less code for the same features, and fewer files per save.
- **No worse:** the same exported files, save times and Fusion test results.

If it doesn't beat `main` on the first three and match it on the last, we keep `main` and
bring over only the ideas that worked.

## Features

### Saving

- Cmd+S / Ctrl+S makes a local save instead of a Fusion cloud save. Can be turned off.
- **Save** and **Save as new project** buttons in the toolbar.
- **Insert Part** copies local STEP and F3D files into the design as components.
- The first save asks for a folder and a project name. Later saves don't ask.
- Each save gets the next number and an optional description: `v15_wider-base`.
      The description box names the project.
- A never-saved tab takes the project name.
- Saving can be stopped. A stopped save leaves nothing behind.

### Files

- Whole design as F3D and STEP, plus F3D and STEP for each component.
- One STL per visible body, in millimetres. Names start with the component.
- A preview picture.
- A link in the project folder to the newest F3D, and a copy of the newest preview.
- `Models/` holds only the latest STLs. Optionally, each version keeps its own set.
- Your own files in `Models/` are never overwritten or deleted.

### Projects

- A reopened F3D continues its project.
- A missing project folder offers a picker. A moved or renamed project is recognised.
- Existing projects, F3Ds and settings keep working, and numbering carries on.

### Settings, all in one dialog

- Use Cmd+S; ask for a description; open the folder afterwards; show a message
      after a good save (problems always show one); keep STLs per version; STL quality;
      which files to export; debug log.

## Left out

- Moving pre-6.1 folder layouts into the current one. Old files stay where they are and
  numbering still continues after them.
- Importing the old `session_config.json` project list.
- The `full` / `cad` / `backup` profiles, replaced by tick-boxes, and hand-edited settings.
- Shift+Save on Windows. The toolbar button does the same.

The installers, build tools and the original author's other files stay as they are, apart
from the installers' file lists.

## Design

### On disk

```text
ZenTest/
├── CAD/v15_wider-base/     F3D, STEP, Components/, preview.png, save.json
├── Models/                 latest STLs
├── _Info/project.json      the IDs of its designs, and which STLs in Models/ are ours
├── ZenTest_latest.f3d      relative link to the newest F3D, where the disk allows links
└── ZenTest_latest.png      copy of the newest preview
```

- **A save is all or nothing.** Files are exported to a hidden folder, which is renamed to
  `v15_wider-base` at the end. A crash or a stop can't leave half a version.
- **If Fusion can't export one file,** the version is kept and marked incomplete in
  `save.json`, and the message names the file. `Models/` changes only if every STL worked,
  and stays as it was when no body is visible.
- **One record per save, one per project.** They replace the manifest, event log and number
  reservations. Version numbers come from the folder names.
- **The design's ID is in both the design and the folder,** so a moved folder is recognised
  by its ID instead of by comparing old reports.

### Code

| File | Job | Needs Fusion |
| --- | --- | --- |
| `ZenExport.py` | start and stop | yes |
| `zenexport/addin.py` | buttons, Save shortcut, settings, questions | yes |
| `zenexport/exports.py` | read the design and write files with Fusion | yes |
| `zenexport/project.py` | versions, `Models/`, project ID | no |
| `zenexport/settings.py` | settings, known projects, reading the old `config.json` | no |

The existing `config.json` is read once and left alone, so the current version still works
if you go back. It won't know about projects started with the new one.

### Fusion behaviour to respect

- Exporting can trigger another Save, so a second one is ignored until the first ends.
- STL units must be set to millimetres; Fusion otherwise uses the design's units.
- Fusion reports failure for a component sketched on another component's face, although the
  F3D is complete. A complete archive counts as saved.
- Everything runs on Fusion's main thread. Custom events were refused in an earlier test.
- A tab can be renamed only before its first cloud save.

## Checks

- New automated tests, one group per feature above, against a simulated Fusion.
- Copies of real project folders from the current version, to prove they continue.
- The full Fusion test on macOS, with `tools/FusionCheck`. Windows is untested, and the
  README says so.

## Credit and licence

MIT, as now, with the original notice unchanged. The README keeps crediting EsKay-Labs as
the original author and links to their project.
