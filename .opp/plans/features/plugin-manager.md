# Plugin Manager for installing and removing plugins in one go

**Goal:** In the new GUI, Plugin → Plugin Manager opens a modern Plugin Manager that installs one or many plugins at once from files, folders, ZIPs, URLs, GitHub and a curated catalog, with their Python dependencies, and uninstalls one or many without a restart.

**Architecture:** A new package `pymol3._plugins` holds a dialog-free install and uninstall service on top of `pymol.plugins` (its `PluginInfo`, startup path and preferences), a tracker that records what each plugin adds while it loads, the catalog client and the dependency installer. The Qt dialog `pymol3._plugins.manager` registers as a PyMOL+ GUI feature through `pymol3.app` and, in its `ready` phase, takes over the Plugin → Plugin Manager entry; the classic GUI keeps PyMOL's Plugin Manager. The catalog is a JSON file in this repository, reviewed by pull request; dependencies go into a per-user folder with the app's bundled pip.

**Tech Stack:** Python 3.13, PySide6 6.9 through `pymol.Qt`, `pymol.plugins`, pip (bundled in the app), `urllib` with the app's certificates, stdlib JSON Schema check in a test, plain `pytest` with a `QApplication` fixture under Bazel (no new test dependencies).

**Spec:** The design agreed in the session of 2026-12-04, recorded in `## Design` below. Project entry: "Plugin Manager for installing and removing plugins in one go" on the PyMOL+ project.

## Design

**Why.** Scientists use PyMOL plugins all the time, and two situations matter equally: setting up PyMOL+ on a new machine (or for a lab or a course) with the usual set of plugins in one go, and trying plugins from the web, keeping the useful ones and dropping the rest. PyMOL's Plugin Manager makes both slow: it installs one file at a time with several question boxes per plugin, knows nothing about the Python packages a plugin needs, and after an uninstall says "Please restart PyMOL" while the plugin's menu entries and commands stay until then.

**What the user sees.**

- **Plugin → Plugin Manager** opens the new Plugin Manager in the new GUI (Display → New GUI, #26), in the place of PyMOL's. It has three tabs: **Installed**, **Catalog** and **Settings**, in light and dark following the system, with the PyMOL+ theme tokens (`pymol3._theme`).
- **Installed:** one row per plugin with a checkbox, name, version, source (catalog, file, URL), status (loaded, off at start, failed, removed with a restart pending) and a **Load at start** switch, plus a filter field. With several rows ticked: **Uninstall**, **Update** (when the catalog has a newer version) and **Load at start on/off** act on all of them at once. **Info** shows the plugin's metadata and citation, as today.
- **Install from anywhere, many at once:** drop `.py` files, `.zip` files and plugin folders onto the Plugin Manager, use **Install from files…** (multi-select), or paste one or more URLs (PyMOLWiki page, raw file, ZIP, GitHub repository or release) and press **Install**.
- **One confirmation per batch, not per plugin:** a single sheet lists every plugin with its source, version, the Python packages it needs and warnings (already installed, older than installed, from an unknown URL). After **Install**, a progress list fills in, and one result summary names what was installed, what failed and why. One failing plugin never stops the others. Installed plugins load at once, as today.
- **Uninstall without a restart:** the plugin's menu entries, the commands it added (`cmd.extend`), its open windows and docks and its modules go at once. Only if a plugin left something PyMOL+ cannot take back is the row marked "Removed, restart to finish" and the summary says so.
- **Catalog:** a searchable list of plugins tested with PyMOL+, with description, version, licence, homepage and an Installed or Update available badge. Tick several and press **Install**, or **Update all**. The list is fetched from this repository; without a network the copy shipped with the app is shown, marked as possibly out of date.
- **Dependencies:** when a plugin needs Python packages (from its catalog entry, or a `requirements.txt` in its folder or ZIP), the confirmation sheet names them, and PyMOL+ installs them with its bundled pip into a per-user folder. Uninstalling a plugin removes the packages no other installed plugin needs.
- **Set up a new machine fast:** **Export plugin list…** writes the installed plugins and where each came from to a `.json` file; **Install from list…** installs all of them on another machine in one batch.
- **Install location, shown and changeable:** the Plugin Manager shows where new plugins go, in the confirmation sheet and in Settings, as a read-only path field followed by a folder icon button (the folder icon of the PyMOL+ icon set, `pymol3._icons`) with the tooltip **Change location**, which opens the system's folder picker to choose another folder (for example PyMOL's shared `~/.pymol/startup`, so other PyMOLs on the machine see the plugins too).
- **Settings:** the install location (path field and folder icon button), the plugin folders PyMOL searches (the startup path, as today), the catalog address, and **Load new plugins at start**.

**Approaches considered.**

- **A. A new Plugin Manager in `pymol3` (chosen).** A new Qt dialog that reuses `pymol.plugins` for finding, loading and the startup path, and does installing and removing itself, without `installPluginFromFile`'s message boxes. The freest to make modern and fast; `modules/pymol/` stays untouched (ADR 0001). More new code.
- B. Edited copies of `managergui_qt.py` and its form under `distribution/edited/`. Closest to today's look, but every upstream change to those files must be ported, and the old layout and `installPluginFromFile`'s per-plugin message boxes stay in the way of batch work. Rejected by the developer.

**Decisions made with the developer.**

- Both situations, setting up a new install and trying plugins out, matter equally.
- Sources: local files and folders with drag and drop, URLs and GitHub, a curated catalog, and the plugins' pip dependencies.
- Approach A: a new dialog in `pymol3` that modernizes and extends PyMOL's Plugin Manager.
- The catalog is this repository's own list, maintained by pull request and seeded with plugins tested in PyMOL+.
- New GUI only, like the other PyMOL+ GUI features, and in the place of the current Plugin Manager: the Plugin → Plugin Manager entry opens the new one; the classic GUI keeps PyMOL's.
- Uninstalling takes effect without a restart.
- The install location is shown and can be changed with a folder icon button, tooltip **Change location**, as professional apps do (a path field with a folder button), instead of a text button.
- No design board: the dialog follows the language of the GUI vision board and the PyMOL+ theme tokens, and is reviewed in its pull request.
- The first catalog: Claude proposes 5–10 plugins at the start of step 3 and the developer approves the list.

**Calls made in the design (Claude's, open to correction).**

- **Taking over the menu entry.** The feature's `ready` replaces the action of Plugin → Plugin Manager (added by `pymol.plugins.legacysupport.addPluginManagerMenuItem` in `initializePlugins`) with one that opens the new dialog; the entry keeps its name and place.
- **Tracking what a plugin adds.** In its `start` phase, before PyMOL loads the plugins, the feature wraps `pymol.plugins.PluginInfo.load` at run time (no file under `modules/pymol/` changes) so that each load records: the menu actions added under both `menudict["PluginQt"]` and `menudict["Plugin"]` (Legacy Plugins) plus any added `menudict` cascade keys, `pymol3.ui` dock panels, the commands added to `cmd.keyword`, `cmd.auto_arg`, `cmd.kwhash`, and `cmd.help_sc` (rebuilt via `rebuild(remaining)` to avoid the upstream `Shortcut.__delitem__` bug), and the plugin's module names. Windows and docks are found at uninstall time as top-level widgets and dock widgets whose class (or inner widget class) comes from the plugin's modules. Uninstall removes those, unloads the modules from `sys.modules`, deletes the files and forgets the plugin's preferences. If `__uninstall_plugin__` raises, native C extensions (`.so`/`.pyd`/`.dylib`) were loaded, files are locked until restart (scheduled for deferred deletion), or non-Plugin menus / `cmd.set_key` bindings / unclosable widgets remain, the row is marked "Removed, restart to finish".
- **Unload hook.** A plugin may define `__uninstall_plugin__(app)`; when present it runs first, so plugin authors can clean up after themselves. Documented on the website.
- **Installing.** Sources are resolved to a folder or `.py` file in a temporary folder first by `pymol3._plugins.sources` (ZIP / `.tar.gz` safely extracted with Zip-Slip & symlink checks, supporting both packages with `__init__.py` and single-`.py` plugins; GitHub repository or release downloaded as its ZIP; PyMOLWiki page fetched over HTTPS without the upstream `repository.fetchscript` filename bug), then checked (a valid Python identifier module name, an `__init__.py` or a single `.py`), then all questions of the batch are asked in the one confirmation sheet, then copied atomically into the install location, which is added to the startup path without polluting `~/.pymolpluginsrc.py`. Downloads run on a worker thread; the dialog stays responsive and **Cancel** stops the batch between plugins.
- **Install location.** The default is a PyMOL+-only folder (`%LOCALAPPDATA%\PyMOL-Open-Source\plugins` on Windows so it stays separate from Inno Setup's `%APPDATA%\PyMOL-Open-Source` install tree, `~/Library/Application Support/PyMOL-Open-Source/plugins` on macOS, `${XDG_DATA_HOME:-~/.local/share}/PyMOL-Open-Source/plugins` on Linux), so an uninstall or a plugin's pip packages never affect the other PyMOLs on the machine (Schrödinger's, conda's, the pip wheel), which share `~/.pymol/startup` and `~/.pymolpluginsrc.py`. The chosen folder and provenance (`plugins_registry.json`) are stored by `pymol3._plugins` (and mirrored in `QSettings`); `startup_wrapper.py` and the feature install the startup-path hook so PyMOL+ plugins load in both the new and the classic GUIs without writing PyMOL+'s private folder into `~/.pymolpluginsrc.py`. Plugins in other folders on the startup path (an existing `~/.pymol/startup` among them) are listed and usable, marked with their folder. When the chosen folder is one other PyMOLs read, the sheet notes that a plugin's pip packages are available only in PyMOL+.
- **GitHub.** A repository URL installs from its latest release's ZIP if there is one, else from the default branch's ZIP; the plugin is the folder with `__init__.py` at the archive's root or its single top folder, as `extract_zipfile` decides today.
- **Catalog file.** `distribution/plugin_catalog/catalog.json`, one entry per plugin: `name`, `title`, `description`, `version`, `licence`, `homepage`, `url` (HTTPS), `sha256`, `requirements` (pip lines) and `tested_with` (PyMOL+ version). A Bazel test checks it against `catalog.schema.json`, that every URL is HTTPS and every name unique. The app fetches it from `https://raw.githubusercontent.com/open-protein-platform/pymol-plus/production/distribution/plugin_catalog/catalog.json`, caches it in the user's cache folder for a day, and ships the file as the offline copy. A download whose checksum does not match is refused. Entries are permissively licensed or GPL/LGPL plugins whose licence is shown; an entry is added only after it was installed and used in the app on Windows, macOS and Linux, and `tested_with` records that version; with an older `tested_with` than the running PyMOL+ the entry shows "not tested with this version" but stays installable.
- **Network.** The first network access asks once, as PyMOL's `confirm_network_access` does today; the answer is remembered in the app's `QSettings`.
- **Dependencies.** pip joins the app's bundle (`distribution/requirements.in`); PyMOL+ runs it as a child process of the bundle's own interpreter (`runtime/python.exe` with `CREATE_NO_WINDOW` on Windows, `runtime/bin/python3` elsewhere) with `--target` set to a per-user folder (`<local user data>/PyMOL-Open-Source/plugin-packages/py3.13`), `--only-binary=:all:` (users have no compilers) and a constraints file pinning the bundled packages (numpy, PySide6, biopython and the rest, filtering out already-bundled requirements), so a plugin can never replace them. The app's `startup_wrapper.py` puts that folder on `sys.path` after the bundle's own site-packages, in both GUIs, so installed plugins keep working in the classic GUI. Which plugin needs which package (including transitive dists) is recorded in a small JSON beside the folder, so uninstall removes only packages no other plugin needs by deleting each dist's `.dist-info/RECORD` entries.
- **Exported plugin list.** A JSON file with a format version and, per plugin, its name, version and source (catalog name, URL, or "local file", which cannot be reinstalled elsewhere and is listed as skipped).
- **Internal package.** `pymol3._plugins` is internal to the app, not a public API: the new GUI and the bundled pip exist only in the app.
- **The dialog** follows the `opp-gui` Qt style (views and controllers in their own packages, `PluginManagerView` and `PluginManagerViewController`) and takes every colour and size from the PyMOL+ theme tokens.

**Facts from the code that bind the design.**

- `installPluginFromFile` (`modules/pymol/plugins/installation.py`) handles one file per call and asks through `tkMessageBox` (a `QMessageBox` in the Qt GUI) for the plugin folder, overwriting, reinstalling and citation, then loads the plugin with `PluginInfo.load(force=1)`; it cannot run a batch without a box per plugin, so the new service does the copying itself and reuses `get_name_and_ext`, `extract_zipfile`, `check_valid_name`, `cmp_version` and `get_default_user_plugin_path`.
- `PluginInfo.uninstall` (`modules/pymol/plugins/__init__.py`) deletes the files, drops the plugin from `plugins` and `autoload` and asks for a restart; nothing removes menu entries or commands.
- Plugin menu entries go through `addmenuitem`/`addmenuitemqt` to `pmgapp.menuBar`, the Qt GUI's `mimic_pmg_tk.PmwMenuBar` over `menudict`; `initializePlugins` (`pmg_qt/pymol_qt_gui.py`) clears the Plugin menu, adds Plugin Manager, then loads the plugins. `pymol3.app.start` runs before and `ready` after it.
- The app's bundle has a Python interpreter in `runtime/` and a fixed site-packages without pip; on macOS it lies inside the signed `.app` and must not be written to.
- The new GUI exists only in the app (`distribution/edited/`), so the new Plugin Manager is an app feature; the wheel only carries `pymol3._plugins`.

## Global Constraints

Quoted from AGENTS.md and the ADRs:

- ADR 0001: PyMOL API additions live in `pymol3`; no file under `modules/pymol/`, `modules/pmg_qt/` or `modules/pmg_tk/` changes. The app hook is the existing `pymol3.app` registry; the only edited file is `distribution/edited/pymol/startup_wrapper.py`.
- "PySide6 stays at 6.9 … Python 3.13."
- "New dependency versions only when they are at least 14 days old" (pip in the bundle).
- "App package and AppStream license: `BSD-3-Clause AND LGPL-3.0-only AND HPND`"; pip's licence joins the bundle's third-party licence files.
- Python follows `opp-workflow:python-style`; `python3 .opp/style/check.py --committed` passes on each step's last push. GUI code follows `opp-gui:qt-style` and `opp-gui:qt-themes`.
- "Pull requests get the Bazel check only."
- New files carry `SPDX-License-Identifier: BSD-3-Clause`.

## Scope

modules/pymol3/**
tests/pymol3_plugins/**
tests/BUILD.bazel
tools/bazel/requirements.in
tools/bazel/requirements_lock.txt
scripts/test_wheel.py
distribution/edited/pymol/startup_wrapper.py
distribution/edited/startup_wrapper_test.py
distribution/plugin_catalog/**
distribution/requirements.in
distribution/requirements_lock.txt
distribution/licenses/**
distribution/bundle/**
distribution/docs/website/**

## Done

All four steps below are merged into `production`; in the new GUI a user installs five plugins from the catalog, a ZIP and a GitHub URL in one batch, with a plugin that needs a pip package, and uninstalls three of them without a restart.

## Non-goals

- Changing PyMOL's Plugin Manager in the classic GUI or any file under `modules/pymol/`.
- Running plugins in a sandbox or vetting plugins that are not in the catalog.
- Hosting plugin files: the catalog points to the plugins' own downloads.
- Packages that need a compiler (source-only distributions), and conda packages.
- Undoing what a plugin did to the scene, settings or key bindings on uninstall.
- Automatic updates in the background; updates happen when the user presses Update.

## Steps

All four steps are implemented on one dedicated feature branch `plugin-manager` (with a pause at the start of Step 3 for developer approval of the 5–10 seed catalog plugins).

1. **The install and uninstall service** (`plugin-manager-core`): `pymol3._plugins` without GUI: resolving sources (files, folders, ZIPs, URLs, PyMOLWiki, GitHub) to plugins, batch install with one list of questions and per-plugin results, the load tracker and restart-free uninstall with `__uninstall_plugin__`, exporting and installing a plugin list; tests against a headless PyMOL with sample plugins.
2. **The Plugin Manager dialog** (`plugin-manager-dialog`): `PluginManagerView` and `PluginManagerViewController` with the Installed and Settings tabs, drop zone, Install from files…, URL field, the batch confirmation sheet, progress and result summary, registration as a PyMOL+ GUI feature that takes over Plugin → Plugin Manager in the new GUI; offscreen Qt tests in both themes.
3. **The catalog** (`plugin-catalog`): `distribution/plugin_catalog/` with `catalog.json`, its schema and the Bazel test, the first tested entries (Claude's proposed list of 5–10 plugins, one with a pip dependency that has wheels for every app platform, approved by the developer), fetching, caching and the offline copy, checksums, the Catalog tab, Update and Update all.
4. **Dependencies** (`plugin-dependencies`): pip in the bundle with its licence, the per-user packages folder on `sys.path` in `startup_wrapper.py`, the constraints from the bundled packages, wheels only, the dependency record and its clean-up on uninstall, the packages in the confirmation sheet; the website page "Plugins in PyMOL+" (installing, the catalog, `__uninstall_plugin__`, adding a plugin to the catalog).

## Review Focus

- **A plugin that does not come back.** Uninstall must remove its menu entries and commands, and a reinstall in the same run must load the new code, not the cached modules. Covered by a test that installs, uninstalls and reinstalls a changed sample plugin and checks the Plugin menu, `cmd.keyword` and the new behaviour.
- **One bad plugin in a batch.** A broken ZIP, a 404 URL or a plugin whose `__init_plugin__` raises must not stop the rest or leave half-copied files. Covered by a batch test with one of each among good plugins.
- **Bundled packages replaced.** A plugin requiring another numpy or PySide6 must not change the app's packages. Covered by a test with a requirement that conflicts with the constraints, which must fail with a clear message.
- **Tampered catalog downloads.** A file whose SHA-256 does not match its entry is refused. Covered by a test with a wrong checksum.
- **The classic GUI unchanged.** With the classic style, Plugin → Plugin Manager opens PyMOL's dialog. Covered by a `pymol3.app` test in the classic style.

## Acceptance criteria

- In the new GUI, Plugin → Plugin Manager opens the new Plugin Manager; in the classic GUI it opens PyMOL's.
- Dropping three `.py` and `.zip` files and a folder onto the Plugin Manager installs all four after one confirmation, and they load at once.
- A PyMOLWiki URL, a ZIP URL and a GitHub repository URL each install a plugin.
- Ticking several plugins in Installed and pressing Uninstall removes them, their Plugin menu entries and their commands without a restart; a plugin that leaves something behind is marked "Removed, restart to finish".
- The Catalog tab lists the catalog's plugins, installs several at once, refuses a download with a wrong checksum, shows Update available and updates; without a network it shows the bundled copy.
- A plugin with a `requirements.txt` gets its packages, as wheels, into the per-user folder; they import in the new and the classic GUI; the bundled packages stay unchanged; uninstalling the last plugin that needs a package removes it.
- The install location is shown in the confirmation sheet and in Settings; the folder icon button beside it (tooltip and accessible name "Change location") opens the folder picker, and new plugins go to the folder chosen.
- Export plugin list… and Install from list… reproduce the catalog and URL plugins on another machine in one batch.
- No file under `modules/` outside `modules/pymol3/` changes; `bazel test //...` and `bazel test //distribution/...` pass.

## Verification

- `bazel test //tests/pymol3_plugins/...` runs the service tests (sources, batch install, tracker, uninstall and reinstall, plugin lists, dependency installer with a local wheel folder, catalog parsing and checksums) against a headless PyMOL, and the dialog's pytest-qt tests offscreen in both themes.
- `bazel test //distribution/...` passes, with the catalog schema test, the `startup_wrapper` test for the packages folder and the app's smoke test.
- `python3 .opp/style/check.py --committed` reports no findings.
- By hand: on Windows, macOS and Linux, the app in the new GUI installs a batch of catalog, ZIP and GitHub plugins (one with a pip dependency) and uninstalls them without a restart.
