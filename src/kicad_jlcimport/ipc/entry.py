"""Open the JLCImport dialog from an IPC plugin process.

Called by ``ipc_entry.py`` once KiCad has started this process with
``KICAD_API_SOCKET``/``KICAD_API_TOKEN`` in the environment.  Everything that
talks to KiCad goes through the IPC API here; the dialog itself is the same
one the SWIG plugin shows.
"""

import hashlib
import os
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Optional

LOG_NAME = "jlcimport-ipc.log"

NO_PROJECT = (
    "No project is open.\n\n"
    "JLCImport imports parts into the open project's libraries, so open a board "
    "or a schematic first."
)
ALREADY_OPEN = "JLCImport is already open for this project.\n\nLook for its window; it may be behind KiCad's."


def log_path() -> Path:
    """Where this process keeps its output; KiCad only shows it after exit."""
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(base) / "kicad-jlcimport" / LOG_NAME


def redirect_output(path: Path) -> None:
    """Send stdout/stderr to *path*, down to the file descriptors.

    KiCad reads a plugin's output only once it exits and shows it as a warning
    in the editor; a plugin that keeps writing blocks when that pipe fills, and
    harmless noise (a Python warning, a GTK message) then looks like an error.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.flush()
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    except OSError:
        return  # a read-only home is not worth failing the plugin over

    try:
        os.dup2(fd, 1)
        os.dup2(fd, 2)
    finally:
        os.close(fd)

    sys.stdout = open(1, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False)
    sys.stderr = open(2, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False)


def show_error(message: str, log: Optional[Path] = None) -> None:
    """Tell the user something went wrong, without a traceback in the dialog."""
    if log is not None:
        message = f"{message}\n\nLog: {log}"
    try:
        import wx

        wx.MessageBox(message, "JLCImport", wx.OK | wx.ICON_ERROR)
    except Exception:
        print(f"JLCImport: {message}", file=sys.stderr)


def single_instance(project_dir: str):
    """A lock saying whether JLCImport is already open for *project_dir*.

    Each press of the toolbar button starts a new process; two of them would
    edit the same library files side by side.  Keep the object alive while
    the dialog is up.
    """
    import wx

    try:
        key = hashlib.sha1(str(project_dir).encode("utf-8")).hexdigest()[:16]
        return wx.SingleInstanceChecker(f"jlcimport-{wx.GetUserId()}-{key}", tempfile.gettempdir())
    except Exception:
        return None


def open_dialog(board, kicad_version: int, project_dir: Optional[str] = None) -> int:
    """Show the dialog and return once it is closed.

    *board* is the board open in the PCB editor, or None when JLCImport was
    started from the schematic editor; the dialog then works on *project_dir*
    alone (import only, no production files).
    """

    from ..dialog import JLCImportDialog
    from ..production_board import board_path

    if project_dir is None:
        path = board_path(board) or ""
        project_dir = os.path.dirname(path) if path else ""

    instance = single_instance(project_dir or "no-project")
    if instance is not None and instance.IsAnotherRunning():
        show_error(ALREADY_OPEN)
        return 0

    dialog = JLCImportDialog(None, board, project_dir=project_dir, kicad_version=kicad_version)
    try:
        dialog.ShowModal()
    finally:
        dialog.Destroy()
    # `instance` is dropped here, releasing the lock now that the dialog is gone.
    return 0


def run() -> int:
    """Entry point of the IPC plugin: connect, find the board, open the dialog."""
    from ..kicad import runtime
    from ..kicad.version import kicad_version_from_parts, parse_kicad_version, set_running_version
    from ..production_board import connection, current_board, set_connection
    from .board import project_dir as open_project_dir
    from .connection import IpcError, call

    runtime.set_ipc_plugin(True)
    redirect_output(log_path())
    try:
        import wx
    except ImportError as e:
        # Still on KiCad's pipe, so KiCad shows this in the editor.
        print(f"JLCImport needs wxPython, which this Python lacks: {e}", file=sys.stderr)
        return 1

    app = wx.App(False)
    # Inside KiCad a wx assertion is only logged; a standalone wx.App raises
    # it instead, and a harmless one would keep the dialog from opening.
    app.SetAssertMode(wx.APP_ASSERT_LOG)

    from ..easyeda.api import use_bundled_cacerts

    # The plugin process runs on KiCad's Python, whose OpenSSL cannot read the
    # OS certificate store; the CLI and standalone GUI keep using it.
    use_bundled_cacerts()

    try:
        kicad = connection()
        set_connection(kicad)

        version = call("read its version", kicad.get_version)
        set_running_version(version.full_version)
        parsed = parse_kicad_version(version.full_version) or (0, 0, 0)
        generation = kicad_version_from_parts(parsed[0], parsed[1])

        board = current_board(None)
        if board is not None:
            return open_dialog(board, generation)

        # No board: the schematic editor offers a project instead, and the
        # dialog can still import into the project's libraries from there.
        project = open_project_dir(kicad)
        if not project:
            show_error(NO_PROJECT)
            return 0

        return open_dialog(None, generation, project_dir=project)
    except IpcError as e:
        show_error(str(e), log_path())
        return 1
    except Exception as e:
        log = log_path()
        try:
            with open(log, "a", encoding="utf-8") as handle:
                traceback.print_exc(file=handle)
        except OSError:
            log = None
        show_error(f"JLCImport failed: {e}", log)
        return 1
