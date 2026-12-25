# 🛠️ ZenExport

### ⌨️ CTRL + S → your CAD files and printable parts, together.

ZenExport is a free Autodesk Fusion add-in that saves local **F3D, STEP and STL**
files into matching, named revision folders. Choose a project folder once, then
keep working and saving. A small gift from **EsKay-Labs** to fellow makers. 🎁

**6.2.0 Preview · Tested on macOS only · MIT license**

> **This is the Code-Assembly fork.** ZenExport is EsKay-Labs' idea and work. This
> branch is an experiment with a new implementation of it, described in
> [DESIGN.md](DESIGN.md). **It has only been tested on a Mac.** It is written to work on
> Windows too, but nobody has tried it there.
> The downloads below are the original EsKay-Labs builds; to use this version, install
> it manually from this repository's source.

[📦 Downloads](https://github.com/EsKay-Labs/ZenExport/releases/tag/v6.2.0) ·
[🐛 Report a problem](https://github.com/EsKay-Labs/ZenExport/issues) ·
[📜 License](LICENSE)

## 🚀 1. Choose how to install

Both options install the same add-in. You do **not** need to install Python.
If you already use ZenExport, stop the old copy before switching to the new one.
Run only one copy at a time.

### Option 1: automatic installer

**🪟 Windows**

1. Download [ZenExport-6.2.0-Windows-Setup.exe](https://github.com/EsKay-Labs/ZenExport/releases/download/v6.2.0/ZenExport-6.2.0-Windows-Setup.exe).
2. Open it. The installer selects the folder and copies the files for your user.
3. Restart Fusion.

> **⚠️ Windows warning — please read before downloading**
>
> Windows SmartScreen may show **“Windows protected your PC”** and
> **“Publisher: Unknown publisher.”** This has been observed with this release:
> the installer is **not digitally signed** and has no established publisher reputation.
>
> Automated installation tests do not remove this warning or establish Windows trust.
> **If you prefer not to run the unsigned EXE, use Option 2 below to install manually.**

**🍎 macOS**

1. Download the ZIP for your Mac: [Apple silicon — M1/M2/M3 and later](https://github.com/EsKay-Labs/ZenExport/releases/download/v6.2.0/ZenExport-6.2.0-macOS-arm64.zip)
   or [Intel](https://github.com/EsKay-Labs/ZenExport/releases/download/v6.2.0/ZenExport-6.2.0-macOS-x86_64.zip).
2. Unzip it and open **ZenExport-Setup.app**.
3. Restart Fusion.

The Mac installer is not notarized, so macOS may also warn or block it.
You can use the manual option below instead.

The installers work offline and do not require administrator access. Reopening one
updates or repairs its installation while retaining settings and exported projects.

### Option 2: manual installation — Windows or macOS

Use this option if you prefer to install the files yourself instead of running an installer.

1. Download the [portable ZenExport-6.2.0.zip](https://github.com/EsKay-Labs/ZenExport/releases/download/v6.2.0/ZenExport-6.2.0.zip)
   and extract it.
2. Open **ZenExport.bundle**. Copy its **Contents** folder to a permanent location,
   such as your Documents folder, and rename that copied folder **ZenExport**.
3. In Fusion, open **Utilities → Add-Ins → Scripts and Add-Ins**.
4. Click **+ / Add**, then choose your **ZenExport** folder.
5. Select **ZenExport**, click **Run**, and enable **Run on Startup**.

The folder you select must contain these items together:

```text
ZenExport/
├── ZenExport.py
├── ZenExport.manifest
└── zenexport/
    └── all included Python modules
```

Keep that folder in place after installation. Fusion loads the add-in from it.
Manual installation uses the same code and preview release; it does not run the Setup EXE.

**Linux:** no native package is supplied because
[Autodesk Fusion supports Windows and macOS](https://www.autodesk.com/support/technical/article/caas/sfdcarticles/sfdcarticles/Is-there-any-way-to-install-Fusion-360-in-Linux.html).

## ⌨️ 2. Make your first save

On macOS, use **⌘ Cmd + S** for the native Save shortcut.

1. Open a disposable test design in Fusion and press **CTRL + S**.
2. Choose where to keep your project and give its folder a name.

   <img src="docs/images/project-name.png" alt="ZenExport asking for the project name" width="800">

3. Optionally describe what changed, for example **M6 holes**. This becomes part of the
   version's folder name.

   <img src="docs/images/description.png" alt="ZenExport asking what changed in the design" width="800">

On later saves, ZenExport remembers the destination and creates a new revision.
Leave the description blank for a number only, or cancel to leave without creating it.

> **How CTRL + S works:** Save interception is enabled by default. ZenExport creates
> local exports **instead of Fusion's native/cloud save**; it does not do both.
> To keep native Save, turn off **Use Fusion's Save shortcut** in the settings and use the **ZenExport Save** toolbar
> command separately. See [optional settings](CONFIGURATION.md).
>
> Fusion may still show **Unsaved: Changes may be lost** after a ZenExport save. It means
> the design isn't in Fusion's cloud; your files are in the project folder.

## 📁 3. Find your files

```text
          ⌨️ CTRL + S
                │
       🏷️ Optional revision note
                │
        📁 MyProjectFolder/
                │
                ├── CAD/
                │   └── v05_M6-holes/
                │       └── F3D + STEP + preview
                │
                ├── Models/
                │   └── Latest STL files
                │
                ├── _Info/
                │   └── Project record
                │
                ├── MyProject_latest.f3d
                │   └── Link to the newest F3D
                │
                └── MyProject_latest.png
                    └── Copy of the newest preview
```

A project with three saved versions:

<img src="docs/images/project-folder.png" alt="A project folder with CAD, Models and _Info opened in Finder" width="800">

- 💾 **CAD:** your Fusion archive and STEP files, including component CAD exports.
- 🖨️ **Models:** individual STL files for visible solid bodies, ready for your slicer. Parts
  inside a component are named `<component>_<body>.stl`.
- 📸 **_Info:** the project's ID and which STLs in `Models` ZenExport wrote.
- 🔗 **`<project>_latest.f3d`:** a link that opens the newest Fusion file.
- 🖼️ **`<project>_latest.png`:** a copy of the newest preview picture.

**Matching revision names help you keep the CAD and printable parts together.** 🧩
Greek descriptions work too. Spaces in a description become hyphens in the folder name.
Earlier CAD revisions are retained. Each full set of STLs replaces the last one in `Models` and
leaves your own files there. Turn on **Keep STLs of every version** to also keep a set
in each revision's folder.
Descriptions name new revisions; renaming an existing revision is not implemented yet.

STLs are exported in **millimeters**. Import newly exported files in Bambu Studio
at **100% scale**. If you have tiny STLs from before the 6.1.2 fix, export them again
from the source design; updating ZenExport does not rewrite old files.

## 🧰 Everyday controls

**ZenExport: Insert Part** is in the **Insert** group of the **Solid** tab, or of the
**Assembly** tab in an Assembly design. The other commands are under **Utilities → Add-Ins**:

<img src="docs/images/menu.png" alt="ZenExport commands in Fusion's Add-Ins menu" width="800">

- **CTRL + S / ZenExport Save:** export to the remembered project. If its folder is
  missing, you can pick where it moved to or a new place.
- **ZenExport: Save as New Project:** start an independent project in another folder.
- **ZenExport: Insert Part:** add STEP or F3D files from your disk to the open design,
  without uploading them. See [inserting parts](CONFIGURATION.md#inserting-parts).
- **ZenExport: Settings:** choose what is saved, asked and shown. See
  [settings](CONFIGURATION.md).

## 🧪 What has been checked?

| | This version |
| --- | --- |
| **macOS** (Apple silicon, Fusion 2707.1.38) | All 16 checks pass in Fusion, 25 December 2026 |
| **Windows** | Not tested in Fusion |
| **Intel Mac** | Not tested in Fusion |
| **Installers** | Not tested with this version |

The checks save test designs with Fusion's own exporter. They cover the exported files,
STL sizes, version numbers, your own files in `Models`, stopping a save, reopening an F3D,
moved projects and projects from the previous version. To run them on your computer, add
the `tools/FusionCheck` folder under **Scripts and Add-Ins** and run **FusionCheck**. It
writes a report to `ZenExportCheck` on your Desktop.

**This is still a preview.** Start with a test design and keep separate backups.

A few useful limits:

- Fusion can still ask for a native save when closing a modified or Untitled design.
- STLs use native component coordinates; repeated instances share part exports.
- Mesh bodies and drawings are outside the per-part export workflow. Linked assemblies,
  external references and configurations need further recovery validation.
- A stopped or crashed save leaves no revision behind. If Fusion can't export one file,
  the revision is kept and the message names that file.

## 🤝 Need a hand?

[Report a problem](https://github.com/EsKay-Labs/ZenExport/issues) with your Fusion
version, what you tried and the error message. Remove personal paths/project details
before sharing logs.

- [Settings, older projects and troubleshooting](CONFIGURATION.md)
- [Build, install and uninstall details](HOW_TO_BUILD_MSI.md)
- [Development checks and live acceptance](DEVELOPMENT.md)
- [Release notes](RELEASE_NOTES.md)

**Free. Open source. Happy making! 🛠️🖨️**
