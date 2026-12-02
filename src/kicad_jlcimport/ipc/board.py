"""The open board, read and plotted through the KiCad IPC API.

This is the KiCad 11 replacement for :mod:`kicad_jlcimport.production_pcbnew`:
it turns the live board into the same :class:`FootprintRecord` objects, and
plots the same Gerbers and drill files.  Which one runs is decided by
:mod:`kicad_jlcimport.production_board`.

Footprints and pads come from the live editor, so unsaved changes are
included.  Gerbers cannot: ``kicad-python`` has no plotting command, so the
board is serialised with ``get_as_string()`` into a temporary ``.kicad_pcb``
and handed to ``kicad-cli``, which also refills the zones
(``--check-zones``) before plotting.  The user's file is never touched.
"""

import os
import shutil
import tempfile
from typing import Dict, List, Optional, Tuple

from ..production.conventions import BOTTOM, TOP
from ..production.kicad_cli import (
    find_kicad_cli,
    supports_zone_refill,
)
from ..production.kicad_cli import (
    generate_fabrication_zip as cli_generate_fabrication_zip,
)
from ..production.models import FootprintRecord, PadRecord
from . import connection
from .connection import IpcError, call

IU_PER_MM = 1_000_000  # IPC coordinates are nanometres, like pcbnew's

BOTTOM_LAYER = "B.Cu"


class IpcBoard:
    """A board open in KiCad, reached over the IPC API.

    Holds the ``kipy`` board and the client it came from, so every call goes
    back to the same KiCad instance even if another one starts later.
    """

    def __init__(self, kicad, board):
        self.kicad = kicad
        self.board = board
        self.path = _document_path(board)
        self._layer_ids = {}  # type: Dict[str, int]

    def __repr__(self):
        return f"IpcBoard({self.path or 'unsaved'})"

    def layer_id(self, name: str):
        """The layer id of a standard layer (``B.Cu``); cached, it never changes."""
        if name not in self._layer_ids:
            self._layer_ids[name] = call("read the layer list", self.board.get_layer_by_name, name)
        return self._layer_ids[name]

    def copper_layer_names(self) -> List[str]:
        """Copper layers to plot, outermost first: ``F.Cu``, ``In1.Cu``..., ``B.Cu``.

        Only the layers the board has enabled, so a stackup left over from a
        thicker board does not ask kicad-cli to plot layers that are off.  A
        layer the user renamed comes back under its new name, which is what
        kicad-cli expects too.
        """
        first, last = self.layer_id("F.Cu"), self.layer_id("B.Cu")
        enabled = call("read the enabled layers", self.board.get_enabled_layers) or []
        copper = [layer for layer in enabled if first <= layer <= last]
        if not copper:
            return ["F.Cu", "B.Cu"]
        return [call("name a layer", self.board.get_layer_name, layer) for layer in sorted(copper)]

    def serialized(self) -> str:
        """The board as a ``.kicad_pcb`` document, including unsaved changes."""
        return call("serialise the board", self.board.get_as_string)


def _document_path(board) -> Optional[str]:
    """Absolute path of the board file, or None while it has never been saved."""
    document = getattr(board, "document", None)
    filename = getattr(document, "board_filename", "") if document is not None else ""
    if not filename:
        return None
    project = getattr(document, "project", None)
    directory = getattr(project, "path", "") if project is not None else ""
    if directory and not os.path.isabs(filename):
        return os.path.join(directory, filename)
    return filename


def _mm(value) -> float:
    return float(value) / IU_PER_MM


def _text(value) -> str:
    return "" if value is None else str(value)


def _field_text(field) -> Tuple[str, str]:
    """(name, value) of a footprint field."""
    text = getattr(field, "text", None)
    return _text(getattr(field, "name", "")), _text(getattr(text, "value", ""))


def properties(footprint) -> Dict[str, str]:
    """Every field of *footprint* by name, Reference and Value included."""
    props = {}  # type: Dict[str, str]
    for item in getattr(footprint, "texts_and_fields", None) or []:
        if not hasattr(item, "name"):
            continue  # plain board text, not a field
        name, value = _field_text(item)
        if name:
            props[name] = value
    for attr, name in (("reference_field", "Reference"), ("value_field", "Value")):
        field = getattr(footprint, attr, None)
        if field is not None:
            props.setdefault(name, _field_text(field)[1])
    return props


def footprint_name(footprint) -> str:
    """Footprint name without its library nickname."""
    definition = getattr(footprint, "definition", None)
    name = _text(getattr(getattr(definition, "id", None), "name", ""))
    if not name:
        proto_id = getattr(getattr(definition, "proto", None), "id", None)
        name = _text(getattr(proto_id, "entry_name", ""))
    return name


def _attribute(footprint, name: str) -> bool:
    attributes = getattr(footprint, "attributes", None)
    return bool(getattr(attributes, name, False)) if attributes is not None else False


def pads_by_footprint(board) -> Dict[str, List[PadRecord]]:
    """Board pads grouped by the id of the footprint they belong to."""
    grouped = {}  # type: Dict[str, List[PadRecord]]
    for pad in call("read the board's pads", board.get_pads) or []:
        key = _text(getattr(getattr(pad, "parent", None), "value", ""))
        position = pad.position
        pin = getattr(pad, "symbol_pin", None)
        grouped.setdefault(key, []).append(
            PadRecord(
                number=_text(getattr(pad, "number", "")),
                x=_mm(position.x),
                y=_mm(position.y),
                function=_text(getattr(pin, "name", "")),
            )
        )
    return grouped


def footprint_record(footprint, pads: List[PadRecord], bottom_layer) -> FootprintRecord:
    """Convert one IPC footprint into the record the production code uses."""
    position = footprint.position
    props = properties(footprint)
    return FootprintRecord(
        reference=props.get("Reference", ""),
        value=props.get("Value", ""),
        footprint=footprint_name(footprint),
        x=_mm(position.x),
        y=_mm(position.y),
        orientation=float(footprint.orientation.degrees),
        side=BOTTOM if getattr(footprint, "layer", None) == bottom_layer else TOP,
        pads=pads,
        properties=props,
        dnp=_attribute(footprint, "do_not_populate"),
        exclude_from_bom=_attribute(footprint, "exclude_from_bill_of_materials"),
        exclude_from_pos=_attribute(footprint, "exclude_from_position_files"),
    )


def extract_footprints(board: IpcBoard) -> List[FootprintRecord]:
    """Records for every footprint on *board*, pads included."""
    pads = pads_by_footprint(board.board)
    bottom = board.layer_id("B.Cu")
    records = []
    for footprint in call("read the board's footprints", board.board.get_footprints) or []:
        key = _text(getattr(getattr(footprint, "id", None), "value", ""))
        records.append(footprint_record(footprint, pads.get(key, []), bottom))
    return records


def board_path(board: Optional[IpcBoard]) -> Optional[str]:
    """Path of the board file, or None when it has never been saved."""
    return board.path if board is not None else None


def current_board(kicad, fallback: Optional[IpcBoard] = None) -> Optional[IpcBoard]:
    """The board open in the editor now, else *fallback*.

    KiCad can open another board or close this one while the dialog is up, so
    the document handle is re-read rather than kept from when the dialog opened.
    """
    try:
        board = call("read the open board", kicad.get_board)
    except IpcError:
        return fallback
    return IpcBoard(kicad, board) if board is not None else fallback


def project_dir(kicad) -> Optional[str]:
    """Folder of the project open in KiCad, from whichever editor is asking.

    The schematic editor has no board to offer (``get_board`` answers "no
    handler"), but it does know its project, which is all the dialog needs to
    import a part into the project's libraries.
    """
    for document_type in connection.document_types():
        try:
            documents = call("read the open documents", kicad.get_open_documents, document_type)
        except IpcError:
            continue  # this editor does not handle that document type

        for document in documents or []:
            path = _text(getattr(getattr(document, "project", None), "path", ""))
            if path:
                return os.path.normpath(path)

    return None


def kicad_cli(kicad) -> str:
    """The ``kicad-cli`` of the KiCad we are talking to, else one from PATH."""
    try:
        found = call("find kicad-cli", kicad.get_kicad_binary_path, "kicad-cli")
    except IpcError:
        found = ""
    if found and os.path.isfile(found):
        return found
    fallback = find_kicad_cli()
    if not fallback:
        raise IpcError("kicad-cli was not found next to KiCad or on PATH, so the Gerbers cannot be plotted.")
    return fallback


def generate_fabrication_zip(
    board: IpcBoard, out_dir: str, basename: str, refill: bool = True
) -> Tuple[str, List[str]]:
    """Plot Gerbers + drill into ``out_dir/gerbers`` and zip them as ``<basename>-gerbers.zip``.

    The board is written to a temporary file first, so the plot shows what is
    on screen, unsaved changes and all, without saving over the user's file.
    """
    cli = kicad_cli(board.kicad)
    os.makedirs(out_dir, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=".ipc-board-", dir=out_dir)
    try:
        source = os.path.join(staging, basename + ".kicad_pcb")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(board.serialized())
        return cli_generate_fabrication_zip(
            cli,
            source,
            out_dir,
            basename,
            board.copper_layer_names(),
            refill=refill and supports_zone_refill(cli),
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
