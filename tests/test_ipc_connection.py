"""Tests for the IPC connection helper."""

import sys

import pytest

from kicad_jlcimport.ipc import connection as conn


class FakeKiCad:
    instances = []

    def __init__(self, socket_path, kicad_token, timeout_ms):
        self.socket_path = socket_path
        self.kicad_token = kicad_token
        self.timeout_ms = timeout_ms
        FakeKiCad.instances.append(self)


@pytest.fixture
def fake_kipy(monkeypatch):
    module = type(sys)("kipy")
    module.KiCad = FakeKiCad
    FakeKiCad.instances = []
    monkeypatch.setitem(sys.modules, "kipy", module)
    return module


class TestConnect:
    def test_uses_the_environment_kicad_sets(self, monkeypatch, fake_kipy):
        monkeypatch.setenv("KICAD_API_SOCKET", "/tmp/kicad/api.sock")
        monkeypatch.setenv("KICAD_API_TOKEN", "secret")
        conn.connect()
        client = FakeKiCad.instances[-1]
        assert client.socket_path == "ipc:///tmp/kicad/api.sock"
        assert client.kicad_token == "secret"
        assert client.timeout_ms == conn.DEFAULT_TIMEOUT_MS

    def test_keeps_a_socket_url_as_it_is(self, monkeypatch, fake_kipy):
        monkeypatch.setenv("KICAD_API_SOCKET", "ipc:///run/user/1000/kicad/ipc.sock")
        conn.connect()
        assert FakeKiCad.instances[-1].socket_path == "ipc:///run/user/1000/kicad/ipc.sock"

    def test_explicit_arguments_win(self, monkeypatch, fake_kipy):
        monkeypatch.setenv("KICAD_API_SOCKET", "/tmp/kicad/api.sock")
        conn.connect(socket_path="/other/api.sock", token="t")
        assert FakeKiCad.instances[-1].socket_path == "ipc:///other/api.sock"
        assert FakeKiCad.instances[-1].kicad_token == "t"

    def test_empty_token_is_allowed(self, monkeypatch, fake_kipy):
        # A KiCad with no token accepts any client; only the socket is required
        monkeypatch.setenv("KICAD_API_SOCKET", "/tmp/kicad/api.sock")
        monkeypatch.delenv("KICAD_API_TOKEN", raising=False)
        conn.connect()
        assert FakeKiCad.instances[-1].kicad_token == ""

    def test_no_socket_is_an_error(self, monkeypatch, fake_kipy):
        monkeypatch.delenv("KICAD_API_SOCKET", raising=False)
        with pytest.raises(conn.IpcError, match="KICAD_API_SOCKET is not set"):
            conn.connect()

    def test_missing_kipy_explains_how_to_fix_it(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "kipy", None)
        monkeypatch.setenv("KICAD_API_SOCKET", "/tmp/kicad/api.sock")
        with pytest.raises(conn.IpcError, match="kicad-python"):
            conn.connect()

    def test_client_failure_is_wrapped(self, monkeypatch):
        module = type(sys)("kipy")

        class Broken:
            def __init__(self, **kwargs):
                raise OSError("socket refused")

        module.KiCad = Broken
        monkeypatch.setitem(sys.modules, "kipy", module)
        monkeypatch.setenv("KICAD_API_SOCKET", "/tmp/kicad/api.sock")
        with pytest.raises(conn.IpcError, match="Could not connect to KiCad"):
            conn.connect()


class TestDocumentTypes:
    def test_needs_kipy(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "kipy", None)
        with pytest.raises(conn.IpcError, match="kicad-python"):
            conn.document_types()

    def test_returns_schematic_first(self, monkeypatch):
        kipy_module = type(sys)("kipy")
        kicad_module = type(sys)("kipy.kicad")

        class DocumentType:
            DOCTYPE_SCHEMATIC = 1
            DOCTYPE_PCB = 3

        kicad_module.DocumentType = DocumentType
        kipy_module.kicad = kicad_module
        monkeypatch.setitem(sys.modules, "kipy", kipy_module)
        monkeypatch.setitem(sys.modules, "kipy.kicad", kicad_module)
        assert conn.document_types() == (1, 3)


class TestCall:
    def test_returns_the_value(self):
        assert conn.call("do it", lambda a, b=0: a + b, 1, b=2) == 3

    def test_wraps_failures_with_what_was_being_done(self):
        def boom():
            raise RuntimeError("no handler")

        with pytest.raises(conn.IpcError, match="KiCad could not read the board"):
            conn.call("read the board", boom)

    def test_ipc_errors_pass_through(self):
        def boom():
            raise conn.IpcError("already clear")

        with pytest.raises(conn.IpcError, match="already clear"):
            conn.call("read the board", boom)
