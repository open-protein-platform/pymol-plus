# PyMOL+ with Claude

Claude can work in PyMOL for you: load structures, select and colour, measure, align, render images, write scripts and run analyses. It does so through **pymol-mcp**, an MCP server that ships with the app and with the Python wheel. Claude Code, Claude Desktop and other MCP clients start it.

pymol-mcp works in one of two places:

- **Your open PyMOL+**, when you switch on live mode there. You see each command Claude runs that changes your session.
- **A headless PyMOL** of its own, without a window, when no PyMOL+ is in live mode. It ends with Claude's session.

Every answer Claude gets ends with the PyMOL that answered, for example `[answered by: live PyMOL+ (pid 4242)]` or `[answered by: headless PyMOL]`.

## Live mode

Live mode needs the new GUI: **Display -> New GUI** (or start with `--new-gui`).

1. Choose **Plugin -> Allow Claude to control PyMOL+**. The check mark shows that live mode is on; PyMOL+ remembers it for the next start.
2. When Claude connects for the first time, PyMOL+ asks: **Claude wants to control PyMOL+.** Choose **Allow** or **Deny**. Allow holds until PyMOL+ closes. Without an answer, the connection is refused after 60 seconds.
3. While Claude is connected, the status bar shows **Claude connected** with a **Disconnect** button. Disconnect drops the connection; live mode stays on.

Claude's commands, and its Python code as `/` lines, appear in the output panel and in the command history, as if you had typed them. Reading tools (listing objects, reading the view, measuring, rendering a preview image) change nothing and add no command. Choose **Plugin -> Allow Claude to control PyMOL+** again to switch live mode off.

## Install the pymol-mcp command

Claude starts pymol-mcp by its name, so it has to be on your `PATH`.

### In the app

Choose **Plugin -> Install the pymol-mcp command...** in PyMOL+:

- **Windows:** adds the app's `bin` folder to your user `Path`. Programs started afterwards find `pymol-mcp`; restart Claude Code or Claude Desktop if they are open.
- **macOS and Linux:** creates the link `~/.local/bin/pymol-mcp`. If `~/.local/bin` is not on your `PATH` yet, the dialog says so; add it in your shell's profile.

The Linux `.deb` and `.rpm` packages also install `/usr/bin/pymol-mcp`.

### With the Python wheel

```shell
pip install "pymol-open-source-whl[mcp]"
```

The `mcp` extra brings the MCP SDK and installs the `pymol-mcp` command into the environment.

## Claude Code

Install the PyMOL+ plugin, which starts pymol-mcp and brings skills for PyMOL's commands, scripting and common recipes:

```shell
claude plugin marketplace add open-protein-platform/pymol-plus
claude plugin install pymol-plus@pymol-plus
```

Without the plugin, register the server alone with `claude mcp add pymol-plus -- pymol-mcp`.

## Claude Desktop

Claude Desktop starts its servers without your shell's `PATH`, so it needs pymol-mcp's absolute path. After **Install the pymol-mcp command...**, click **Copy Claude Desktop configuration** in the dialog and add the copied entry to Claude Desktop's configuration (**Settings -> Developer -> Edit Config**):

```json
{
  "mcpServers": {
    "pymol-plus": {
      "command": "/home/you/.local/bin/pymol-mcp"
    }
  }
}
```

Restart Claude Desktop afterwards.

## Headless use

Without a PyMOL+ in live mode, pymol-mcp starts a headless PyMOL the first time Claude uses a tool, and ends it with the session. This suits batch analyses and scripts that should not touch your open session.

- Claude can switch with its `connect` tool: `live` for your open PyMOL+, `headless` for a fresh headless PyMOL, `auto` for live when one is found. `list_instances` lists the PyMOL+ windows in live mode.
- If a live PyMOL+ goes away during a session, pymol-mcp says so instead of continuing silently elsewhere.
- The environment variable `PYMOL_MCP_MODE` (`auto`, `live` or `headless`), or the option `pymol-mcp --mode`, sets where a session starts.

## The tools

| Tool | What it does |
|---|---|
| `run_pymol` | Runs PyMOL command lines and returns PyMOL's output |
| `run_python` | Runs Python inside PyMOL and returns the output and the last value |
| `load`, `fetch` | Loads a file, or fetches an entry from the PDB |
| `list_objects` | Lists objects, selections, groups and states |
| `get_view`, `set_view` | Reads or sets the camera |
| `measure` | Measures a distance, angle or dihedral, or lists contacts |
| `align` | Superposes structures with `align`, `super` or `cealign` and reports the RMSD |
| `render_image` | Renders the current view, so Claude sees it |
| `save` | Saves a session, a structure or an image |
| `connect`, `list_instances` | Choose the PyMOL to work in |

Each tool call has a timeout (120 seconds unless Claude asks for another). Python loops, PyMOL commands and ray tracing that run longer are stopped, and Claude is told. A blocking call, such as a long shell command or `time.sleep`, cannot be stopped: it keeps PyMOL busy until it ends, and Claude is told that it is still running.

## Safety

- pymol-mcp and PyMOL+ talk only on your own computer (`127.0.0.1`), never over the network.
- Every connection needs a random token that PyMOL+ writes into a file only your user account can read.
- Live mode is off until you switch it on, and each new client is asked about first.
- Once allowed, Claude can run anything you could type at PyMOL's prompt, Python and shell commands included. Allow only clients you trust, and use **Disconnect** or switch live mode off to stop them.

## Troubleshooting

- `pymol-mcp --help` lists the options. Started by hand, pymol-mcp waits for Claude's messages and shows nothing.
- `pymol-mcp --debug`, or the environment variable `PYMOL_MCP_DEBUG=1`, logs every step to the error output: which PyMOL was chosen, every request and its result, and the headless PyMOL's own log. Claude Code keeps it in its MCP log (`claude --debug`); Claude Desktop in its MCP log files.
- When the headless PyMOL cannot start, Claude is told its last error lines.
