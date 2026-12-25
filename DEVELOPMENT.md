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
