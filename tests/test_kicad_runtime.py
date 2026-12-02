"""Tests for kicad/runtime.py - which KiCad API this process is on."""

import sys

import pytest

from kicad_jlcimport.kicad import runtime


@pytest.fixture(autouse=True)
def _clean_runtime(monkeypatch):
    monkeypatch.setattr(runtime, "_ipc_plugin", False)
    monkeypatch.delenv("KICAD_API_SOCKET", raising=False)
    monkeypatch.delitem(sys.modules, "pcbnew", raising=False)


class TestInIpcPlugin:
    def test_plain_python_is_not_an_ipc_plugin(self):
        assert runtime.in_ipc_plugin() is False

    def test_flagged_by_the_entry_point(self):
        runtime.set_ipc_plugin(True)
        assert runtime.in_ipc_plugin() is True

    def test_socket_in_the_environment_is_enough(self, monkeypatch):
        # KiCad passes it to child processes too, which are still IPC plugins
        monkeypatch.setenv("KICAD_API_SOCKET", "/tmp/kicad/api.sock")
        assert runtime.in_ipc_plugin() is True

    def test_can_be_turned_off_again(self):
        runtime.set_ipc_plugin(True)
        runtime.set_ipc_plugin(False)
        assert runtime.in_ipc_plugin() is False


class TestInKicad:
    def test_outside_kicad(self):
        assert runtime.in_kicad() is False

    def test_inside_the_swig_plugin(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "pcbnew", object())
        assert runtime.in_kicad() is True

    def test_inside_the_ipc_plugin(self):
        runtime.set_ipc_plugin(True)
        assert runtime.in_kicad() is True
