# Authors: Hannah Kullik, Martin Urban
"""Smoke test for the PyMOL-Open-Source application.

Run it with the app's launcher, use tests/run_smoke_test.sh:
  headless:          tests/run_smoke_test.sh <executable>
  with the Qt GUI:   tests/run_smoke_test.sh --gui <executable>   (needs a display, e.g. Xvfb)

With PYMOL_SMOKE_TEST_ONLINE=1 it also downloads a structure from the PDB (HTTPS).
Note: the certificate check fails if only SSL_CERT_DIR is set (lazily loaded).

Prints "SMOKE TEST OK" on success, otherwise exits with status 1.
"""
import ctypes
import faulthandler
import importlib
import json
import os
import pathlib
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request


# On a crash (e.g. in the OpenGL driver) print the Python stacks of all threads.
# Enable it before importing PyMOL, which replaces sys.stderr with an object without fileno().
try:
  faulthandler.enable(file=sys.__stderr__)
except (AttributeError, ValueError, OSError):
  pass  # no usable stderr (e.g. a GUI executable without console)

import pymol
from pymol import cmd


def check_bundled_modules_and_data() -> None:
  """Verifies dynamically loaded Python modules and bundled data files."""
  import ssl  # noqa: F401
  import uuid  # noqa: F401

  import Bio  # noqa: F401  (used by pymol.seqalign)
  import pip
  import pymol.parser
  import pymol.povray
  import pymol.vfont
  import pymol.wizard.mutagenesis  # noqa: F401
  import pymol3._plugins.catalog

  assert pip.__file__, "bundled pip missing"
  tmp_catalog_file = pymol3._plugins.catalog.find_bundled_catalog()
  assert tmp_catalog_file is not None and tmp_catalog_file.is_file(), (
    "bundled catalog.json missing"
  )

  for tmp_path in ("data/startup", "data/pymol/splash.png", "data/pymol/icons/alt_logo.png"):
    tmp_full_path = os.path.join(os.environ["PYMOL_PATH"], tmp_path)
    assert os.path.exists(tmp_full_path), f"missing {tmp_full_path}"


def check_licenses() -> None:
  """The license texts must be shipped with the app.

  The Bazel-built app keeps them in the folder its launcher sets as
  PYMOL_APP_ROOT; the cx_Freeze app next to the executable (macOS: in
  Resources).
  """
  tmp_app_root = os.environ.get("PYMOL_APP_ROOT")
  tmp_exe_dir = pathlib.Path(os.path.realpath(sys.executable)).parent
  if tmp_app_root:
    tmp_candidates = (pathlib.Path(tmp_app_root) / "licenses",)
  else:
    tmp_candidates = (
      tmp_exe_dir / "licenses",
      tmp_exe_dir.parent / "Resources" / "licenses",
    )
  tmp_licenses_dir = next(
    (tmp_dir for tmp_dir in tmp_candidates if tmp_dir.is_dir()), None
  )
  tmp_where = tmp_candidates[0].parent
  assert tmp_licenses_dir is not None, f"licenses folder missing in {tmp_where}"
  for tmp_name in ("README.txt", "THIRD-PARTY-NOTICES.txt", "pymol-open-source-whl/LICENSE",
                   "LGPL-3.0.txt", "PySide6_Essentials/LGPL-3.0.txt", "Python/LICENSE.txt"):
    tmp_text = tmp_licenses_dir / tmp_name
    assert tmp_text.is_file(), f"license file missing: {tmp_name}"
  assert (tmp_licenses_dir / "pip").is_dir(), "license folder for pip missing"
  if tmp_app_root:
    tmp_ffmpeg_licenses = [
      "ffmpeg/LICENSE.ffmpeg-LGPLv2.1.txt",
      "ffmpeg/LICENSE.libvpx.txt",
    ]
    if sys.platform in ("win32", "linux"):
      tmp_ffmpeg_licenses.append("ffmpeg/LICENSE.openh264-headers.txt")
    for tmp_name in tmp_ffmpeg_licenses:
      tmp_text = tmp_licenses_dir / tmp_name
      assert tmp_text.is_file(), f"license file missing: {tmp_name}"
    assert list((tmp_licenses_dir / "ffmpeg").glob("configure-*.txt")), (
      "ffmpeg configure line missing in licenses/ffmpeg/"
    )
  # The Windows app bundles the Microsoft C++ runtime with its license: the
  # Bazel-built app in licenses/, the cx_Freeze app in share/licenses/.
  if sys.platform == "win32":
    if tmp_app_root:
      tmp_vc_redist = tmp_licenses_dir / "vc_redist"
    else:
      tmp_vc_redist = tmp_exe_dir / "share" / "licenses" / "vc_redist"
    assert tmp_vc_redist.is_dir(), "license of the C++ runtime missing"


APP_USER_MODEL_ID = "io.github.kullik01.pymol-open-source"
"""The app's identity on the Windows taskbar, also its shortcuts'."""


def check_macos_bundle_executable() -> None:
  """Inside the macOS app the process is the bundle's own executable.

  The launcher runs Python in its own process there, so macOS shows the
  app with its name and icon; a process of runtime/bin/python3 would show
  as Python.
  """
  tmp_app_root = os.environ.get("PYMOL_APP_ROOT", "")
  tmp_in_bundle = tmp_app_root.endswith("/Contents/Resources")
  if sys.platform != "darwin" or not tmp_in_bundle:
    return
  tmp_executable = os.path.realpath(sys.executable)
  assert tmp_executable.endswith("/Contents/MacOS/PyMOL-Open-Source"), (
    f"the process runs {tmp_executable}"
  )


def check_macos_python_settings() -> None:
  """The macOS launcher runs Python in UTF-8 mode, bytecode outside the app.

  The app starts from the Finder without LANG, where Python would otherwise
  read files as ASCII; bytecode written into the signed app would break its
  signature.
  """
  if sys.platform != "darwin" or not os.environ.get("PYMOL_APP_ROOT"):
    return
  assert sys.flags.utf8_mode == 1, "Python runs without UTF-8 mode"
  tmp_prefix = sys.pycache_prefix or ""
  assert tmp_prefix.endswith("/Library/Caches/PyMOL-Open-Source/pycache"), (
    f"bytecode goes to {tmp_prefix!r}"
  )


def check_linux_settings() -> None:
  """On Linux bytecode goes to the user's cache, OpenMP comes from the app.

  The packages install into /opt, where users cannot write bytecode, and a
  minimal system has no libgomp, which _cmd needs.
  """
  tmp_app_root = os.environ.get("PYMOL_APP_ROOT")
  if not sys.platform.startswith("linux") or not tmp_app_root:
    return
  tmp_prefix = sys.pycache_prefix or ""
  assert tmp_prefix.endswith("/PyMOL-Open-Source/pycache"), (
    f"bytecode goes to {tmp_prefix!r}"
  )
  with open("/proc/self/maps", encoding="utf-8") as tmp_maps:
    tmp_gomp = {
      tmp_line.split()[-1]
      for tmp_line in tmp_maps
      if tmp_line.rstrip().endswith("/libgomp.so.1")
    }
  tmp_root = os.path.realpath(tmp_app_root)
  assert tmp_gomp and all(
    os.path.realpath(tmp_path).startswith(tmp_root) for tmp_path in tmp_gomp
  ), f"libgomp loaded from {tmp_gomp}"


def check_app_user_model_id() -> None:
  """The Windows process carries the app's AppUserModelID.

  The window belongs to pythonw.exe; without the ID the taskbar shows
  Python's icon in a group of its own instead of the pinned shortcut's.
  """
  if sys.platform != "win32":
    return
  tmp_id = ctypes.c_wchar_p()
  tmp_result = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(
    ctypes.byref(tmp_id)
  )
  assert tmp_result == 0, f"no AppUserModelID set (HRESULT {tmp_result:#x})"
  tmp_value = tmp_id.value
  ctypes.windll.ole32.CoTaskMemFree(tmp_id)
  assert tmp_value == APP_USER_MODEL_ID, f"AppUserModelID is {tmp_value}"


def check_certificates() -> None:
  """HTTPS needs CA certificates: on Windows from the Windows store, otherwise from the file
  that startup_wrapper.py sets as SSL_CERT_FILE."""
  tmp_count = ssl.create_default_context().cert_store_stats()["x509_ca"]
  assert tmp_count > 0, f"no CA certificates loaded (SSL_CERT_FILE={os.environ.get('SSL_CERT_FILE')})"


def check_online(a_tmp_dir: str) -> bool:
  """Downloads a structure from the PDB. Returns False if the online check is switched off."""
  if os.environ.get("PYMOL_SMOKE_TEST_ONLINE") != "1":
    return False
  # cmd.fetch reports every error the same way, so check the HTTPS connection first:
  # a certificate error fails at once, network problems get retried
  for tmp_attempt in range(1, 4):
    try:
      with urllib.request.urlopen("https://files.rcsb.org/header/1UBQ.cif", timeout=30) as tmp_response:
        tmp_response.read(64)
      break
    except OSError as tmp_error:
      # URLError wraps the cause in "reason"; timeouts and resets while
      # reading arrive unwrapped
      tmp_reason = getattr(tmp_error, "reason", tmp_error)
      if isinstance(tmp_reason, ssl.SSLCertVerificationError) or tmp_attempt == 3:
        raise
      time.sleep(10)
  cmd.fetch("1ubq", path=a_tmp_dir, type="cif", quiet=1)
  assert cmd.count_atoms("1ubq") > 0, "fetch 1ubq loaded no atoms"
  return True


def check_commands(a_tmp_dir: str) -> None:
  cmd.fragment("ala")
  assert cmd.count_atoms() == 10, cmd.count_atoms()
  cmd.wizard("mutagenesis")
  cmd.set_wizard()
  tmp_png = os.path.join(a_tmp_dir, "ray.png")
  cmd.png(tmp_png, width=200, height=150, ray=1)
  assert os.path.getsize(tmp_png) > 1000, "ray-traced image is empty"


def _mcp_request(
  process: subprocess.Popen, message: dict[str, object]
) -> dict[str, object] | None:
  """Sends one JSON-RPC message to pymol-mcp; reads the answer to a request.

  Args:
    process: The running pymol-mcp, with pipes for stdin and stdout.
    message: The message; one without an id is a notification.

  Returns:
    The answer, or None for a notification.
  """
  process.stdin.write(json.dumps(message) + "\n")
  process.stdin.flush()
  if "id" not in message:
    return None
  return json.loads(process.stdout.readline())


def check_mcp_launcher(a_tmp_dir: str) -> None:
  """The app's pymol-mcp answers MCP and runs a tool in a headless PyMOL.

  Only the Bazel-built app has it, in bin/ under the folder its launcher
  sets as PYMOL_APP_ROOT. The tool call starts the headless child through
  the runtime's own Python, which the launcher gives pymol-mcp.

  Args:
    a_tmp_dir: A folder for pymol-mcp's discovery files.
  """
  tmp_app_root = os.environ.get("PYMOL_APP_ROOT")
  if not tmp_app_root:
    return
  tmp_name = "pymol-mcp.exe" if sys.platform == "win32" else "pymol-mcp"
  tmp_launcher = pathlib.Path(tmp_app_root, "bin", tmp_name)
  assert tmp_launcher.is_file(), f"missing {tmp_launcher}"
  tmp_environment = dict(
    os.environ,
    PYMOL_MCP_MODE="headless",
    PYMOL_MCP_DISCOVERY_DIR=a_tmp_dir,
  )
  tmp_process = subprocess.Popen(
    [str(tmp_launcher)],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    env=tmp_environment,
    text=True,
    encoding="utf-8",
  )
  try:
    tmp_welcome = _mcp_request(tmp_process, {
      "jsonrpc": "2.0",
      "id": 1,
      "method": "initialize",
      "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "smoke-test", "version": "1"},
      },
    })
    tmp_server = tmp_welcome["result"]["serverInfo"]["name"]
    assert tmp_server == "pymol-plus", tmp_welcome
    _mcp_request(
      tmp_process, {"jsonrpc": "2.0", "method": "notifications/initialized"}
    )
    tmp_answer = _mcp_request(tmp_process, {
      "jsonrpc": "2.0",
      "id": 2,
      "method": "tools/call",
      "params": {"name": "run_python", "arguments": {"code": "6 * 7"}},
    })
    tmp_text = tmp_answer["result"]["content"][0]["text"]
    assert "42" in tmp_text, tmp_answer
    assert tmp_text.endswith("[answered by: headless PyMOL]"), tmp_answer
  finally:
    tmp_process.stdin.close()
    tmp_process.wait(timeout=60)


def _run_bundled_ffmpeg(
  a_ffmpeg_bin: str,
  a_frame_pattern: str,
  a_output_path: str,
  a_label: str,
  a_h264: object = None,
) -> None:
  """Encodes rendered frames with bundled ffmpeg and asserts non-empty output.

  Args:
    a_ffmpeg_bin: Path to the bundled ffmpeg executable.
    a_frame_pattern: Printf-style input PNG pattern.
    a_output_path: Destination movie file path.
    a_label: Short format label for failure messages.
    a_h264: Optional H.264 encoder selection from ``select_h264_encoder``.
  """
  tmp_pymol3_movie = importlib.import_module("pymol3.movie")
  if a_h264 is None:
    tmp_command, _ = tmp_pymol3_movie.build_ffmpeg_args(
      a_ffmpeg_bin, a_frame_pattern, a_output_path, 10.0, 80
    )
  else:
    tmp_command, _ = tmp_pymol3_movie.build_ffmpeg_args(
      a_ffmpeg_bin,
      a_frame_pattern,
      a_output_path,
      10.0,
      80,
      width=64,
      height=64,
      h264=a_h264,
    )
  tmp_result = subprocess.run(
    tmp_command, capture_output=True, text=True, check=False, timeout=60
  )
  assert tmp_result.returncode == 0, (
    f"bundled {a_label} failed: {tmp_result.stderr}"
  )
  assert os.path.getsize(a_output_path) > 200


def check_movie_export(a_tmp_dir: str) -> None:
  """Verifies bundled ffmpeg is on PATH and exports WebM (and native MP4).

  Args:
    a_tmp_dir: Temporary directory for test output artifacts.
  """
  tmp_app_root = os.environ.get("PYMOL_APP_ROOT")
  if not tmp_app_root:
    return
  tmp_bundled = os.environ.get("PYMOL_BUNDLED_FFMPEG")
  assert tmp_bundled and os.path.isfile(tmp_bundled), (
    f"PYMOL_BUNDLED_FFMPEG missing: {tmp_bundled!r}"
  )
  if sys.platform != "win32":
    assert os.access(tmp_bundled, os.X_OK), (
      f"bundled ffmpeg is not executable: {tmp_bundled}"
    )
  tmp_ffmpeg_dir = os.path.normcase(
    os.path.normpath(os.path.join(tmp_app_root, "ffmpeg"))
  )
  tmp_path_entries = [
    os.path.normcase(os.path.normpath(tmp_entry))
    for tmp_entry in os.environ.get("PATH", "").split(os.pathsep)
    if tmp_entry
  ]
  assert tmp_ffmpeg_dir in tmp_path_entries, (
    f"{tmp_ffmpeg_dir!r} missing from PATH"
  )
  assert shutil.which("ffmpeg", path=os.path.dirname(tmp_bundled)) is not None
  if not pymol.invocation.options.no_gui:
    return
  cmd.mset("1 x2")
  tmp_webm = os.path.join(a_tmp_dir, "smoke.webm")
  cmd.movie.produce(
    tmp_webm, mode="ray", width=160, height=120, encoder="ffmpeg", quiet=1
  )
  assert os.path.isfile(tmp_webm) and os.path.getsize(tmp_webm) > 200, (
    f"WebM smoke export failed: {tmp_webm}"
  )
  tmp_pymol3_movie = importlib.import_module("pymol3.movie")
  tmp_png_dir = os.path.join(a_tmp_dir, "bundled_frames")
  os.makedirs(tmp_png_dir, exist_ok=True)
  cmd.png(os.path.join(tmp_png_dir, "mov0001.png"), width=64, height=64, ray=1)
  cmd.png(os.path.join(tmp_png_dir, "mov0002.png"), width=64, height=64, ray=1)
  tmp_frame_pattern = os.path.join(tmp_png_dir, "mov%04d.png")
  _run_bundled_ffmpeg(
    tmp_bundled,
    tmp_frame_pattern,
    os.path.join(a_tmp_dir, "bundled_smoke.webm"),
    "WebM",
  )
  if sys.platform in ("darwin", "win32"):
    tmp_pymol_movie = importlib.import_module("pymol.movie")
    tmp_selection = tmp_pymol3_movie.select_h264_encoder(
      tmp_pymol_movie.find_exe("ffmpeg"), tmp_pymol3_movie.bundled_ffmpeg_path()
    )
    if sys.platform == "darwin":
      assert tmp_selection is not None, (
        "macOS VideoToolbox H.264 encoder unavailable"
      )
      tmp_bundled_selection = tmp_pymol3_movie.select_h264_encoder(
        None, tmp_bundled
      )
      assert tmp_bundled_selection is not None
      _run_bundled_ffmpeg(
        tmp_bundled,
        tmp_frame_pattern,
        os.path.join(a_tmp_dir, "bundled_smoke.mp4"),
        "MP4",
        tmp_bundled_selection,
      )
    if tmp_selection is not None:
      tmp_mp4 = os.path.join(a_tmp_dir, "smoke.mp4")
      cmd.movie.produce(
        tmp_mp4, mode="ray", width=160, height=120, encoder="ffmpeg", quiet=1
      )
      assert os.path.isfile(tmp_mp4) and os.path.getsize(tmp_mp4) > 200, (
        f"MP4 smoke export failed: {tmp_mp4}"
      )


def check_gui(a_tmp_dir: str) -> str:
  """Checks the Qt GUI and OpenGL rendering.

  Args:
    a_tmp_dir: Temporary directory for test output artifacts.

  Returns:
    A description of the active GUI or headless mode.
  """
  if pymol.invocation.options.no_gui:
    return "headless"
  from pymol import Qt
  from pymol.Qt import utils
  tmp_app = Qt.QtWidgets.QApplication.instance()
  assert tmp_app is not None, "Qt GUI is not running"
  assert not tmp_app.windowIcon().isNull(), "window icon is missing"
  tmp_png = os.path.join(a_tmp_dir, "opengl.png")
  cmd.png(tmp_png, width=200, height=150, ray=0)
  assert os.path.getsize(tmp_png) > 1000, "OpenGL rendered image is empty"
  # PyMOL's dialogs are .ui forms, loaded like in pmg_qt/pymol_qt_gui.py
  import pmg_qt.pymol_qt_gui
  tmp_form = os.path.join(os.path.dirname(pmg_qt.pymol_qt_gui.__file__), "forms", "fetch.ui")
  tmp_widget = Qt.QtWidgets.QWidget()
  assert utils.loadUi(tmp_form, tmp_widget) is not None, "loading a .ui form failed"
  return f"GUI, {Qt.PYQT_NAME}, Qt platform {tmp_app.platformName()}"


try:
  check_bundled_modules_and_data()
  check_licenses()
  check_app_user_model_id()
  check_macos_bundle_executable()
  check_macos_python_settings()
  check_linux_settings()
  check_certificates()
  with tempfile.TemporaryDirectory() as tmp_dir:
    check_commands(tmp_dir)
    check_movie_export(tmp_dir)
    check_mcp_launcher(tmp_dir)
    tmp_mode = check_gui(tmp_dir)
    if check_online(tmp_dir):
      tmp_mode += ", online"
except Exception:  # noqa: BLE001  (every failure must print the FAILED marker)
  traceback.print_exc()
  print("SMOKE TEST FAILED", flush=True)
  cmd.quit(1)
else:
  print(
    f"SMOKE TEST OK ({tmp_mode}, PyMOL {cmd.get_version()[0]}, Python {sys.version.split()[0]})",
    flush=True,
  )
  cmd.quit(0)
