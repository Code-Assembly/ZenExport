# ZenExport

ZenExport is a free add-in for Autodesk Fusion. Press Save, and it puts a numbered copy of
your design on your own disk, with the STL files ready for your slicer.

**Version 7.0.1 preview · Tested on macOS only · MIT license**

[Download](https://github.com/Code-Assembly/ZenExport/archive/refs/tags/v7.0.1.zip) ·
[Install](#install) · [First save](#make-your-first-save) · [Settings](CONFIGURATION.md) ·
[Release notes](RELEASE_NOTES.md)

> **Before you start:** this is a preview. Try it with a test design first, and keep separate
> backups. Nobody has tried this version in Fusion on Windows or on an Intel Mac.

## Credit and inspiration

ZenExport was created by **EsKay-Labs**, who shared it as a gift to the maker community. The
idea, the name and most of the features are theirs. The installers and part of the build
tools are also their work. Thank you!

- **Original project:** [EsKay-Labs/ZenExport](https://github.com/EsKay-Labs/ZenExport)
- **This project:** a fork by Code-Assembly, based on their version 6.2.0, with new add-in code

### How this version differs

| | Original 6.2.0 | This version |
| --- | --- | --- |
| **STL files** | A new set in `Models` for each version | Only the latest set in `Models`. You can choose to keep every set |
| **STL names** | The body, in a folder for each component | The component and the body, such as `Wheel_Body1.stl` |
| **Interrupted save** | Can leave part of a version, with a report | Leaves no version behind |
| **Settings** | A settings file that you edit | A settings window in Fusion |
| **What to export** | Three profiles: `full`, `cad` and `backup` | A tick-box for each type of file |
| **Local parts** | Not available | **Insert Part** adds STEP and F3D files from your disk |
| **Newest files** | Look in the newest version's folder | A link to the newest design and a copy of its preview |
| **Missing project folder** | Asks you to reconnect the drive or choose another folder | Also finds a project that you moved or renamed, and continues its numbering |
| **Installers** | For Windows and macOS | None. You install it by hand |

The two projects have separate version numbers. The same number does not mean the same version.

## Install

You do not need to install Python. If you already use ZenExport, stop the old copy in Fusion
first. Run only one copy at a time.

1. [Download ZenExport 7.0.1](https://github.com/Code-Assembly/ZenExport/archive/refs/tags/v7.0.1.zip)
   and unzip it.
2. Rename the unzipped folder to **ZenExport**.
3. Move the folder to a place where it can stay, such as your Documents folder. Fusion loads
   the add-in from there.
4. In Fusion, open **Utilities → Add-Ins → Scripts and Add-Ins**.
5. Click **+ / Add** and choose your **ZenExport** folder.
6. Select **ZenExport**, click **Run**, and turn on **Run on Startup**.

If Fusion does not accept the folder, check that `ZenExport.py`, `ZenExport.manifest` and the
`zenexport` folder are directly inside it.

Fusion does not run on Linux, so ZenExport does not either.

## Make your first save

1. Open a test design in Fusion.
2. Press **Cmd+S** on a Mac or **Ctrl+S** on Windows.
3. Choose where to keep the project, and give it a name.

   <img src="docs/images/project-name.png" alt="ZenExport asking for the project name" width="800">

4. Describe what changed, for example "M6 holes". You can leave this empty.

   <img src="docs/images/description.png" alt="ZenExport asking what changed in the design" width="800">

ZenExport remembers the project. The next time you save, it makes the next version. Click
**Cancel** to leave without saving.

> **ZenExport replaces Fusion's own Save.** While it uses the Save shortcut, your design is
> saved to your disk and **not** to Fusion's cloud. To keep Fusion's Save, turn off **Use
> Fusion's Save shortcut** in the settings, and use the **ZenExport Save** button instead.

Fusion may still show "Unsaved: Changes may be lost" after a save. It means that the design is
not in Fusion's cloud. Your files are in the project folder.

## Find your files

```text
MyProject/
├── CAD/
│   └── v05_M6-holes/       one folder for each version: F3D, STEP and preview
├── Models/                 the latest STL files
├── _Info/                  ZenExport's own record of the project
├── MyProject_latest.f3d    opens the newest design
└── MyProject_latest.png    the newest preview picture
```

<img src="docs/images/project-folder.png" alt="A project folder with CAD, Models and _Info opened in Finder" width="800">

- **To continue a design,** open its F3D file and save. ZenExport makes the next version.
- **To print a part,** open its STL file from `Models` in your slicer at 100% scale. The files
  are in millimetres.
- **Your own files in `Models` are safe.** ZenExport replaces only the STL files that it made.

For more about these files, see [project folders](CONFIGURATION.md#project-folders).

## Commands

**ZenExport: Insert Part** is in the **Insert** group of the ribbon. The other commands are
under **Utilities → Add-Ins**.

<img src="docs/images/menu.png" alt="ZenExport commands in Fusion's Add-Ins menu" width="800">

| Command | What it does |
| --- | --- |
| **ZenExport Save** | Saves the next version of the project |
| **ZenExport: Save as New Project** | Starts a separate project in another folder |
| **ZenExport: Insert Part** | [Adds STEP or F3D files](CONFIGURATION.md#insert-parts) from your disk, without uploading them |
| **ZenExport: Settings** | [Changes](CONFIGURATION.md#settings) what is saved, asked and shown |

## Limits

- Fusion can still ask you to save when you close a design.
- Mesh bodies and drawings are not exported as separate files.
- Designs with linked parts or configurations have not been fully tested. Check that you can
  open the saved files before you rely on them.
- An STL file uses its component's own position, not its position in the whole design. Copies of
  the same component share one set of files.

## What has been tested

| Where | Result |
| --- | --- |
| **macOS**, Apple silicon, Fusion 2707.1.38 | 17 of 18 checks passed on 25 December 2026. The last check, for projects from an older version, passed earlier that day |
| **Windows** | Not tested in Fusion |
| **Intel Mac** | Not tested in Fusion |

You can run the same checks on your computer. In **Scripts and Add-Ins**, add the
`tools/FusionCheck` folder and run **FusionCheck**. It saves a report in the `ZenExportCheck`
folder on your Desktop.

## Help and more information

- [Settings, project folders and solving problems](CONFIGURATION.md)
- [Changes in each version](RELEASE_NOTES.md)
- [How the add-in is designed](DESIGN.md)
- [How to test changes to the code](DEVELOPMENT.md)
- [How to build an installer](HOW_TO_BUILD_MSI.md)

Please do not report problems with this version to EsKay-Labs. Its code is different from
theirs.

## License

ZenExport is free and open source under the [MIT license](LICENSE).
