# An MCP server and Claude Code plugin for PyMOL+ Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude drives the open PyMOL+ (live mode), analyses structures in a headless PyMOL, and helps write PyMOL scripts and plugins, through one stdio MCP server `pymol-mcp` and a Claude Code plugin "pymol-plus" with PyMOL skills.

**Architecture:** `pymol3.bridge` is a plain-Python TCP server on `127.0.0.1` with a token. It runs inside the app, started by the live-mode GUI feature `pymol3._live`, or in a headless child PyMOL (`pymol3._bridge_headless`). It runs each request on a worker thread under PyMOL's API lock. `pymol3.mcp` is the stdio MCP server, built on the `mcp` SDK's `MCPServer`. It attaches to a live PyMOL+ through its discovery file, or starts the headless child. A Claude Code plugin under `integrations/claude-code/` registers `pymol-mcp` and ships the skills.

**Tech Stack:** Python 3.10+ (app: 3.13), `mcp` 2.3.0 (`mcp.server.mcpserver`), `socket`, `threading`, `ctypes` (async exceptions), PyMOL `cmd`, PySide6 6.9 through `pymol.Qt` (live feature only), Bazel `rules_python` and `rules_cc`, pytest.

**Spec:** `.opp/plans/features/mcp-server.md` (design, decisions, and the gap review of 2026-12-08). Issue #22.

## Parent

`features/mcp-server.md`, its single step "mcp-server" (one branch, one pull request).

## Global Constraints

- No file under `modules/pymol/`, `modules/pmg_qt/`, `modules/pmg_tk/`, `modules/chempy/` or `modules/pymol2/` changes. New code goes in `modules/pymol3/`, and app hooks are marked segments in `distribution/edited/`.
- "New dependency versions only when they are at least 14 days old." `mcp` 2.3.0 was released 2026-10-02. Every locked transitive dependency must be at least 14 days old too.
- The app's licence expression stays `BSD-3-Clause AND LGPL-3.0-only AND HPND`. The new dependencies' licence texts go into the bundle's `licenses/` folder through the bundle's `distributions` list.
- Python follows `opp-workflow:python-style`: 2-space indent, `tmp_` locals, module imports only (`from mcp.server import mcpserver`, never `from mcp.server.mcpserver import MCPServer`), Google docstrings, 80 columns. `python3 .opp/style/check.py --committed` must report no findings.
- New files start with `# SPDX-License-Identifier: BSD-3-Clause`.
- The live feature runs only in the New GUI style, as `pymol3.app` already enforces. The classic style gets no MCP menu entries.
- Pull requests get the Bazel check only.

## Review Focus

- **Another local program connects.** Without the token, or with a wrong token, the connection closes after one error frame, and no command runs. Test: `test_bridge_rejects_missing_token` and `test_bridge_rejects_wrong_token` (Task 6).
- **The user types while Claude's request runs.** The request's result holds only the request's own output, and the user's lines still reach the output panel. Test: `test_capture_excludes_lines_queued_before_request` (Task 4) and `test_tick_writes_bridge_lines_to_panel` (Task 7).
- **A request that never returns.** `while True: pass`, `time.sleep(600)` and a big `ray` end after the timeout with a timeout error, and the bridge serves the next request. Test: `test_timeout_*` (Task 4).
- **The headless child is left running.** It exits when the MCP server's process ends, even if the server is killed. Test: `test_headless_child_exits_when_parent_stdin_closes` (Task 6) and `test_session_end_stops_child` (Task 9).
- **The app and `pymol-mcp` are different versions.** A protocol mismatch gives a clear error naming both versions, never a hang. Test: `test_handshake_version_mismatch` (Task 2).

---

## File structure

| File | Responsibility |
|---|---|
| `modules/pymol3/app.py` (modify) | New `Feature.menus` phase and `plugins_initialized(window)` |
| `distribution/edited/pmg_qt/pymol_qt_gui.py` (modify) | Marked segment at the end of `initializePlugins()` |
| `modules/pymol3/_plugins/__init__.py` (modify) | Plugin Manager replacement moves from `ready` to `menus` |
| `modules/pymol3/_bridge_protocol.py` | Frames, handshake, protocol version, error frames |
| `modules/pymol3/_bridge_discovery.py` | Per-user folder, token, discovery files, stale pruning |
| `modules/pymol3/_bridge_exec.py` | Run one request on a worker thread: lock, capture, timeout |
| `modules/pymol3/_bridge_tools.py` | The tool operations on PyMOL's `cmd` |
| `modules/pymol3/bridge.py` | `BridgeServer`: listen, authenticate, one client, dispatch |
| `modules/pymol3/_bridge_headless.py` | Headless child entry point |
| `modules/pymol3/_live.py` | Live-mode GUI feature: menu, confirmation, status, tick |
| `modules/pymol3/_mcp_client.py` | Bridge client used by the MCP server |
| `modules/pymol3/_mcp_session.py` | Mode choice, `connect`, instances, child lifecycle |
| `modules/pymol3/mcp.py` | `MCPServer` tools, `main()`; `python -m pymol3.mcp` |
| `modules/pymol3/_mcp_install.py` | Put `pymol-mcp` on the user's `PATH` |
| `tests/pymol3_bridge/`, `tests/pymol3_mcp/`, `tests/pymol3_live/` | Tests |
| `pyproject.toml`, `tools/bazel/pyproject.bzl`, `tools/bazel/pyproject_repo.bzl`, `tools/bazel/wheel/BUILD.bazel` | `[mcp]` extra and `pymol-mcp` console script |
| `tools/bazel/requirements.in`/`_lock.txt`, `distribution/requirements.in`/`_lock.txt`, `distribution/bundle/BUILD.bazel` | `mcp` for tests and the app |
| `distribution/launcher/` | `pymol-mcp` console launcher |
| `distribution/linux/BUILD.bazel` | `/usr/bin/pymol-mcp` link in .deb/.rpm |
| `integrations/claude-code/`, `.claude-plugin/marketplace.json` | Plugin and marketplace |
| `distribution/docs/website/docs/` | "Use PyMOL+ with Claude" page |

## Bridge protocol (binds Tasks 2–9)

- **Frame:** a 4-byte big-endian unsigned length, then that many bytes of UTF-8 JSON. The maximum frame is 64 MiB (`MAX_FRAME`). A larger length closes the connection.
- **Handshake:** the client sends `{"type": "hello", "token": str, "protocol": PROTOCOL_VERSION, "client": str}`. The server answers `{"type": "welcome", "protocol": int, "instance": InstanceInfo}` or `{"type": "error", "code": str, "message": str}` and closes. Error codes: `bad_token`, `protocol_mismatch`, `busy` ("already connected"), `denied`, `no_answer` (60 s without Allow/Deny).
- **Request:** `{"type": "request", "id": int, "tool": str, "args": dict, "timeout": float}`. **Response:** `{"type": "result", "id": int, "ok": bool, "output": str, "value": json|None, "image_png_base64": str|None, "error": str|None, "timed_out": bool, "still_running": bool}`.
- `PROTOCOL_VERSION = 1`. Tokens are compared with `hmac.compare_digest`.
- `InstanceInfo` (also the discovery file's JSON): `{"pid": int, "port": int, "token": str, "started": float, "protocol": int, "mode": "live"|"headless", "version": str}`. The headless child never writes a discovery file.

---

### Task 1: Menu phase in the shared GUI hooks

**Files:**
- Modify: `modules/pymol3/app.py` (`Feature`, `_State`, `ready`, new `plugins_initialized`)
- Modify: `distribution/edited/pmg_qt/pymol_qt_gui.py` (end of `initializePlugins()`, new marked segment)
- Modify: `modules/pymol3/_plugins/__init__.py` (`ready` → `menus`)
- Test: `tests/pymol3_app/test_app.py`, `tests/pymol3_plugins/test_feature_integration.py`

**Interfaces:**
- Produces: `Feature.menus: Callback | None = None`, which adds the feature's menu entries. `ready(window)` runs every `ready`, then every `menus`. `plugins_initialized(window: QMainWindow) -> None` runs every `menus` again in the New GUI style. Before `ready` has run once it does nothing, because `execapp()` calls `initializePlugins()` before `ready`.

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_app/test_app.py`:
  - `test_ready_runs_menus_after_ready`: the call order is `["ready", "menus"]`.
  - `test_plugins_initialized_reruns_menus_in_new_style`: after `ready`, `plugins_initialized` runs `menus` once more.
  - `test_plugins_initialized_before_ready_does_nothing`
  - `test_plugins_initialized_classic_runs_nothing`
  - `test_failing_menus_switches_feature_off`: same contract as the existing failing-phase tests.

  Add to `test_feature_integration.py`: `test_plugin_manager_action_replaced_again_after_reinitialize`. It clears the Plugin menu, re-adds PyMOL's "Plugin Manager" action, calls `plugins_initialized`, and asserts the action's object name is `pymol3_plugin_manager_action`.
- [ ] **Step 2: Run** `bazel test //tests:tests --test_arg=-k --test_arg="menus or plugins_initialized or reinitialize"`. Expected: FAIL, because `Feature` has no `menus`.
- [ ] **Step 3: Implement.** Add `self.ready_done = False` to `_State`. `ready` sets it after its phases. `plugins_initialized` calls `_run_all("menus", window)` only if `style() == NEW and _state.ready_done`. In `_plugins/__init__.py`, rename `ready` to `menus` and register `menus=menus`. Add the marked segment as the last lines of `initializePlugins()`, with the author line `# :author Hannah Kullik`:
  ```python
  # PyMOL+ GUI features add their Plugin menu entries again, since this
  # method clears the Plugin menu, in the new GUI only
  import pymol3.app
  pymol3.app.plugins_initialized(self)
  ```
- [ ] **Step 4: Run** the step 2 command, then `bazel test //tests:tests //tests:pymol3_plugins_tests //distribution/edited:all`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(app): re-add feature menu entries after Plugin → Initialize Plugin System`.

### Task 2: Bridge protocol

**Files:** Create `modules/pymol3/_bridge_protocol.py`. Test: `tests/pymol3_bridge/test_protocol.py` (plus `__init__.py` and a `conftest.py` for the package).

**Interfaces:**
- Produces: `PROTOCOL_VERSION = 1`, `MAX_FRAME = 64 * 1024 * 1024`.
- `class ProtocolError(Exception)` with `code: str`.
- `send_frame(sock: socket.socket, message: Mapping[str, object]) -> None`.
- `recv_frame(sock: socket.socket) -> dict[str, object]`, which raises `ProtocolError("closed")` on EOF and `ProtocolError("too_large")` above `MAX_FRAME`.
- `hello(token: str, client: str) -> dict`.
- `check_hello(message: Mapping[str, object], token: str) -> None`, which raises `ProtocolError` with `bad_token` or `protocol_mismatch`. The mismatch message is `"PyMOL+ speaks bridge protocol {server}, pymol-mcp speaks {client}; update the older one"`.
- `error(code: str, message: str) -> dict`.

- [ ] **Step 1: Write failing tests** over a `socket.socketpair()`:
  - `test_frame_round_trip` (with non-ASCII text)
  - `test_recv_frame_eof_raises_closed`
  - `test_recv_frame_rejects_oversized_length`, which sends the header `struct.pack(">I", MAX_FRAME + 1)`
  - `test_check_hello_accepts_right_token`
  - `test_check_hello_rejects_wrong_token`
  - `test_handshake_version_mismatch`, which asserts both version numbers appear in the message
- [ ] **Step 2: Run** `bazel test //tests:tests --test_arg=tests/pymol3_bridge`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.** Use `struct` and `json`, and `hmac.compare_digest` on the UTF-8 bytes. A partial read loops until the full length has arrived.
- [ ] **Step 4: Run** the step 2 command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(bridge): add the length-prefixed JSON protocol with token handshake`.

### Task 3: Discovery files and token

**Files:** Create `modules/pymol3/_bridge_discovery.py`. Test: `tests/pymol3_bridge/test_discovery.py`.

**Interfaces:**
- Produces: `discovery_folder() -> pathlib.Path`, created with mode `0o700` on POSIX:
  - Linux: `$XDG_RUNTIME_DIR/pymol-plus`, else `~/.cache/PyMOL-Open-Source/mcp`
  - macOS: `~/Library/Caches/PyMOL-Open-Source/mcp`
  - Windows: `%LOCALAPPDATA%\PyMOL-Open-Source\mcp`
  - `PYMOL_MCP_DISCOVERY_DIR` overrides it, for tests.
- `new_token() -> str`, using `secrets.token_urlsafe(32)`.
- `write_instance(info: Mapping[str, object]) -> pathlib.Path` writes `<pid>.json` with mode `0o600`. It creates the file with `os.open(..., O_CREAT | O_EXCL | O_WRONLY, 0o600)` and then renames it into place.
- `remove_instance(pid: int) -> None`.
- `list_instances() -> list[dict]` returns the live ones, newest `started` first. It deletes files whose process is gone (`os.kill(pid, 0)` on POSIX, `OpenProcess` through `ctypes` on Windows) and skips unreadable files.

- [ ] **Step 1: Write failing tests:**
  - `test_folder_and_file_are_private` (POSIX only, `pytest.mark.skipif` on Windows): folder `0o700`, file `0o600`
  - `test_list_instances_newest_first`
  - `test_list_instances_prunes_dead_pid`, using the pid of a finished `subprocess.run([sys.executable, "-c", ""])`
  - `test_list_instances_skips_corrupt_file`
  - `test_override_folder_from_environment`
- [ ] **Step 2: Run** the `pymol3_bridge` tests. Expected: FAIL.
- [ ] **Step 3: Implement** to the interface above.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bridge): add private discovery files and tokens`.

### Task 4: Request execution: lock, capture, timeout

**Files:** Create `modules/pymol3/_bridge_exec.py`. Test: `tests/pymol3_bridge/test_exec.py`, which runs against the in-process headless `pymol.cmd` the test suite already uses.

**Interfaces:**
- Produces: `@dataclasses.dataclass class Outcome`: `ok: bool`, `output: str`, `value: object`, `image_png: bytes | None`, `error: str | None`, `timed_out: bool`, `still_running: bool`.
- `class Executor`, constructed as `Executor(cmd_module, feedback: FeedbackMode)`. `FeedbackMode` is `"queue"` (live: PyMOL queues feedback for the GUI) or `"fd"` (headless: C output goes to file descriptor 1).
  - `run(operation: Callable[[], ToolResult], timeout: float) -> Outcome`. `ToolResult` is `tuple[object, bytes | None]`, a value and an optional PNG.
  - `pending_panel_lines() -> list[str]`: the lines drained from PyMOL's queue that belong to the user, not the request. The live feature's tick takes them.
  - `request_lines() -> list[str]`: the lines of the last request, for the output panel.
- **Algorithm of `run`:** start a worker `threading.Thread(daemon=True)`. The worker acquires `cmd.lock_api`. In queue mode it drains `cmd._get_feedback()` into `pending_panel_lines` first. It swaps `sys.stdout` and `sys.stderr` for a per-thread proxy: a module-level proxy object that forwards writes from the worker thread to its `io.StringIO` and every other thread's writes to the original stream, installed once. In fd mode it redirects fd 1 to a temporary file with `os.dup2`. It runs `operation`, drains the queue again into the request's output, then restores everything and releases the lock. The caller `join`s with `timeout`. On expiry it calls `cmd.interrupt()`, waits 2 s, then `ctypes.pythonapi.PyThreadState_SetAsyncExc(thread.ident, ctypes.py_object(TimeoutError))` and waits 5 s more. If the thread is still alive, it returns `timed_out=True, still_running=True` (a shell command or C code that ignores the interrupt). Otherwise it returns `timed_out=True, still_running=False`.

- [ ] **Step 1: Write failing tests:**
  - `test_run_returns_value_and_python_output`, where the operation `print("hi")` and returns 42 gives `output == "hi\n"` and `value == 42`
  - `test_run_reports_exception_text`
  - `test_capture_excludes_lines_queued_before_request`, using a fake cmd whose `_get_feedback` returns `["user line"]` first and then `["request line"]`: the request's output has only "request line", and `pending_panel_lines() == ["user line"]`
  - `test_other_thread_output_not_captured`
  - `test_timeout_python_loop`, with `while True: pass` and timeout 0.5: `timed_out` is true, `still_running` is false, and a following `run` succeeds
  - `test_timeout_sleep`, with `time.sleep(600)`
  - `test_timeout_ray_interrupts`, with `cmd.fragment("ala")`, then `cmd.ray(4000, 4000)` and timeout 0.5: it finishes within 10 s with `timed_out` true
  - `test_fd_mode_captures_c_output`, with `cmd.do("print_this")`: an unknown command's C error text appears in `output`
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `Executor` as above. The `PyThreadState_SetAsyncExc` call has a docstring that explains why: it is the only way to end a pure-Python loop in a thread.
- [ ] **Step 4: Run.** Expected: PASS. Run the timeout tests 5 times (`--runs_per_test=5`) to check that they are stable.
- [ ] **Step 5: Commit** `feat(bridge): run requests on a worker thread under the API lock with capture and timeouts`.

### Task 5: Tool operations

**Files:** Create `modules/pymol3/_bridge_tools.py`. Test: `tests/pymol3_bridge/test_tools.py`.

**Interfaces:**
- Produces: `TOOLS: Mapping[str, Callable[[cmd, Mapping[str, object]], ToolResult]]` with these keys and arguments:
  - `run_pymol(lines: str)`: `cmd.do` line by line with `echo=1`, so the command is echoed like a typed one, and `log=1`. Shell lines (`!…`, `system`) and `python … python end` blocks are allowed.
  - `run_python(code: str)`: `exec` in a namespace holding `cmd`. If the last statement is an expression, its value is returned as `repr`.
  - `load(path: str, name: str = "", state: int = 0, format: str = "")` and `fetch(code: str, name: str = "", type: str = "cif")`
  - `list_objects()`: `{"objects": [...], "selections": [...], "groups": [...], "states": {name: count}}`, from `cmd.get_names("objects")`, `cmd.get_names("selections")`, `cmd.get_names_of_type("object:group")` and `cmd.count_states`
  - `get_view()` returns 18 floats; `set_view(view: list[float])` raises `ValueError` unless it gets 18
  - `measure(kind: "distance"|"angle"|"dihedral"|"contacts", selections: list[str], cutoff: float = 4.0)`. `distance`, `angle` and `dihedral` use `cmd.get_distance`, `get_angle` and `get_dihedral` and need 2, 3 and 4 atoms. `contacts` returns atom pairs within `cutoff` between 2 selections, from `cmd.find_pairs`, as `[{"a": "chain/resn`resi/name", "b": ..., "distance": float}]`.
  - `align(mobile: str, target: str, method: "align"|"super"|"cealign" = "align")`: `{"rmsd": float, "atoms": int}`
  - `render_image(width: int = 0, height: int = 0, ray: bool = True)`: `cmd.png` to a temporary file. The long side is at most 1600 px by default (`MAX_IMAGE_SIDE = 1600`), with the other side scaled. Headless always sets `ray=True`, since it has no OpenGL. Returns `(None, png_bytes)`.
  - `save(path: str, kind: "session"|"structure"|"image" = "", selection: str = "all")`. Without `kind`, the kind follows the file extension.

- [ ] **Step 1: Write failing tests**, one per tool, against `pymol.cmd` after `cmd.reinitialize()` with `cmd.fragment("ala")` or two fragments:
  - `test_run_pymol_echoes_and_runs`: `color red` changes the atom colour
  - `test_run_python_returns_last_expression`: `"1 + 1"` gives `"2"`
  - `test_run_python_shell_allowed`: `import subprocess` works
  - `test_list_objects_reports_groups_and_states`
  - `test_set_view_rejects_wrong_length`
  - `test_measure_distance_two_atoms`
  - `test_measure_contacts_cutoff`
  - `test_align_returns_rmsd`
  - `test_render_image_caps_long_side`: a request of 4000×1000 gives a PNG 1600×400 wide, read from the IHDR bytes
  - `test_save_session_by_extension`
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Each tool validates its arguments and raises `ValueError` with a message for Claude.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bridge): add the PyMOL tool operations`.

### Task 6: Bridge server and headless child

**Files:**
- Create `modules/pymol3/bridge.py` and `modules/pymol3/_bridge_headless.py`.
- Test: `tests/pymol3_bridge/test_server.py` and `tests/pymol3_bridge/test_headless.py`.

**Interfaces:**
- Consumes: Tasks 2–5.
- Produces: `class BridgeServer`, constructed as `BridgeServer(cmd_module, *, mode: "live"|"headless", confirm: Callable[[str], bool | None] | None, on_change: Callable[[ConnectionState], None] | None, feedback: FeedbackMode)`.
  - `confirm` is called with the client name off the GUI thread and blocks for at most `CONFIRM_TIMEOUT = 60.0` seconds. `True` means Allow, `False` Deny, `None` no answer. `None` for the whole callback means "always allow" (headless).
  - `ConnectionState` is `"listening"|"connected"|"stopped"`.
  - `start() -> InstanceInfo` binds `("127.0.0.1", 0)` and starts the accept thread. In live mode it writes the discovery file.
  - `stop() -> None` closes the client, removes the discovery file and joins the threads.
  - `disconnect() -> None` drops the current client only.
  - Property `executor: Executor`.
  - One client at a time. A second gets `error("busy", "Another Claude session is already connected to this PyMOL+.")`. An Allow holds for the app's run per client name.
- `_bridge_headless.main(argv: Sequence[str] | None = None) -> int`, run as `python -I -m pymol3._bridge_headless`:
  1. On Linux it loads `sys.prefix/lib/libgomp.so.1` globally if that file exists, as `distribution/linux/app_start.py` does for the app.
  2. It starts PyMOL with `pymol.finish_launching(["pymol", "-cq"])`.
  3. It starts `BridgeServer(mode="headless", confirm=None, feedback="fd")`.
  4. It writes one line of JSON `InstanceInfo` to stdout and flushes, then redirects fd 1 to `os.devnull`.
  5. It blocks reading stdin. On EOF it stops the server and exits 0.

- [ ] **Step 1: Write failing tests** with a real `BridgeServer` on in-process `pymol.cmd` and a raw socket client:
  - `test_bridge_rejects_missing_token`, `test_bridge_rejects_wrong_token`: a request after the error frame gets EOF
  - `test_bridge_binds_loopback_only`: `getsockname()[0] == "127.0.0.1"`
  - `test_second_client_busy`
  - `test_confirm_denied`
  - `test_confirm_no_answer`, with `CONFIRM_TIMEOUT` monkeypatched to 0.2 and `confirm` returning `None`
  - `test_request_round_trip_run_python`
  - `test_disconnect_frees_slot`
  - `test_live_mode_writes_and_removes_discovery_file`
  - `test_on_change_reports_connected_and_listening`

  In `test_headless.py`:
  - `test_headless_child_serves_requests`: start `sys.executable -I -m pymol3._bridge_headless` with `PYTHONPATH` from the test environment, read the stdout line, and connect
  - `test_headless_child_exits_when_parent_stdin_closes`: close stdin, `wait(timeout=10)`, return code 0
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Each accepted client gets a handler thread that reads frames sequentially and calls `executor.run(lambda: TOOLS[tool](cmd, args), timeout)`. An unknown tool gives `ok=False` with the error `"unknown tool <name>"`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bridge): add the bridge server and the headless PyMOL child`.

### Task 7: Live-mode GUI feature

**Files:**
- Create `modules/pymol3/_live.py`.
- Modify `modules/pymol3/app.py` (`FEATURE_MODULES` gains `"pymol3._live"`).
- Test: `tests/pymol3_live/test_live.py` (+ `conftest.py` reusing the window fixtures of `tests/pymol3_app/conftest.py`).

**Interfaces:**
- Consumes: `BridgeServer` (Task 6), and `Feature.menus` and the `tick` phase (Task 1).
- Produces: `FEATURE_NAME = "mcp_live"`, settings key `SETTINGS_KEY = "mcp/live"` (bool, default False) in `pymol3.app`'s `QSettings`, and object names:
  - `pymol3_mcp_live_action`: checkable **Plugin → Allow Claude to control PyMOL+**
  - `pymol3_mcp_install_action`: **Plugin → Install `pymol-mcp` command**, wired in Task 11
  - `pymol3_mcp_status`: a status bar widget with a "Claude connected" label and a "Disconnect" button, visible only while connected

  The menus go to `menudict.get("PluginQt", menudict["Plugin"])`, once. `menus` removes its old actions by object name first, so a rerun adds no duplicates.
- **Behaviour:**
  - Switching the toggle on starts `BridgeServer(cmd, mode="live", confirm=..., on_change=..., feedback="queue")` and stores the choice. `ready` starts the server if the stored value is True. Off stops it. The app's quit stops it, through `QApplication.aboutToQuit`.
  - `confirm` runs on the bridge's thread. It posts a `QMessageBox` to the GUI thread (with `QMetaObject.invokeMethod`, or a signal on a `QObject` living in the GUI thread). The message is "Claude wants to control PyMOL+.", with Allow and Deny buttons. It waits on a `threading.Event` for at most 60 s. Without an answer it closes the box and returns `None`.
  - `tick(window, feedback)` appends `executor.pending_panel_lines()` and the finished request's lines to `window.browser`, the way `update_feedback` does: `colorprinting.text2html`, then scroll to the end. It adds each `run_pymol` line to `window.history` with `doTypedCommand`'s de-duplication rule.

- [ ] **Step 1: Write failing tests** with a fake `BridgeServer` class patched in:
  - `test_menu_entries_added_in_new_style`
  - `test_menus_rerun_adds_no_duplicates`
  - `test_toggle_starts_and_stops_bridge_and_is_remembered`
  - `test_ready_starts_bridge_when_remembered_on`
  - `test_status_widget_visible_only_while_connected`
  - `test_disconnect_button_calls_disconnect`
  - `test_confirm_allow`, which presses Allow through `QTimer.singleShot`
  - `test_confirm_times_out_returns_none`, with the timeout patched to 0.2
  - `test_tick_writes_bridge_lines_to_panel`
  - `test_tick_adds_commands_to_history`
  - `test_classic_style_adds_nothing`
- [ ] **Step 2: Run** `bazel test //tests:tests --test_arg=tests/pymol3_live`. Expected: FAIL.
- [ ] **Step 3: Implement.** Importing the module creates no widget and imports no Qt; Qt is imported inside the callbacks, as in `_plugins/__init__.py`.
- [ ] **Step 4: Run.** Expected: PASS. Also run `bazel test //tests:tests` in full.
- [ ] **Step 5: Commit** `feat(live): add live mode to PyMOL+ with confirmation and connection status`.

### Task 8: The `mcp` dependency, the wheel's `[mcp]` extra and its console script

**Files:**
- Modify: `pyproject.toml`, `tools/bazel/pyproject.bzl`, `tools/bazel/pyproject_repo.bzl`, `tools/bazel/wheel/BUILD.bazel`
- Modify: `tools/bazel/requirements.in` and `_lock.txt`, `distribution/requirements.in` and `_lock.txt`, `distribution/bundle/BUILD.bazel` (`distributions`), `tests/BUILD.bazel` (deps `@pymol_pip//mcp`), `modules/pymol3/BUILD.bazel` (none: `mcp` stays optional at import)
- Test: `tools/bazel/tests/` (the existing `pyproject_metadata_test`), extended

**Interfaces:**
- Produces: `[project.optional-dependencies] mcp = ["mcp==2.3.0"]` and `[project.scripts] pymol-mcp = "pymol3.mcp:main"` in `pyproject.toml`. `metadata.bzl` gains `EXTRAS = {"mcp": [...]}` and `ENTRY_POINTS = {"console_scripts": ["pymol-mcp = pymol3.mcp:main"]}`, passed to each `py_wheel` as `extra_requires` and `entry_points`.

- [ ] **Step 1: Extend the parser's tests** so that `pyproject_metadata_test` compares `EXTRAS` and `ENTRY_POINTS` against `tomllib`. Run `bazel test //tools/bazel/tests/...`. Expected: FAIL.
- [ ] **Step 2: Implement** table parsing for `[project.optional-dependencies]` (string lists) and `[project.scripts]` (strings) in `pyproject.bzl`. Render them in `pyproject_repo.bzl` and wire them in `wheel/BUILD.bazel`.
- [ ] **Step 3: Lock.** Add `mcp==2.3.0` to both `requirements.in` files, with a comment line saying why. Run `bazel run //tools/bazel:requirements.update` and `bazel run //distribution:requirements.update`. Check that every newly locked version is at least 14 days old. If one is not, pin the previous release in the `.in` file with a dated comment.
- [ ] **Step 4: Add every newly locked distribution** to the bundle's `distributions` list. Build `bazel build //distribution/bundle`. It must succeed: the bundle fails on a distribution without a licence text.
- [ ] **Step 5: Verify:**
  - `bazel test //tools/bazel/tests/... //distribution/bundle/...` passes.
  - `bazel build //tools/bazel/wheel:wheel` succeeds.
  - `unzip -p bazel-bin/tools/bazel/wheel/*.whl '*/METADATA' | grep 'Provides-Extra: mcp'` and the `entry_points.txt` line are present.
- [ ] **Step 6: Commit** `build: add the mcp extra and pymol-mcp console script, and bundle mcp in the app`.

### Task 9: MCP server: client, session and tools

**Files:**
- Create `modules/pymol3/_mcp_client.py`, `modules/pymol3/_mcp_session.py` and `modules/pymol3/mcp.py`.
- Test: `tests/pymol3_mcp/test_session.py` and `tests/pymol3_mcp/test_stdio.py` (needs `@pymol_pip//mcp`, and skips with a clear reason only outside Bazel when `mcp` is missing).

**Interfaces:**
- `_mcp_client.BridgeClient`, constructed as `BridgeClient(info: InstanceInfo)`:
  - `connect() -> None` raises `BridgeUnavailable(message)` with the server's error message (`busy`, `denied`, `no_answer`, `protocol_mismatch`).
  - `call(tool: str, args: Mapping[str, object], timeout: float) -> Outcome`
  - `close() -> None`
- `_mcp_session.Session` holds one mode for the session:
  - `ensure() -> BridgeClient` is the first-call choice. With `PYMOL_MCP_MODE=headless`, or after `connect(mode="headless")`, it starts the child. Otherwise it takes the newest entry of `list_instances()`, and the child if there is none.
  - `connect(mode: "auto"|"live"|"headless" = "auto", instance: int | None = None) -> str`
  - `instances() -> list[InstanceInfo]`
  - `close() -> None` stops the child: it closes its stdin, waits 5 s, then calls `kill()`.
  - After a live instance was used, a lost connection raises `BridgeUnavailable("The live PyMOL+ closed or live mode was switched off; call connect to choose again")`. It never falls back silently.
  - The child is started as `[sys.executable, "-I", "-m", "pymol3._bridge_headless"]`, with `stdin=PIPE`, `stdout=PIPE` and `stderr` passed through.
- `mcp.py`: `SERVER = mcpserver.MCPServer("pymol-plus")` with one tool per `TOOLS` entry plus `connect` and `list_instances`. Each tool takes the Task 5 arguments plus `timeout: float = 120.0`.
  - Every text result ends with `"[answered by: live PyMOL+ (pid N)]"` or `"[answered by: headless PyMOL]"`.
  - `render_image` returns `mcpserver.Image(data=png, format="png")` plus that text.
  - Errors and timeouts are tool errors (`isError`) with the message.
  - `main() -> None` runs `SERVER.run()` over stdio and calls `Session.close()` in a `finally`.

- [ ] **Step 1: Write failing tests:**
  - `test_session_prefers_newest_live_instance`, with two fake bridges and discovery override
  - `test_session_falls_back_to_headless`
  - `test_session_reports_lost_live_without_fallback`
  - `test_connect_switches_mode`
  - `test_session_end_stops_child`: the child pid is gone within 10 s after `close()`
  - `test_stdio_tools_headless`, which spawns `python -m pymol3.mcp` through `mcp.client.stdio` and calls these tools:
    - `run_pymol("fragment ala")`
    - `list_objects`, which holds `ala`
    - `render_image`, which returns image content
    - `measure`
  - `test_stdio_tool_error_is_reported`
  - `test_stdio_result_names_pymol`
- [ ] **Step 2: Run** `bazel test //tests:tests --test_arg=tests/pymol3_mcp`. Expected: FAIL.
- [ ] **Step 3: Implement.** Confirm the `MCPServer` tool-decorator and stdio-run API against the installed 2.3.0 source before writing the code.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(mcp): add the pymol-mcp stdio server with live and headless sessions`.

### Task 10: `pymol-mcp` console launcher in the app

**Files:**
- Modify: `distribution/launcher/launcher.c`, `distribution/launcher/BUILD.bazel`, `distribution/launcher/launcher_test.py`, `distribution/bundle/BUILD.bazel` and `app_bundle.bzl` (if the launcher list is fixed there), `distribution/linux/BUILD.bazel`
- Test: `distribution/launcher/launcher_test.py`, `distribution/tests/smoke_test.py`

**Interfaces:**
- Produces: the same `launcher.c` built with these compile-time defines:
  - `LAUNCHER_MODULE`: default `"pymol.startup_wrapper"`, `"pymol3.mcp"` for the new target
  - `LAUNCHER_CONSOLE`: Windows only; starts `python.exe` instead of `pythonw.exe`, and links `/SUBSYSTEM:CONSOLE`
  - `LAUNCHER_IN_BIN`: the root is the parent of the launcher's folder

  On Linux the console variant runs `-m pymol3.mcp` directly, without `pymol_app_start`; the MCP process never imports `_cmd`. The new target is `cc_binary(name = "pymol-mcp", ...)`.
- The bundle places it at `<root>/bin/pymol-mcp[.exe]` (macOS: `Contents/Resources/bin/pymol-mcp`). The .deb/.rpm add `usr/bin/pymol-mcp` → `/opt/.../bin/pymol-mcp`, beside the existing `usr/bin` link.

- [ ] **Step 1: Write failing tests** in `launcher_test.py`: the `pymol-mcp` variant runs the fake Python with `-I -m pymol3.mcp` and its arguments unchanged, and finds the runtime from `bin/`. In `smoke_test.py`, start `<root>/bin/pymol-mcp`, send an MCP `initialize` request on stdin, and assert a JSON-RPC result names `pymol-plus`.
- [ ] **Step 2: Run** `bazel test //distribution/launcher/... `. Expected: FAIL.
- [ ] **Step 3: Implement** the defines and targets. Each `#ifdef` gets a Javadoc-style comment in the file's existing style.
- [ ] **Step 4: Run** `bazel test //distribution/...`. Expected: PASS, the moved-copy smoke test included.
- [ ] **Step 5: Commit** `feat(app): ship a pymol-mcp console launcher in the app`.

### Task 11: Plugin → Install `pymol-mcp` command

**Files:** Create `modules/pymol3/_mcp_install.py`. Modify `modules/pymol3/_live.py` (wire `pymol3_mcp_install_action`). Test: `tests/pymol3_live/test_install.py`.

**Interfaces:**
- Produces: `launcher_path() -> pathlib.Path | None`: `PYMOL_APP_ROOT/bin/pymol-mcp[.exe]` if it exists, else `shutil.which("pymol-mcp")` for pip installs.
- `install(target_home: pathlib.Path | None = None) -> InstallResult`, where `InstallResult` has `command: pathlib.Path`, `on_path: bool` and `message: str`:
  - macOS and Linux: a symlink `~/.local/bin/pymol-mcp` → the launcher, replacing an older link to another PyMOL+.
  - Windows: append `<root>\bin` to `HKCU\Environment\Path` with `winreg` (as `REG_EXPAND_SZ`, without duplicates), then broadcast `WM_SETTINGCHANGE` with `SendMessageTimeoutW`.
  - `on_path` says whether the folder is on the `PATH` the app was started with.
- `claude_desktop_config(command: pathlib.Path) -> str`: a JSON snippet `{"mcpServers": {"pymol-plus": {"command": "<absolute path>"}}}`.
- The menu action shows a dialog with the result and a "Copy Claude Desktop configuration" button. On macOS the dialog explains that Claude Desktop does not read `~/.local/bin` and needs the copied configuration.

- [ ] **Step 1: Write failing tests:**
  - `test_install_links_into_local_bin` (POSIX, `tmp_path` as home)
  - `test_install_replaces_stale_link`
  - `test_install_windows_path_no_duplicate`, with a fake `winreg` module injected
  - `test_desktop_config_uses_absolute_path`
  - `test_install_action_shows_result`
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(live): install the pymol-mcp command on the user's PATH from the Plugin menu`.

### Task 12: Claude Code plugin and marketplace

**Files:**
- Create:
  - `.claude-plugin/marketplace.json`
  - `integrations/claude-code/.claude-plugin/plugin.json`
  - `integrations/claude-code/.mcp.json`
  - `integrations/claude-code/skills/pymol-commands/SKILL.md` and its generated `reference.md`
  - `integrations/claude-code/skills/pymol-scripting/SKILL.md`
  - `integrations/claude-code/skills/pymol-recipes/SKILL.md`
  - `integrations/claude-code/BUILD.bazel`
  - `integrations/claude-code/generate_reference.py`
  - `integrations/claude-code/plugin_test.py`

**Interfaces:**
- `marketplace.json` names the marketplace `pymol-plus` and lists plugin `pymol-plus` with `source: "./integrations/claude-code"`. The install commands are `claude plugin marketplace add open-protein-platform/pymol-plus` and `claude plugin install pymol-plus@pymol-plus`.
- `.mcp.json`: `{"mcpServers": {"pymol-plus": {"command": "pymol-mcp"}}}`. The plugin version equals `distribution/pyproject.toml`'s app version, and the test checks this.
- `reference.md` is generated by `generate_reference.py` from `pymol.cmd.keyword` and each command's docstring. A `py_test` diff test fails when the checked-in file is stale, and its message names the `bazel run` target that regenerates it.
- The skills:
  - `pymol-scripting` covers command language vs. Python API, `cmd.extend`, plugins with `__init_plugin__`, `pymol3` (`pymol3.app.Feature`, `pymol3.ui`), and `python -I -m pymol -cq` for scripts.
  - `pymol-recipes` covers publication figures (`ray_trace_mode`, `png dpi`), binding pocket, contacts, alignment, and batch analysis over many files, all through the MCP tools.
  - Each `SKILL.md` has `name` and `description` frontmatter.

- [ ] **Step 1: Write failing `plugin_test.py`:**
  - `test_marketplace_points_at_plugin`
  - `test_plugin_version_matches_app`
  - `test_mcp_json_runs_pymol_mcp`
  - `test_every_skill_has_frontmatter`
  - `test_reference_up_to_date`
- [ ] **Step 2: Run** `bazel test //integrations/claude-code:all`. Expected: FAIL.
- [ ] **Step 3: Write** the files and the generator, then run the generator.
- [ ] **Step 4: Run.** Expected: PASS. If the `claude` CLI is available, also run `claude plugin validate integrations/claude-code`.
- [ ] **Step 5: Commit** `feat(plugin): add the pymol-plus Claude Code plugin with PyMOL skills`.

### Task 13: Website page and README

**Files:** Create `distribution/docs/website/docs/claude.md`. Modify `distribution/docs/website/mkdocs.yml` (nav) and `README.md` (one paragraph on `[mcp]`).

- [ ] **Step 1: Write the page:**
  - live mode: menu, Allow, status, Disconnect
  - Install `pymol-mcp` command, per OS, and the Claude Desktop snippet
  - the plugin install commands
  - headless use
  - the tools
  - safety: local only, token, confirmation, everything allowed
- [ ] **Step 2: Verify** that `bazel build //distribution/docs/...` (or `mkdocs build --strict` in the website's requirements environment, whichever `docs.yaml` runs) passes.
- [ ] **Step 3: Commit** `docs: explain using PyMOL+ with Claude`.

### Task 14: Live mode in PyMOL+'s modern style

Added 2026-12-09 at the developer's request: every window and widget live mode shows looks like the Plugin Manager's and the Scenes Panel's, in dark and light, and follows the system's colour scheme while it is open.

**Files:**
- Create `modules/pymol3/_live_dialogs.py`.
- Modify `modules/pymol3/_live_status_panel.py`, `modules/pymol3/_live_manager.py`, `modules/pymol3/_theme.py`.
- Test: `tests/pymol3_live/test_live_dialogs.py` (new), `tests/pymol3_live/test_live.py`, `tests/pymol3_live/test_install.py`.

**Interfaces:**
- Consumes: `_theme.palette_for`, `detect_color_scheme`, `connect_scheme_changed`; `_icons.make_icon` with `draw_warning` and `draw_download`; `_plugins._widgets._ModernToolTip` and `_ModernToolTipFilter`.
- Produces:
  - `_theme.build_live_mode_stylesheet(palette: ThemePalette) -> str`, scoped to `#pymol3_mcp_question`, `#pymol3_mcp_install_result`, `#pymol3_mcp_message` and `#pymol3_mcp_status`.
  - `_live_dialogs.LiveQuestionDialog(client, timeout, parent=None, scheme=None)`. Its object name is `pymol3_mcp_question`. It has `lbl_heading` "Claude wants to control PyMOL+.", `lbl_message`, `btn_deny` (default; rejects) and `btn_allow` (primary; accepts).
  - `_live_dialogs.InstallResultDialog(message, parent=None, scheme=None)`. Its object name is `pymol3_mcp_install_result`. It has `lbl_heading` "The pymol-mcp command is installed.", `lbl_message` in a card, `btn_copy` (`COPY_CONFIG_TEXT`), `btn_close` (primary, default), the signal `copy_requested`, and `show_copied()`, which says "Copied" on `btn_copy` for 2 s.
  - `_live_dialogs.LiveMessageDialog(heading, message, parent=None, scheme=None)`. Its object name is `pymol3_mcp_message`, with a warning icon and `btn_close`. It replaces both `QMessageBox.warning` calls.
  - `LiveStatusPanel.apply_theme(scheme)`: a status dot and an accent "Claude connected" badge (`lbl_state`) with a compact `btn_disconnect`.
  - Every one of these has `apply_theme(scheme: str) -> None`. `LiveModeManager` applies the OS scheme to the panel and to every open live dialog when it changes.

- [ ] **Step 1: Write failing tests:**
  - `test_live_stylesheet_dark_and_light`: each palette's `surface_panel` and `accent` are in the sheet, and every selector is scoped to one of the four roots.
  - `test_question_dialog_buttons_and_theme`: Deny is the default button, Allow has `variant` `primary`, and `apply_theme` switches the sheet between the dark and the light palette.
  - `test_install_result_dialog_copy_and_copied`: clicking `btn_copy` emits `copy_requested`, and `show_copied()` changes its text, then restores it.
  - `test_message_dialog_shows_heading_and_message`.
  - `test_status_panel_theme`: the panel's sheet carries the palette's accent.
  - `test_live.py`: the question tests use `btn_allow`/`btn_deny` on the `QDialog`; `test_scheme_change_restyles_status_and_question` calls the manager's scheme handler.
  - `test_install.py`: the result is an `InstallResultDialog`, and the copy sets the clipboard and shows "Copied"; `test_install_failure_shows_message` covers the failure.
- [ ] **Step 2: Run** `bazel test //tests:tests --test_arg=tests/pymol3_live`. Expected: FAIL.
- [ ] **Step 3: Implement** in the `opp-gui:qt-style` layout (folds, `btn_`/`lbl_`/`frame_` prefixes, `_connect_all_signals`, `__slot_` handlers), with every colour from the palette.
- [ ] **Step 4: Run** the live tests, then `bazel test //tests:tests`, and `python3 .opp/style/check.py --base origin/production`. Expected: PASS and no findings.
- [ ] **Step 5: Commit** `feat(live): show live mode's dialogs and status in PyMOL+'s modern style`.

## Scope

modules/pymol3/**
tests/pymol3_*/**
tests/BUILD.bazel
distribution/edited/pmg_qt/pymol_qt_gui.py
distribution/requirements.in
distribution/requirements_lock.txt
distribution/bundle/**
distribution/launcher/**
distribution/linux/**
distribution/macos/**
distribution/windows/**
distribution/tests/**
distribution/docs/website/**
tools/bazel/**
pyproject.toml
README.md
integrations/claude-code/**
.claude-plugin/**
.opp/plans/mcp-server.md
.opp/plans/features/mcp-server.md

## Done

The `mcp-server` pull request into `production` is open with the review answered, and `bazel test //...` is green. With it, Claude Code with the plugin drives an open PyMOL+, runs a headless analysis, and writes a working PyMOL script with the skills.

## Non-goals

- Changing or securing PyMOL's XML-RPC (`rpc.py`) and HTTP (`pymolhttpd.py`) servers.
- Remote access from other machines.
- Several Claude clients controlling one PyMOL+ at once.
- Restricting which commands Claude may run.
- Live mode in the classic GUI style.
- A Claude chat inside PyMOL+.
- Unix domain sockets. The bridge uses loopback TCP with a token on every OS.

## Acceptance criteria

- With the New GUI and live mode on, Claude Code with the plugin loads a structure, colours a selection and renders an image of the open PyMOL+, and the user sees each command in the output panel and the command history.
- Without a live PyMOL+, the same tools run in a headless PyMOL, which exits when the MCP session ends.
- `run_pymol` and `run_python` run anything, Python and shell included, and return output and errors. Every result names the PyMOL that answered.
- The bridge binds only `127.0.0.1` and refuses connections without the right token. Live mode is off until switched on. Each new connection is confirmed in the app and refused after 60 seconds without an answer. The status bar shows when Claude is connected, and Disconnect drops it.
- Timeouts end Python loops, sleeps and ray tracing, and report them.
- Plugin → Install `pymol-mcp` command makes `pymol-mcp` runnable from a new terminal on Windows, macOS and Linux, and offers the Claude Desktop configuration with the absolute path. `pip install "pymol-open-source-whl[mcp]"` gives the same command.
- The plugin installs from this repository's marketplace and its skills are available in Claude Code.
- No upstream file changes. `bazel test //...` and `bazel test //distribution/...` pass.

## Verification

- `bazel test //tests/... //tools/bazel/tests/... //integrations/claude-code/...` passes. It covers the protocol, discovery, executor, tools, server, headless child, live feature, install and MCP stdio tests in both modes.
- `bazel test //distribution/...` passes, including the launcher test and the app smoke test that starts `bin/pymol-mcp`.
- `bazel run //distribution:checks` and `python3 .opp/style/check.py --committed` report no findings.
- By hand on Linux, and on Windows and macOS through the owners: Claude Code with the plugin against the app, live and headless.
