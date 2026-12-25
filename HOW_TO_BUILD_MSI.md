# How to build an installer

This guide is for people who want to package ZenExport for others. To use ZenExport yourself,
follow the [README](README.md#install) instead.

There are three kinds of package:

| Package | For | Status |
| --- | --- | --- |
| [Installer](#build-the-installer) | Windows and macOS | Built and tested by GitHub, but not tried with Fusion |
| [ZIP file](#build-the-zip-file) | Installing by hand | Contents tested, but not tried with Fusion |
| [MSI file](#build-the-msi-file) | Windows, for all users | Never built or tested |

EsKay-Labs created the installer and its tests.

## Build the installer

Build on the system that the installer is for. A Mac with Apple silicon and an Intel Mac each
need their own build. You need Python 3.13.

```sh
python -m pip install -r requirements-build.txt
python tools/build_installer.py
```

The result is in the `dist` folder:

- **Windows:** `ZenExport-7.0.1-Windows-Setup.exe`
- **macOS:** `ZenExport-Setup.app`, and a ZIP file for `arm64` or `x86_64`

Each file to share has a `.sha256` file, so that people can check their download.

### Test the installer

The test uses a temporary user folder. It does not start Fusion or change your own files.

Windows:

```powershell
python tools/test_installer_headless.py dist/ZenExport-7.0.1-Windows-Setup.exe
```

macOS:

```sh
python tools/test_installer_headless.py dist/ZenExport-Setup.app/Contents/MacOS/ZenExport-Setup
```

### What the installer does

It works offline, includes Python, and does not need administrator rights.

- **Where it installs:** in the user's `Autodesk/FusionAddins/ZenExport` folder. On Windows this
  is under `%APPDATA%`, and on macOS under `~/Library/Application Support`. Fusion looks for
  add-ins there. If it finds one older copy in Fusion's `API/AddIns` folder, it updates that copy
  instead.
- **When it stops:** if it finds several old copies, a folder with other files, a linked folder,
  a copy of the source code, or a newer version.
- **When it updates:** it first saves the old copy in `.zenexport-install-backups`, next to the
  installation. If the update fails, it puts the old copy back.
- **When it uninstalls:** it deletes only the files that it installed and that nobody changed.
  Settings, logs and projects stay.

### Run it without windows

| Option | What it does |
| --- | --- |
| `--silent` | Shows no windows |
| `--target PATH` | Installs in another folder |
| `--report result.json` | Saves the result in a file |
| `--uninstall` | Removes ZenExport |

To uninstall, run the same installer with `--silent --uninstall`. If you installed with
`--target`, add the same `--target` again.

### Security warnings

The installers are not signed with a trusted certificate, and Apple has not checked them.
Windows and macOS may therefore warn people or block the installer. Do not tell people to turn
off their security settings. They can install by hand instead.

`INSTALLER_NOTICES.txt` in the installer has the licences of Python and PyInstaller. Keep it
there.

## Build the ZIP file

You need Python 3.10 or later.

```sh
python tools/build_bundle.py
```

This makes `dist/ZenExport-7.0.1.zip` and its `.sha256` file. The ZIP file contains
`ZenExport.bundle`, with the add-in, the README and the license. It does not contain settings,
logs, tests or tools.

## Build the MSI file

Nobody has built or tested the MSI file. Use the installer unless you need an MSI.

It installs for all users, in `C:\ProgramData\Autodesk\ApplicationPlugins\ZenExport.bundle`. You
need WiX version 3.

```powershell
New-Item -ItemType Directory -Path dist -Force
candle.exe -arch x64 installer_source.wxs -out dist/installer_source.wixobj
light.exe dist/installer_source.wixobj -out dist/ZenExport-7.0.1.msi
```

## Before you share a package

1. Run the [automated tests](DEVELOPMENT.md#run-the-automated-tests).
2. Install the package on a clean computer that has Fusion.
3. Check that Fusion lists ZenExport once, and shows the right version.
4. Save a design, then open the saved F3D file.
5. Install the new version over an older one, then uninstall it. Check that your projects and
   settings are still there.
