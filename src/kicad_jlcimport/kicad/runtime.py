"""Which KiCad API this code is running under.

KiCad 8-10 run action plugins in-process, through the SWIG ``pcbnew`` module.
KiCad 11 (announced as 10.99 while in development) removed SWIG scripting:
plugins are separate processes that talk to KiCad over the IPC API, started
with ``KICAD_API_SOCKET`` and ``KICAD_API_TOKEN`` in the environment.

Everything that needs to know the difference asks here instead of guessing
from whether ``import pcbnew`` works: an IPC plugin's virtual environment can
see KiCad's site-packages, and a plain Python outside KiCad imports neither.
"""

import os
import sys

_ipc_plugin = False


def set_ipc_plugin(enabled: bool = True) -> None:
    """Record that this process is an IPC plugin (called by the entry point)."""
    global _ipc_plugin
    _ipc_plugin = enabled


def in_ipc_plugin() -> bool:
    """True when this process was started by KiCad as an IPC plugin."""
    if _ipc_plugin:
        return True
    # KiCad sets this for every action it launches over the IPC API, so it is
    # also right for child processes the plugin starts.
    return bool(os.environ.get("KICAD_API_SOCKET"))


def in_kicad() -> bool:
    """True when this code runs inside a KiCad session, under either API."""
    return in_ipc_plugin() or "pcbnew" in sys.modules
