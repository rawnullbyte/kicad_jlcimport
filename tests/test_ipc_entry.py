"""Tests for ipc/entry.py - the IPC plugin's start-up path."""

import os
import subprocess
import sys
import types

import pytest

import kicad_jlcimport.dialog  # noqa: F401  (imported before wx is faked below)
from kicad_jlcimport.ipc import entry


@pytest.fixture(autouse=True)
def _clean_process_state():
    """run() marks the process as an IPC plugin and records the KiCad version."""
    from kicad_jlcimport.kicad import runtime
    from kicad_jlcimport.kicad.version import set_running_version

    yield
    runtime.set_ipc_plugin(False)
    set_running_version("")


class FakeWx(types.ModuleType):
    """Just enough of wx for entry.run() to get through."""

    OK = 1
    ICON_ERROR = 2
    APP_ASSERT_LOG = 0

    def __init__(self):
        super().__init__("wx")
        self.messages = []
        self.assert_mode = None

    def App(self, redirect=False):
        return self

    def SetAssertMode(self, mode):
        self.assert_mode = mode

    def MessageBox(self, message, caption="", style=0):
        self.messages.append((message, caption))

    def GetUserId(self):
        return 1000

    def SingleInstanceChecker(self, name, path):
        return types.SimpleNamespace(IsAnotherRunning=lambda: False)


@pytest.fixture
def fake_wx(monkeypatch):
    module = FakeWx()
    monkeypatch.setitem(sys.modules, "wx", module)
    return module


class TestLogPath:
    def test_honours_xdg_state_home(self, monkeypatch):
        monkeypatch.setenv("XDG_STATE_HOME", "/var/state")
        assert entry.log_path() == entry.Path("/var/state/kicad-jlcimport/jlcimport-ipc.log")

    def test_defaults_to_local_state(self, monkeypatch):
        monkeypatch.delenv("XDG_STATE_HOME", raising=False)
        assert str(entry.log_path()).endswith("/.local/state/kicad-jlcimport/jlcimport-ipc.log")


class TestRedirectOutput:
    def test_stdout_and_stderr_land_in_the_file(self, tmp_path):
        log = tmp_path / "nested" / "out.log"
        script = (
            "import sys; from kicad_jlcimport.ipc.entry import redirect_output;"
            f"redirect_output(__import__('pathlib').Path({str(log)!r}));"
            "print('to stdout'); print('to stderr', file=sys.stderr)"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
        subprocess.run([sys.executable, "-c", script], check=True, env=env, capture_output=True)

        text = log.read_text()
        assert "to stdout" in text
        assert "to stderr" in text

    def test_an_unwritable_path_is_ignored(self, tmp_path):
        # A read-only home must not stop the plugin from starting
        entry.redirect_output(tmp_path / "no-such-dir" / "x" / "y.log")


class TestSingleInstance:
    def test_returns_a_checker(self, fake_wx):
        checker = entry.single_instance("/work/project")
        assert checker.IsAnotherRunning() is False

    def test_no_checker_when_wx_refuses(self, fake_wx, monkeypatch):
        def broken(name, path):
            raise RuntimeError("no lock for you")

        monkeypatch.setattr(fake_wx, "SingleInstanceChecker", broken)
        assert entry.single_instance("/work/project") is None


class FakeVersion:
    def __init__(self, full):
        self.full_version = full


class FakeKicad:
    def __init__(self, version="10.99.0-7058-g34d8ba7e79"):
        self._version = FakeVersion(version)

    def get_version(self):
        return self._version


@pytest.fixture
def ipc_run(monkeypatch, fake_wx):
    """Wire entry.run() to fakes; returns the record of what happened."""
    from kicad_jlcimport import production_board

    seen = types.SimpleNamespace(dialogs=[], errors=[], connection=None)

    def fake_open_dialog(board, kicad_version, project_dir=None):
        seen.dialogs.append((board, kicad_version))
        return 0

    monkeypatch.setattr(entry, "open_dialog", fake_open_dialog)
    monkeypatch.setattr(entry, "show_error", lambda message, log=None: seen.errors.append(message))
    monkeypatch.setattr(production_board, "connection", lambda: seen.connection)
    monkeypatch.setattr(production_board, "current_board", lambda fallback=None: seen.board)
    monkeypatch.setattr(production_board, "set_connection", lambda kicad: None)
    # run() imports it inside the function, so patch where it comes from
    monkeypatch.setattr("kicad_jlcimport.ipc.board.project_dir", lambda kicad: seen.project_dir)
    monkeypatch.setattr(entry, "redirect_output", lambda path: None)

    seen.board = "the-board"
    seen.project_dir = "/work/project"
    seen.connection = FakeKicad()
    return seen


class TestRun:
    def test_opens_the_dialog_for_the_open_board(self, ipc_run):
        assert entry.run() == 0
        board, generation = ipc_run.dialogs[0]
        assert board == "the-board"
        # 10.99 writes the KiCad 11 formats
        assert generation == 11
        assert ipc_run.errors == []

    def test_a_release_version_maps_to_its_own_format(self, ipc_run):
        ipc_run.connection = FakeKicad("10.0.6-0-gcaf7377e9c")
        entry.run()
        assert ipc_run.dialogs[0][1] == 10

    def test_the_schematic_editor_opens_the_dialog_on_its_project(self, ipc_run):
        # The schematic editor has no board, only a project to import into
        ipc_run.board = None
        assert entry.run() == 0
        board, generation = ipc_run.dialogs[0]
        assert board is None
        assert generation == 11
        assert ipc_run.errors == []

    def test_the_project_is_passed_through_when_there_is_no_board(self, ipc_run, monkeypatch):
        ipc_run.board = None
        seen = {}
        monkeypatch.setattr(
            entry,
            "open_dialog",
            lambda board, version, project_dir=None: seen.update(board=board, project_dir=project_dir) or 0,
        )
        entry.run()
        assert seen == {"board": None, "project_dir": "/work/project"}

    def test_no_project_at_all_is_explained(self, ipc_run):
        ipc_run.board = None
        ipc_run.project_dir = None
        assert entry.run() == 0
        assert ipc_run.dialogs == []
        assert "No project is open" in ipc_run.errors[0]

    def test_a_connection_problem_is_reported(self, ipc_run, monkeypatch):
        from kicad_jlcimport import production_board
        from kicad_jlcimport.ipc.connection import IpcError

        def no_connection():
            raise IpcError("KICAD_API_SOCKET is not set")

        monkeypatch.setattr(production_board, "connection", no_connection)
        assert entry.run() == 1
        assert "KICAD_API_SOCKET" in ipc_run.errors[0]

    def test_an_unexpected_failure_is_logged_and_reported(self, ipc_run, monkeypatch, tmp_path):
        monkeypatch.setattr(entry, "log_path", lambda: tmp_path / "log.txt")

        def broken(board, generation, project_dir=None):
            raise RuntimeError("boom")

        monkeypatch.setattr(entry, "open_dialog", broken)
        assert entry.run() == 1
        assert "boom" in ipc_run.errors[0]
        assert "RuntimeError: boom" in (tmp_path / "log.txt").read_text()

    def test_marks_the_process_as_an_ipc_plugin(self, ipc_run, monkeypatch):
        from kicad_jlcimport.kicad import runtime

        monkeypatch.setattr(runtime, "_ipc_plugin", False)
        entry.run()
        assert runtime.in_ipc_plugin() is True
