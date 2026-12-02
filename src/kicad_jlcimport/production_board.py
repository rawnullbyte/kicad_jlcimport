"""The open board, whichever API this KiCad offers.

KiCad 8-10 hand action plugins a ``pcbnew`` board object; KiCad 11 runs them
as separate processes and the board is reached over the IPC API.  The rest of
the plugin (the dialog, the production panel) asks this module instead of
choosing, and gets the same five functions either way:

    board_path, current_board, extract_footprints, generate_fabrication_zip

Both back ends live next door: :mod:`.production_pcbnew` for SWIG and
:mod:`.ipc.board` for the IPC API.
"""

from typing import List, Optional, Tuple

from .kicad.runtime import in_ipc_plugin

# The IPC client, set by the IPC entry point so current_board can re-read the
# open document without every caller passing the connection along.
_connection = None


def set_connection(kicad) -> None:
    """Remember the IPC client this process talks to KiCad with."""
    global _connection
    _connection = kicad


def connection():
    """The IPC client, connecting on first use."""
    global _connection
    if _connection is None:
        from .ipc.connection import connect

        _connection = connect()
    return _connection


def uses_ipc(board=None) -> bool:
    """True when *board* (or this process) is served by the IPC API."""
    if board is not None:
        return hasattr(board, "serialized") and hasattr(board, "copper_layer_names")
    return in_ipc_plugin()


def _ipc():
    from .ipc import board as ipc_board

    return ipc_board


def _swig():
    from . import production_pcbnew

    return production_pcbnew


def board_path(board) -> Optional[str]:
    """Path of the board file, or None when it has never been saved."""
    if board is None:
        return None
    if uses_ipc(board):
        return _ipc().board_path(board)
    path = getattr(board, "GetFileName", None)
    return (path() or None) if path is not None else None


def current_board(fallback=None):
    """The board open in the editor now, else *fallback*."""
    if uses_ipc(fallback):
        return _ipc().current_board(connection(), fallback)
    return _swig().current_board(fallback)


def extract_footprints(board) -> List:
    """Every footprint on *board*, as :class:`~.production.models.FootprintRecord`."""
    if uses_ipc(board):
        return _ipc().extract_footprints(board)
    return _swig().extract_footprints(board)


def generate_fabrication_zip(board, out_dir: str, basename: str, refill: bool = True) -> Tuple[str, List[str]]:
    """Plot Gerbers + drill and zip them as ``<basename>-gerbers.zip``."""
    if uses_ipc(board):
        return _ipc().generate_fabrication_zip(board, out_dir, basename, refill=refill)
    return _swig().generate_fabrication_zip(board, out_dir, basename, refill=refill)
