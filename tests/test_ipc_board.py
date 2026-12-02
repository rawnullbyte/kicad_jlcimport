"""Tests for ipc/board.py against a fake kipy board."""

from types import SimpleNamespace

import pytest

from kicad_jlcimport.ipc import board as ipc_board
from kicad_jlcimport.production import conventions as cv

IU = 1_000_000


def mm(value):
    return int(round(value * IU))


class Vec:
    def __init__(self, x, y):
        self.x, self.y = x, y


class FakeAngle:
    def __init__(self, degrees):
        self.degrees = degrees


class FakeText:
    def __init__(self, value):
        self.value = value


class FakeField:
    """A footprint field; board text has no ``name``."""

    def __init__(self, name, value):
        self.name = name
        self.text = FakeText(value)


class FakeBoardText:
    def __init__(self, value):
        self.text = FakeText(value)


class FakeAttributes:
    def __init__(self, **flags):
        self.do_not_populate = flags.get("dnp", False)
        self.exclude_from_bill_of_materials = flags.get("bom", False)
        self.exclude_from_position_files = flags.get("pos", False)


class FakeFootprint:
    def __init__(
        self,
        uid="id-1",
        ref="R1",
        value="10k",
        name="R_0402",
        x=10.0,
        y=20.0,
        orientation=90.0,
        layer=3,
        fields=None,
        attributes=None,
        definition_name=None,
        definition_id=None,
    ):
        self.id = SimpleNamespace(value=uid)
        self.position = Vec(mm(x), mm(y))
        self.orientation = FakeAngle(orientation)
        self.layer = layer
        self.attributes = attributes or FakeAttributes()
        self.reference_field = FakeField("Reference", ref)
        self.value_field = FakeField("Value", value)
        self.texts_and_fields = fields if fields is not None else [self.reference_field, self.value_field]
        if definition_id is not None:
            self.definition = SimpleNamespace(id=SimpleNamespace(name=definition_id))
        elif definition_name is not None:
            self.definition = SimpleNamespace(
                id=SimpleNamespace(name=""), proto=SimpleNamespace(id=SimpleNamespace(entry_name=definition_name))
            )
        else:
            self.definition = SimpleNamespace(id=SimpleNamespace(name=name))


class FakePad:
    def __init__(self, number, x, y, parent="id-1", pin=""):
        self.number = number
        self.position = Vec(mm(x), mm(y))
        self.parent = SimpleNamespace(value=parent)
        self.symbol_pin = SimpleNamespace(name=pin)


class FakeDocument:
    def __init__(self, filename="board.kicad_pcb", directory="/work/project"):
        self.board_filename = filename
        self.project = SimpleNamespace(path=directory)


F_CU, B_CU = 3, 34


class FakeBoard:
    """A board with *copper* layers, numbered the way KiCad's API numbers them."""

    def __init__(self, footprints=(), pads=(), copper=2, document=None, text="(kicad_pcb)", enabled=None):
        self._footprints = list(footprints)
        self._pads = list(pads)
        self._copper = copper
        self.document = document if document is not None else FakeDocument()
        self._text = text
        self._enabled = enabled if enabled is not None else [F_CU + i for i in range(copper - 1)] + [B_CU]

    def get_footprints(self):
        return self._footprints

    def get_pads(self):
        return self._pads

    def get_copper_layer_count(self):
        return self._copper

    def get_enabled_layers(self):
        return list(self._enabled)

    def get_layer_by_name(self, name):
        return {"F.Cu": F_CU, "B.Cu": B_CU}[name]

    def get_layer_name(self, layer):
        if layer == F_CU:
            return "F.Cu"
        if layer == B_CU:
            return "B.Cu"
        return f"In{layer - F_CU}.Cu"

    def get_as_string(self):
        return self._text


class FakeKiCad:
    def __init__(self, board=None, cli="/opt/kicad/bin/kicad-cli"):
        self._board = board
        self._cli = cli

    def get_board(self):
        return self._board

    def get_kicad_binary_path(self, name):
        assert name == "kicad-cli"
        return self._cli


class TestDocumentPath:
    def test_repr_names_the_file(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard())
        assert repr(board) == "IpcBoard(/work/project/board.kicad_pcb)"

    def test_repr_of_an_unsaved_board(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(document=FakeDocument(filename="")))
        assert repr(board) == "IpcBoard(unsaved)"

    def test_joins_the_project_folder(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard())
        assert board.path == "/work/project/board.kicad_pcb"

    def test_absolute_filename_is_kept(self):
        document = FakeDocument(filename="/elsewhere/board.kicad_pcb")
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(document=document))
        assert board.path == "/elsewhere/board.kicad_pcb"

    def test_unsaved_board_has_no_path(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(document=FakeDocument(filename="")))
        assert board.path is None
        assert ipc_board.board_path(None) is None


class TestCopperLayers:
    def test_two_layer_board(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(copper=2))
        assert board.copper_layer_names() == ["F.Cu", "B.Cu"]

    def test_inner_layers_are_named(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(copper=6))
        assert board.copper_layer_names() == ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"]

    def test_disabled_layers_are_left_out(self):
        # A six-layer stackup with only the outer layers in use
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(copper=6, enabled=[F_CU, B_CU]))
        assert board.copper_layer_names() == ["F.Cu", "B.Cu"]

    def test_a_renamed_layer_keeps_its_name(self):
        class Renamed(FakeBoard):
            def get_layer_name(self, layer):
                return "GND" if layer == F_CU + 1 else super().get_layer_name(layer)

        board = ipc_board.IpcBoard(FakeKiCad(), Renamed(copper=3))
        assert board.copper_layer_names() == ["F.Cu", "GND", "B.Cu"]

    def test_a_board_that_reports_nothing_gets_the_outer_layers(self):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(enabled=[]))
        assert board.copper_layer_names() == ["F.Cu", "B.Cu"]


class TestFootprintRecords:
    def test_reads_position_orientation_and_side(self):
        footprint = FakeFootprint(ref="U1", value="ESP32", name="QFN-32", x=12.5, y=7.25, orientation=180.0, layer=3)
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(footprints=[footprint]))
        record = ipc_board.extract_footprints(board)[0]
        assert (record.reference, record.value, record.footprint) == ("U1", "ESP32", "QFN-32")
        assert (record.x, record.y) == (12.5, 7.25)
        assert record.orientation == 180.0
        assert record.side == cv.TOP

    def test_bottom_side_footprint(self):
        footprint = FakeFootprint(layer=B_CU)
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(footprints=[footprint]))
        assert ipc_board.extract_footprints(board)[0].side == cv.BOTTOM

    def test_fields_become_properties(self):
        footprint = FakeFootprint(
            fields=[
                FakeField("LCSC Part", "C135998"),
                FakeBoardText("silkscreen text"),
                FakeField("Description", "PMIC"),
            ]
        )
        record = ipc_board.extract_footprints(ipc_board.IpcBoard(FakeKiCad(), FakeBoard([footprint])))[0]
        assert record.get_property("LCSC Part") == "C135998"
        assert record.get_property("Description") == "PMIC"
        assert record.get_property("Reference") == "R1"
        assert record.get_property("Value") == "10k"

    def test_definition_name_falls_back_to_the_entry_name(self):
        footprint = FakeFootprint(definition_name="SOT-23-5")
        record = ipc_board.extract_footprints(ipc_board.IpcBoard(FakeKiCad(), FakeBoard([footprint])))[0]
        assert record.footprint == "SOT-23-5"

    def test_attributes_become_flags(self):
        footprint = FakeFootprint(attributes=FakeAttributes(dnp=True, bom=True, pos=True))
        record = ipc_board.extract_footprints(ipc_board.IpcBoard(FakeKiCad(), FakeBoard([footprint])))[0]
        assert record.dnp and record.exclude_from_bom and record.exclude_from_pos

    def test_missing_attributes_are_not_an_error(self):
        footprint = FakeFootprint()
        footprint.attributes = None
        record = ipc_board.extract_footprints(ipc_board.IpcBoard(FakeKiCad(), FakeBoard([footprint])))[0]
        assert not record.dnp and not record.exclude_from_bom

    def test_pads_are_grouped_by_their_footprint(self):
        pads = [
            FakePad("1", 9.2, 20.0, parent="id-1", pin="K"),
            FakePad("2", 10.8, 20.0, parent="id-1", pin="A"),
            FakePad("1", 1.0, 2.0, parent="id-2"),
        ]
        board = ipc_board.IpcBoard(
            FakeKiCad(),
            FakeBoard(footprints=[FakeFootprint(uid="id-1"), FakeFootprint(uid="id-2", ref="C1")], pads=pads),
        )
        first, second = ipc_board.extract_footprints(board)
        assert [(p.number, p.function, p.x, p.y) for p in first.pads] == [("1", "K", 9.2, 20.0), ("2", "A", 10.8, 20.0)]
        assert [p.number for p in second.pads] == ["1"]


class TestCurrentBoard:
    def test_reads_the_open_board(self):
        kicad = FakeKiCad(board=FakeBoard())
        board = ipc_board.current_board(kicad)
        assert board is not None and board.path == "/work/project/board.kicad_pcb"

    def test_no_board_returns_the_fallback(self):
        assert ipc_board.current_board(FakeKiCad(board=None)) is None

    def test_a_broken_connection_returns_the_fallback(self):
        class Broken(FakeKiCad):
            def get_board(self):
                raise RuntimeError("KiCad went away")

        assert ipc_board.current_board(Broken()) is None


SCHEMATIC, PCB = "schematic", "pcb"


class FakeDocumentSpec:
    def __init__(self, path=""):
        self.project = SimpleNamespace(path=path)


class SchematicOnlyKiCad:
    """What the schematic editor's API answers: a project, no board."""

    def __init__(self, project_path="/work/project/"):
        self._project_path = project_path

    def get_board(self):
        raise RuntimeError("no handler available for request of type GetOpenDocuments")

    def get_open_documents(self, document_type):
        if document_type == SCHEMATIC:
            return [FakeDocumentSpec(self._project_path)]
        raise RuntimeError("no handler available for request of type GetOpenDocuments")


@pytest.fixture
def document_types(monkeypatch):
    """Stand in for kipy's DocumentType, which the tests do not have."""
    monkeypatch.setattr(ipc_board.connection, "document_types", lambda: (SCHEMATIC, PCB))


class TestProjectDir:
    def test_reads_the_schematic_editor_project(self, document_types):
        assert ipc_board.project_dir(SchematicOnlyKiCad()) == "/work/project"

    def test_falls_back_to_the_pcb_editor(self, document_types):
        class PcbOnly(FakeKiCad):
            def get_open_documents(self, document_type):
                if document_type == PCB:
                    return [FakeDocumentSpec("/work/board-project/")]
                raise RuntimeError("no handler")

        assert ipc_board.project_dir(PcbOnly()) == "/work/board-project"

    def test_no_open_documents(self, document_types):
        class Nothing:
            def get_open_documents(self, document_type):
                return []

        assert ipc_board.project_dir(Nothing()) is None

    def test_documents_without_a_project_are_skipped(self, document_types):
        class NoProject:
            def get_open_documents(self, document_type):
                return [SimpleNamespace(project=SimpleNamespace(path=""))]

        assert ipc_board.project_dir(NoProject()) is None

    def test_a_broken_connection_is_not_fatal(self, document_types):
        class Broken:
            def get_open_documents(self, document_type):
                raise RuntimeError("KiCad went away")

        assert ipc_board.project_dir(Broken()) is None

    def test_the_board_editor_is_asked_second(self, document_types):
        seen = []

        class Recording:
            def get_open_documents(self, document_type):
                seen.append(document_type)
                return []

        ipc_board.project_dir(Recording())
        assert seen == [SCHEMATIC, PCB]


class TestKicadCli:
    def test_prefers_the_running_kicad(self, tmp_path):
        cli = tmp_path / "kicad-cli"
        cli.write_text("#!/bin/sh\n")
        assert ipc_board.kicad_cli(FakeKiCad(cli=str(cli))) == str(cli)

    def test_falls_back_to_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ipc_board, "find_kicad_cli", lambda: "/usr/bin/kicad-cli")
        assert ipc_board.kicad_cli(FakeKiCad(cli="/nope/kicad-cli")) == "/usr/bin/kicad-cli"

    def test_a_kicad_that_cannot_say_falls_back_to_path(self, monkeypatch):
        class NoBinary(FakeKiCad):
            def get_kicad_binary_path(self, name):
                raise RuntimeError("no handler")

        monkeypatch.setattr(ipc_board, "find_kicad_cli", lambda: "/usr/bin/kicad-cli")
        assert ipc_board.kicad_cli(NoBinary()) == "/usr/bin/kicad-cli"

    def test_missing_everywhere_is_an_error(self, monkeypatch):
        monkeypatch.setattr(ipc_board, "find_kicad_cli", lambda: None)
        with pytest.raises(ipc_board.IpcError, match="kicad-cli"):
            ipc_board.kicad_cli(FakeKiCad(cli=""))


class TestGenerateFabricationZip:
    def test_plots_a_temporary_copy_of_the_live_board(self, tmp_path, monkeypatch):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard(copper=4, text="(kicad_pcb LIVE)"))
        seen = {}

        def fake_zip(cli, source, out_dir, basename, copper_layers, refill=True):
            seen["source"] = source
            seen["text"] = open(source, encoding="utf-8").read()
            seen["layers"] = copper_layers
            seen["refill"] = refill
            seen["basename"] = basename
            return str(tmp_path / "gerbers.zip"), []

        monkeypatch.setattr(ipc_board, "cli_generate_fabrication_zip", fake_zip)
        monkeypatch.setattr(ipc_board, "supports_zone_refill", lambda cli: True)
        monkeypatch.setattr(ipc_board, "kicad_cli", lambda kicad: "/usr/bin/kicad-cli")

        zip_path, _files = ipc_board.generate_fabrication_zip(board, str(tmp_path / "out"), "myboard")

        assert zip_path.endswith("gerbers.zip")
        assert seen["text"] == "(kicad_pcb LIVE)"
        assert seen["layers"] == ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
        assert seen["refill"] is True
        assert seen["basename"] == "myboard"
        # The temporary copy is cleaned up again
        assert not ipc_board.os.path.exists(ipc_board.os.path.dirname(seen["source"]))

    def test_refill_needs_a_kicad_cli_that_supports_it(self, tmp_path, monkeypatch):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard())
        seen = {}

        def fake_zip(cli, source, out_dir, basename, copper_layers, refill=True):
            seen["refill"] = refill
            return "z", []

        monkeypatch.setattr(ipc_board, "cli_generate_fabrication_zip", fake_zip)
        monkeypatch.setattr(ipc_board, "supports_zone_refill", lambda cli: False)
        monkeypatch.setattr(ipc_board, "kicad_cli", lambda kicad: "/usr/bin/kicad-cli")

        ipc_board.generate_fabrication_zip(board, str(tmp_path / "out"), "b", refill=True)
        assert seen["refill"] is False

    def test_refill_can_be_turned_off(self, tmp_path, monkeypatch):
        board = ipc_board.IpcBoard(FakeKiCad(), FakeBoard())
        seen = {}

        def fake_zip(cli, source, out_dir, basename, copper_layers, refill=True):
            seen["refill"] = refill
            return "z", []

        monkeypatch.setattr(ipc_board, "cli_generate_fabrication_zip", fake_zip)
        monkeypatch.setattr(ipc_board, "supports_zone_refill", lambda cli: True)
        monkeypatch.setattr(ipc_board, "kicad_cli", lambda kicad: "/usr/bin/kicad-cli")

        ipc_board.generate_fabrication_zip(board, str(tmp_path / "out"), "b", refill=False)
        assert seen["refill"] is False
