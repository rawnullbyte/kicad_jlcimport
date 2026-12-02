"""Tests for production_board.py - picking the SWIG or IPC board back end."""

import sys

import pytest

from kicad_jlcimport import production_board as facade
from kicad_jlcimport.kicad import runtime


class FakeIpcBoard:
    """Just enough of IpcBoard for the facade to route to the IPC back end."""

    def __init__(self, path="/work/board.kicad_pcb"):
        self.path = path
        self.board = object()

    def serialized(self):
        return "(kicad_pcb)"

    def copper_layer_names(self):
        return ["F.Cu", "B.Cu"]


class FakeSwigBoard:
    def __init__(self, path="/work/board.kicad_pcb"):
        self._path = path

    def GetFileName(self):
        return self._path


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(runtime, "_ipc_plugin", False)
    monkeypatch.delenv("KICAD_API_SOCKET", raising=False)
    monkeypatch.setattr(facade, "_connection", None)
    monkeypatch.delitem(sys.modules, "pcbnew", raising=False)


class TestSetConnection:
    def test_remembers_the_client(self):
        facade.set_connection("client")
        assert facade.connection() == "client"


class TestUsesIpc:
    def test_ipc_board_object(self):
        assert facade.uses_ipc(FakeIpcBoard()) is True

    def test_swig_board_object(self):
        assert facade.uses_ipc(FakeSwigBoard()) is False

    def test_without_a_board_the_runtime_decides(self):
        assert facade.uses_ipc() is False

    def test_ipc_plugin_process(self, monkeypatch):
        monkeypatch.setattr(runtime, "_ipc_plugin", True)
        assert facade.uses_ipc() is True


class TestBoardPath:
    def test_ipc(self):
        assert facade.board_path(FakeIpcBoard()) == "/work/board.kicad_pcb"

    def test_swig(self):
        assert facade.board_path(FakeSwigBoard()) == "/work/board.kicad_pcb"

    def test_unsaved_swig_board(self):
        assert facade.board_path(FakeSwigBoard(path="")) is None

    def test_no_board(self):
        assert facade.board_path(None) is None


class TestDispatch:
    def test_extract_footprints_goes_to_ipc(self, monkeypatch):
        from kicad_jlcimport.ipc import board as ipc_board

        monkeypatch.setattr(ipc_board, "extract_footprints", lambda board: ["ipc"])
        assert facade.extract_footprints(FakeIpcBoard()) == ["ipc"]

    def test_extract_footprints_goes_to_pcbnew(self, monkeypatch):
        from kicad_jlcimport import production_pcbnew

        monkeypatch.setattr(production_pcbnew, "extract_footprints", lambda board: ["swig"])
        assert facade.extract_footprints(FakeSwigBoard()) == ["swig"]

    def test_generate_zip_goes_to_ipc(self, monkeypatch):
        from kicad_jlcimport.ipc import board as ipc_board

        monkeypatch.setattr(ipc_board, "generate_fabrication_zip", lambda b, o, n, refill=True: ("ipc.zip", []))
        assert facade.generate_fabrication_zip(FakeIpcBoard(), "/out", "b")[0] == "ipc.zip"

    def test_generate_zip_goes_to_pcbnew(self, monkeypatch):
        from kicad_jlcimport import production_pcbnew

        monkeypatch.setattr(
            production_pcbnew, "generate_fabrication_zip", lambda b, o, n, refill=True: ("swig.zip", [])
        )
        assert facade.generate_fabrication_zip(FakeSwigBoard(), "/out", "b")[0] == "swig.zip"


class TestCurrentBoard:
    def test_ipc_reads_the_open_board(self, monkeypatch):
        from kicad_jlcimport.ipc import board as ipc_board

        kicad = object()
        monkeypatch.setattr(facade, "_connection", kicad)
        seen = {}

        def fake_current(client, fallback=None):
            seen["client"] = client
            return "board"

        monkeypatch.setattr(ipc_board, "current_board", fake_current)
        assert facade.current_board(FakeIpcBoard()) == "board"
        assert seen["client"] is kicad

    def test_ipc_connects_when_it_has_no_client(self, monkeypatch):
        from kicad_jlcimport.ipc import board as ipc_board
        from kicad_jlcimport.ipc import connection as conn

        monkeypatch.setattr(conn, "connect", lambda: "connected")
        monkeypatch.setattr(ipc_board, "current_board", lambda client, fallback=None: client)
        assert facade.current_board(FakeIpcBoard()) == "connected"
        assert facade.connection() == "connected"

    def test_swig(self, monkeypatch):
        from kicad_jlcimport import production_pcbnew

        monkeypatch.setattr(production_pcbnew, "current_board", lambda fallback=None: "swig-board")
        assert facade.current_board(FakeSwigBoard()) == "swig-board"
