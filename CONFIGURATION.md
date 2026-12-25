# Settings, project folders and solving problems

You can use ZenExport without changing any settings. If you have not installed it yet, start
with the [README](README.md#install).

Nobody has tried this version in Fusion on Windows, so the Windows details are untested.

- [Settings](#settings)
- [Project folders](#project-folders)
- [Insert parts](#insert-parts)
- [Solve a problem](#solve-a-problem)
- [Projects from earlier versions](#projects-from-earlier-versions)
- [Where ZenExport keeps its settings and log](#settings-file-and-log)

## Settings

In Fusion, open **Utilities → Add-Ins → ZenExport: Settings**. A change applies from your next
save.

<img src="docs/images/settings.png" alt="The ZenExport settings dialog" width="800">

The picture is an example. The table shows the settings you start with.

| Setting | At first | What it does |
| --- | --- | --- |
| Use Fusion's Save shortcut | On | Cmd+S or Ctrl+S saves to your disk instead of Fusion's cloud |
| Ask for a description | On | Asks what changed, and adds it to the version's folder name |
| Open the folder after a save | On | Shows the project folder |
| Show a message after a good save | On | Tells you that the save worked. You always see a message if there was a problem |
| Export STEP | On | Saves the whole design as a STEP file |
| Export STLs | On | Saves an STL file for each visible body |
| Export each component | On | Saves an F3D and a STEP file for each component |
| Save a preview picture | On | Saves a picture of the current view |
| Keep STLs of every version | Off | Also keeps a set of STL files in `CAD/<version>/STL` |
| Record debug log | Off | Records every save in the log, not only problems |
| STL quality | High | Low, medium or high |

## Project folders

```text
MyProject/
├── CAD/v15_wider-base/     F3D, STEP, Components/, preview.png, save.json
├── Models/                 the latest STL files
├── _Info/project.json      ZenExport's record of the project
├── MyProject_latest.f3d    a link to the newest F3D file
└── MyProject_latest.png    a copy of the newest preview
```

### Versions

- Each save makes a new folder in `CAD`. Earlier versions stay as they are.
- A version appears only when it is finished. If you stop a save or Fusion crashes, you get no
  half-finished version.
- In a folder name, spaces become hyphens and a long description is shortened. `save.json` has
  the full description.

### STL files in Models

- A save replaces the STL files that the same design made before. If one STL fails, or no body
  is visible, `Models` does not change.
- Your own files stay. If a new STL needs the name of your file, yours is renamed to
  `<name>__kept.stl`.
- An STL is named after its component and body, such as `Wheel Axle_Body1.stl`. It has only the
  body's name if the body is not in a component, or has the same name as its component.
- Use a separate project folder for each design. If two designs share a folder, STL files with
  the same name replace each other.

### The newest design and preview

- `<project>_latest.f3d` is a link to the newest F3D file. It keeps working when you move or
  rename the project folder.
- If you delete the newest version, the link stops working until your next save.
- `<project>_latest.png` is a copy of the newest preview. A save without a preview does not
  change it.
- If you already have a file with one of these names, ZenExport leaves it alone.
- Some disks and cloud folders do not support links. Windows allows them only when Developer
  Mode is on. Your saves still work without the link.

## Insert parts

**ZenExport: Insert Part** copies STEP (`.step`, `.stp`) and F3D files from your disk into the
open design. Nothing is uploaded to Fusion's cloud.

1. Open a **Hybrid** or **Assembly** design. Fusion does not accept parts in a Part design.
2. In the **Solid** or **Assembly** tab, open the **Insert** group and click **ZenExport:
   Insert Part**.
3. Choose one or more files.

What to expect:

- Each file becomes a component at the design's origin. Its name comes from the file, without
  the version: `Clamp_v04.f3d` becomes `Clamp`.
- The part is a copy. If the file changes later, your design does not.
- An F3D file keeps its sketches. A STEP file has none.
- You cannot insert F3Z files.

> **Privacy:** the part records where its file was on your disk. People can read this if you
> share the design with them.

## Solve a problem

### The project folder is missing

ZenExport tells you when it cannot find the folder.

- **If the folder is on a drive that is not connected,** click **Cancel**. Nothing is saved.
  Connect the drive and save again.
- **If you moved or renamed the folder,** click **OK** and choose it. You can also choose the
  folder that contains it.
- **If the folder is gone,** click **OK** and choose another place. ZenExport makes a new project
  folder there and continues the numbering. It does not copy earlier versions.

### A file is missing from a version

If Fusion cannot export a file, ZenExport keeps the rest of the version. The message and
`save.json` name the missing file. Save again to retry.

### The log says that Fusion reported a file as failed

Fusion can report a failure for a component that is sketched on another component's face, even
though the file is complete. ZenExport checks the file and keeps it. You do not need to do
anything.

### There is no link to the newest design

The log gives the reason. Your disk may not support links, or Developer Mode may be off on
Windows.

### An STL file opens at the wrong size

Import it as millimetres, at 100% scale. ZenExport versions before 6.1.2 could save STL files in
other units. To correct an old file, save its design again.

## Projects from earlier versions

- **From 6.0 to 6.2:** your projects, F3D files and settings continue as they are. ZenExport
  reads the old `config.json` once and does not change it, so you can go back.
- **From before 6.1:** old files stay where they are, and the numbering continues after them.
- **If ZenExport does not know a design's project,** it asks you for the folder.

If you switch between old and new versions, each one treats the other's STL files as yours. It
may rename them to `<name>__kept.stl`.

## Settings file and log

`zenexport.json` holds your settings and the list of projects. `zenexport.log` is the log. Both
are in:

- **macOS:** `~/Library/Application Support/ZenExport`
- **Windows:** `%LOCALAPPDATA%\ZenExport`

The log can contain folder and design names. Remove private details before you share it.

ZenExport needs a Fusion version from May 2025 or later.
