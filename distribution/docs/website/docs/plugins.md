# Plugins in PyMOL+

In **PyMOL+** (**Display -> New GUI** or `--new-gui`), **Plugin -> Plugin Manager** opens the redesigned Plugin Manager with three tabs: **Installed**, **Catalog**, and **Settings**. In the classic GUI, **Plugin -> Plugin Manager** keeps PyMOL's original dialog while still loading plugins and Python dependencies managed by PyMOL+.

## Installing Plugins in One Batch

You can install one or many plugins in a single confirmation step:

- **Drag & drop:** Drop `.py` files, `.zip` or `.tar.gz` archives, or plugin folders directly onto the Plugin Manager.
- **File picker:** Click **Install from files** to choose multiple files at once.
- **URLs, GitHub, and PyMOLWiki:** Paste one or more URLs (one per line) pointing to raw `.py` files, archives, PyMOLWiki script pages, or GitHub repositories/releases, and click **Install**.

Before anything is copied, a single confirmation dialog lists every plugin in the batch, its version, any Python packages it requires, and warnings (for example, already installed or downloaded from a non-catalog URL). One failing source never blocks the rest of the batch.

### Install Location

New plugins are installed into a dedicated PyMOL+ user folder so they stay isolated from any other PyMOL installation on your machine:

- **Windows:** `%LOCALAPPDATA%\PyMOL-Open-Source\plugins`
- **macOS:** `~/Library/Application Support/PyMOL-Open-Source/plugins`
- **Linux:** `${XDG_DATA_HOME:-~/.local/share}/PyMOL-Open-Source/plugins`

You can view and change this directory using the **Change location** folder icon button in the confirmation dialog or **Settings** (for example, to target `~/.pymol/startup` when sharing plugins across PyMOL builds). On **Settings**, **Open install folder** opens the directory in your file manager and **Reset install location** restores the default PyMOL+ location.

Use **Select all** on either **Installed** or **Catalog** to toggle every visible entry at once, and enable **Allow online catalog and downloads** or **Load new plugins at start** on **Settings** to configure remote downloads and default autoloading.

### Keyboard Shortcuts

- `Ctrl+F` (`Cmd+F` on macOS): focus the filter/search box on **Installed** or **Catalog**.
- `F5` / `Ctrl+R`: refresh the **Catalog** tab when active.
- `Delete`: uninstall selected rows on **Installed** cleanly.

### Setting Up a New Machine

- **Export plugin list** writes installed plugins and their sources (`catalog`, `url`, `github`, `pymolwiki`) to a JSON file. Local-only file installs are skipped during re-import.
- **Install from list** reads an exported JSON file and stages every transferable plugin in one batch.

## Uninstalling Without Restarting

Select one or more rows on the **Installed** tab and click **Uninstall**, then confirm in the removal prompt. PyMOL+ removes:

- Menu items added under **Plugin** and **Legacy Plugins**
- Commands registered via `cmd.extend`
- Plugin windows and dock panels
- Loaded Python modules and files on disk

If a plugin loaded native C extensions, locked files on Windows, or registered global key bindings (`cmd.set_key`) or top-level menus outside **Plugin**, the row is marked **Removed, restart to finish** and deleted on next startup.

## Curated Catalog & Updates

The **Catalog** tab displays plugins tested with PyMOL+, showing each entry's version, open-source licence, homepage, and badges (`Installed`, `Update available`, or `Not tested with this version`).

- Remote fetches require your confirmation once (remembered in Settings) and are cached locally for 24 hours.
- Without network access, PyMOL+ automatically displays the bundled offline catalog shipped with the app.
- Every catalog download is verified against its recorded SHA-256 checksum before staging or installation; checksum mismatches are rejected.
- Filter the catalog by search text or with the **All**, **Installed**, and **Updates** quick-filter chips.
- Use **Update** on selected **Installed** rows or **Update all** in the **Catalog** tab to upgrade catalog plugins live.

## Python Dependencies

Plugins can declare Python package dependencies in a `requirements.txt` file (for local/GitHub folders or archives) or in their catalog entry:

- Packages are installed as binary wheels (`--only-binary=:all:`) into a per-user folder (`plugin-packages`) using the app's bundled `pip`.
- Bundled core packages (`numpy`, `PySide6-Essentials`, `biopython`, `Pmw`, `msgpack`, `simplejson`, `rules`) are pinned via a constraints file so plugins cannot replace or downgrade the application runtime. Conflicting constraints fail cleanly for that plugin.
- When you uninstall the last plugin that depends on an installed package, PyMOL+ automatically removes that distribution's files using its `.dist-info/RECORD` manifest.

## Writing Restart-Free Plugins (`__uninstall_plugin__`)

When PyMOL+ unloads your plugin, it cleans up `Plugin` menu entries, `cmd.extend` commands, dock widgets, and modules automatically. If your plugin also allocates background threads, timers, temporary files, or external callbacks, define an optional `__uninstall_plugin__(app)` hook:

```python
def __init_plugin__(app=None):
    from pymol import cmd
    from pymol.plugins import addmenuitemqt
    addmenuitemqt("My Tool", open_my_tool)
    cmd.extend("my_tool_cmd", run_my_tool)


def __uninstall_plugin__(app=None):
    # Stop timers, threads, or close custom resources cleanly.
    stop_background_worker()
```

PyMOL+ calls `__uninstall_plugin__(app)` first during uninstall and upgrade.

## Adding a Plugin to the Catalog

The curated catalog lives in `distribution/plugin_catalog/catalog.json` and is validated on every pull request by `distribution/plugin_catalog/catalog_test.py` against `distribution/plugin_catalog/catalog.schema.json`.

Each entry must include:

- `name`: Unique valid Python identifier matching the installed plugin module
- `title`, `description`, `version`, `licence`: Open-source metadata shown in the Catalog tab
- `homepage`, `url`: HTTPS URLs (prefer immutable commit-pinned or release-tag URLs)
- `sha256`: Lowercase 64-character hexadecimal SHA-256 digest of the payload at `url`
- `requirements`: List of wheel-installable PEP 508 specifiers (empty list `[]` if none)
- `tested_with`: PyMOL+ application version string verified against

Before submitting a catalog pull request, install and test the plugin cleanly in PyMOL+ and run `bazel test //distribution/plugin_catalog:catalog_test`.
