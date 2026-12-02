"""Talking to KiCad 11+ over the IPC API.

KiCad 11 removed SWIG scripting: an action plugin is a separate process that
KiCad starts with ``KICAD_API_SOCKET`` and ``KICAD_API_TOKEN`` set, and that
reaches the editor through the ``kicad-python`` (``kipy``) client.  This
package holds everything that needs that client; the rest of the plugin does
not import it and keeps working inside KiCad 8-10 through ``pcbnew``.
"""

from .connection import IpcError, connect  # noqa: F401
