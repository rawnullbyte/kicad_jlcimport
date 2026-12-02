"""Connection to the KiCad editor through the IPC API.

KiCad starts an IPC plugin with the socket and token of its API server in the
environment, so :func:`connect` needs no arguments inside KiCad.  Outside it
the same call works with an explicit socket path, which is what the tests and
the debugging scripts do.
"""

import os
from typing import Optional

DEFAULT_TIMEOUT_MS = 120000

MISSING_KIPY = (
    "JLCImport cannot reach KiCad: the kicad-python package is missing from its "
    "Python environment. KiCad installs it from requirements.txt each time it "
    "loads the plugin, which needs an internet connection; restarting KiCad "
    "tries again."
)


class IpcError(RuntimeError):
    """The KiCad IPC API could not be reached, or answered with an error."""


def _kipy():
    """Import ``kipy``, turning a missing install into a message for the user."""
    try:
        import kipy
    except ImportError as e:
        raise IpcError(MISSING_KIPY) from e
    return kipy


def document_types():
    """The document types to ask KiCad about, most useful first.

    Imported here rather than in the callers so that nothing outside the IPC
    package has to know about ``kipy``, and so tests need no kipy at all.
    """
    _kipy()
    from kipy.kicad import DocumentType

    return (DocumentType.DOCTYPE_SCHEMATIC, DocumentType.DOCTYPE_PCB)


def connect(socket_path: Optional[str] = None, token: Optional[str] = None):
    """Return a connected ``kipy.KiCad`` client.

    *socket_path* and *token* default to what KiCad put in the environment.
    The token may legitimately be empty (KiCad then accepts the client), so
    only the socket path is required.
    """
    kipy = _kipy()

    path = socket_path or os.environ.get("KICAD_API_SOCKET", "")
    if not path:
        raise IpcError(
            "KICAD_API_SOCKET is not set, so there is no KiCad to talk to. Start this from the KiCad toolbar button."
        )

    # kipy wants a nng URL, KiCad hands out a plain path
    if "://" not in path:
        path = "ipc://" + path

    try:
        return kipy.KiCad(
            socket_path=path,
            kicad_token=token if token is not None else os.environ.get("KICAD_API_TOKEN", ""),
            timeout_ms=DEFAULT_TIMEOUT_MS,
        )
    except Exception as e:  # kipy raises its own ConnectionError, a ValueError, ...
        raise IpcError(f"Could not connect to KiCad ({e})") from e


def call(what: str, fn, *args, **kwargs):
    """Run an API call, reporting a failure with *what* was being done.

    kipy raises ``ApiError``/``ConnectionError``; both mean the same thing to
    the user, and neither is worth a traceback in a dialog.
    """
    try:
        return fn(*args, **kwargs)
    except IpcError:
        raise
    except Exception as e:
        raise IpcError(f"KiCad could not {what} ({e})") from e
