# Fork handoff: state and next steps

This file is for the next person or agent working on the Code-Assembly fork of
ZenExport. Read it before making changes. Last updated 2026-12-14.

## Repositories

| Remote | Repository | Use |
| --- | --- | --- |
| `origin` | `Code-Assembly/ZenExport` | Our fork. All work goes here. |
| `upstream` | `EsKay-Labs/ZenExport` | The original. Read and merge from it only. |

Never push, open PRs, comment or file issues on `EsKay-Labs/ZenExport`.

## Working rules

- **One focused branch and one PR per change**, against `origin/main`. Use
  Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`).
- **Show the diff to the owner and wait for an OK before each commit.**
- **Never merge PRs.** The owner presses the merge button. Never force-push `main`.
- Match the existing style. No unrelated refactors, no new comments that restate
  the code, and no "unable to" or "an error occurred" in messages.
- Never commit with `--no-verify`.
- Checks before every PR, all from the repository root:

  ```bash
  python3 -m unittest discover -s tests
  uvx ruff check .
  ```

- Anything that touches Fusion behaviour also needs a manual check in Fusion.
  List the steps in the PR's test plan, and don't claim they passed until the
  owner says so.
- Push with `gh` credentials if the default helper fails:
  `git -c credential.helper= -c credential.helper='!gh auth git-credential' push`.

## Current state

- `main` is upstream 6.1.2 plus these fork changes:
  - the **ZenExport: Settings** dialog (`SETTING_TOGGLES` in `zenexport/config.py`);
  - `versioned_models` (default off): only the latest STLs, directly in `Models/`;
  - root-component STLs written without a component folder, so there's no `(Unsaved)` folder;
  - hyphens instead of spaces in revision folder names;
  - `debug_log` (default off) for `zenexport.log` beside `config.json`.
- **PR #18, `chore/sync-upstream-6.2.0`:** merges upstream 6.2.0 (installers,
  version 6.2.0, new `CONFIGURATION.md`) and restores the fork's docs on top.
  It waits on the owner's Fusion check and merge.
- **This branch, `chore/fork-handoff`**, is based on PR #18. It adds this file and
  a build check that `ZenExport.manifest`'s version matches `VERSION`. That check
  was in the closed PR #15 and upstream doesn't have it. Merge PR #18 first.

### Version policy

The upstream installer accepts only plain `X.Y.Z` versions and refuses to install
over a newer one. Don't add fork suffixes such as `6.2.0-ca.1`. Keep upstream's
number, and bump only the patch number if the fork ever ships its own build.
When bumping, change all of `zenexport/__init__.py`, `pyproject.toml`,
`PackageContents.xml` (two places), `installer_source.wxs` and `ZenExport.manifest`.

### Syncing upstream again

Use a real merge commit on a `chore/sync-upstream-<version>` branch, as in PR #18:

```bash
git fetch upstream
git checkout -b chore/sync-upstream-X.Y.Z origin/main
git merge --no-ff upstream/main
```

So far only the docs (`README.md`, `CONFIGURATION.md`) have conflicted. Keep
upstream's wording and add the fork's changes back.

## Next steps, in order

Each one is its own branch and PR off `origin/main`, after PR #18 is merged.

### 1. `feat/tab-rename`: give an unsaved tab the project name

When a never-saved design is bound to a project, rename its document so the tab
stops showing "Untitled". The old fork did this in `bind_design` (commit `bc5db3b`):

```python
doc = design.parentDocument
if not doc.isSaved and doc.name != project_name:
    doc.name = project_name
```

Today, binding happens in `bind_context` in `zenexport/model.py`. Fusion allows
renaming only before the first cloud save, so keep the `isSaved` check. A failed
rename should be logged and must not stop the export. Add a test with a fake
document in `tests/`.

### 2. `fix/fork-attributes`: resume designs saved by the old fork

The old fork (before the upstream 6.1.x sync) stored identity in places that the
current code doesn't read:

- **Design attributes:** `design.attributes` group `ZenExport`, keys `root` (the
  project folder) and `name`. The current code reads `design.rootComponent.attributes`
  with keys `ContextId`, `LocalPath` and `ProjectName`.
- **`zenexport.json`** in the project folder: `{"name": ..., "hash": ...}`.

In `resolve_context` (`zenexport/model.py`), after the current attribute checks
and before `find_legacy_context`, read `design.attributes.itemByName("ZenExport", "root")`.
If that folder exists, resume with that root and the `name` attribute (or the name
from `zenexport.json`). Then `bind_context` writes the current attributes, so the
next save uses the new path. Don't import the old `hash` as a success marker.
Without this change, those designs fall back to matching by name in
`session_config.json`, and an unclear match asks the user to choose.

### 3. Small fixes from the code review (optional, one PR each)

- **Message wording:** `zenexport/model.py:70` raises "Unable to bind design attribute …".
  Reword it, for example "Fusion did not save design attribute {key}".
- **Broken legacy file:** `ContextStore.import_legacy` (`zenexport/storage.py`)
  raises on an unreadable or invalid `session_config.json`. Check whether that
  stops start-up in `addin.py`. If it does, log the problem and carry on without
  the legacy contexts.
- **Version folder pattern:** `_VERSION_NAME` in `zenexport/paths.py`
  (`^v(\d+)(?:[ _-].*)?$`) also matches folders the user made by hand, such as
  `v2 old parts`. Such a folder can push up the next revision number. Consider
  limiting the scan to two or more digits, or to folders that have an `_Info` record.
- **Old debug-log preference:** the old fork kept `debug_log` in `session_config.json`.
  It isn't carried over into `config.json` settings. It's low value, so skip it
  unless asked.

### 4. Release notes

When something ships from the fork, add a fork section to `RELEASE_NOTES.md` and
update `PROJECT-PLAN.md`, as upstream does.

## Useful facts

- Revision numbers come from scanning the folders in `reserve_version`
  (`zenexport/paths.py`), not from `config.json`.
- Revision descriptions in folder names are cut to 60 characters. The full text is
  kept in `_Info/<revision>/export_manifest.json` as `revision_name`.
- With `versioned_models` off, `migrate_project_layout` leaves loose STLs in
  `Models/`. With it on, they move to `_Legacy_unversioned`.
- Settings file: `~/Library/Application Support/ZenExport/config.json` (macOS),
  `%LOCALAPPDATA%\ZenExport\config.json` (Windows).
