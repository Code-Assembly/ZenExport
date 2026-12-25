# How to test changes to the code

This guide is for people who change ZenExport's code. For how the code is organised, see the
[design](DESIGN.md#code).

You need Python 3.10 or later. The add-in uses only Python's standard library and Fusion's own
`adsk` library.

## Run the automated tests

Run these commands in the repository folder. On Windows, use `py -3.13` instead of `python3`.

```sh
python3 -m unittest discover -s tests
python3 -m compileall -q ZenExport.py zenexport tools tests
python3 -m pip install ruff==0.14.1
python3 -m ruff check .
python3 tools/build_bundle.py
```

The tests use a simulated Fusion, so they do not need Fusion. GitHub runs the same checks on
Windows with Python 3.10 and 3.13.

## Test in Fusion

The automated tests cannot show how the real Fusion behaves. If you change anything that
touches Fusion, also run **FusionCheck**:

1. In Fusion, open **Utilities → Add-Ins → Scripts and Add-Ins**.
2. Stop **ZenExport** and run it again, so that Fusion loads your change.
3. Add the `tools/FusionCheck` folder and run **FusionCheck**.
4. Read the report in the `ZenExportCheck` folder on your Desktop.

FusionCheck makes its own test designs. One check continues a project from an older version. It
is skipped unless there is a `ZenTest` project on your Desktop.

Check these by hand, because FusionCheck does not cover them:

- Cmd+S or Ctrl+S saves with ZenExport, and does not open Fusion's own save window.
- An STL file has the right size in your slicer.
- **Insert Part** shows a clear message in a Part design.
- Designs with linked parts open correctly from their saved F3D and STEP files.

## Check the Fusion functions we use

This command checks that your Fusion version has every function that ZenExport calls. It does
not run them.

```sh
python3 tools/verify_fusion_api.py "<Fusion folder>/API/Python/packages/adsk"
```

## Use separate settings

Set `ZENEXPORT_DATA_DIR` to a folder to keep test settings apart from your own.

## Rules for this fork

- Do not push, open pull requests, comment or report issues on `EsKay-Labs/ZenExport`. Only take
  updates from it.
- Make each change on its own branch, and open a pull request to `main` in this repository.
- Only the owner merges pull requests. AI agents must show their changes to the owner before they
  commit.
- Do not say that something works in Fusion until someone has tried it there.

## Release a new version

1. Choose the number. Raise the first part if old projects or settings stop working, the second
   for a new feature, and the third for a fix.
2. Change the number in `zenexport/__init__.py`, `pyproject.toml`, `PackageContents.xml` (two
   places), `installer_source.wxs`, `ZenExport.manifest`, `HOW_TO_BUILD_MSI.md` and `README.md`.
3. Add a section at the top of `RELEASE_NOTES.md`.
4. After the merge, tag `main` with the number, such as `v7.0.2`. The README's download link does
   not work until you do.

### Take updates from the original project

```sh
git fetch --no-tags https://github.com/EsKay-Labs/ZenExport.git main
```

Leave out the tags, because both projects may use the same version numbers. Copy each fix by hand
into this version's code. Keep this version's number, and do not bring back files that were
removed.

## Fusion behaviour that is easy to miss

- Inserting a file works from a button, although Autodesk's guide says that it does not.
- The Solid and Assembly tabs have separate Insert groups: `InsertPanel` and
  `InsertAssemblePanel`. More than one group may have the same ID.
- An inserted F3D file keeps the ZenExport marks of its old project, so **Insert Part** removes
  them.

The [design](DESIGN.md#fusion-behaviour-to-respect) lists more.
