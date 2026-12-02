"""Tests for easyeda/pin_types.py - electrical type heuristics."""

from kicad_jlcimport.easyeda.ee_types import EEPin, EESymbol
from kicad_jlcimport.easyeda.pin_types import infer_pin_types


def symbol(*names, elec="unspecified"):
    """A symbol whose pins are named after *names*, all of one EasyEDA type."""
    pins = [
        EEPin(number=str(i + 1), name=name, x=0, y=0, rotation=0, length=2.54, electrical_type=elec)
        for i, name in enumerate(names)
    ]
    return EESymbol(pins=pins)


def types(sym):
    return [pin.electrical_type for pin in sym.pins]


class TestPowerNames:
    def test_plain_rails(self):
        sym = symbol("VCC", "VDD", "AVCC", "AVDD")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in"] * 4

    def test_prefixed_rails(self):
        sym = symbol("DVDD", "IOVDD", "USB_VDD", "ADC_AVDD")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in"] * 4

    def test_bare_power_names(self):
        sym = symbol("VIN", "VOUT", "VREF", "VREG", "VBUS", "VBAT")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in"] * 6

    def test_voltage_names(self):
        sym = symbol("3V3", "5V", "12V", "V+", "V-")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in"] * 5

    def test_a_compound_name_is_not_power(self):
        # VREG_VOUT is an output, not a rail: only VCC/VDD take a prefix
        sym = symbol("VREG_VOUT", "VIN_OUT")
        infer_pin_types(sym, "U")
        assert types(sym) == ["unspecified", "unspecified"]


class TestGroundNames:
    def test_ground_variants(self):
        sym = symbol("GND", "GND1", "VSS", "AGND", "DGND", "PGND", "SGND", "EGND", "GROUND")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in"] * 9

    def test_a_signal_containing_gnd_is_left_alone(self):
        sym = symbol("GND_DETECT", "GNDS")
        infer_pin_types(sym, "U")
        assert types(sym) == ["unspecified", "unspecified"]


class TestNoConnect:
    def test_nc_variants(self):
        sym = symbol("NC", "DNC", "N/C", "nc")
        infer_pin_types(sym, "U")
        assert types(sym) == ["no_connect"] * 4

    def test_a_name_merely_starting_with_nc_is_left_alone(self):
        sym = symbol("NCE", "NC1")
        infer_pin_types(sym, "U")
        assert types(sym) == ["unspecified", "unspecified"]


class TestPassiveNames:
    def test_shell_and_shield(self):
        sym = symbol("SHELL", "SHIELD")
        infer_pin_types(sym, "J")
        assert types(sym) == ["passive"] * 2

    def test_exposed_pads(self):
        sym = symbol("EP", "EPAD", "ep")
        infer_pin_types(sym, "U")
        assert types(sym) == ["passive"] * 3

    def test_a_signal_starting_with_ep_is_left_alone(self):
        sym = symbol("EPROM_CS")
        infer_pin_types(sym, "U")
        assert types(sym) == ["unspecified"]


class TestPassivePrefixes:
    def test_a_resistor_becomes_passive(self):
        sym = symbol("1", "2")
        infer_pin_types(sym, "R")
        assert types(sym) == ["passive"] * 2

    def test_other_passive_prefixes(self):
        for prefix in ("C", "L", "F", "FB", "CN", "RJ", "USB"):
            sym = symbol("1", "2")
            infer_pin_types(sym, prefix)
            assert types(sym) == ["passive"] * 2, prefix

    def test_an_ic_keeps_its_unspecified_pins(self):
        sym = symbol("DCD", "RI")
        infer_pin_types(sym, "U")
        assert types(sym) == ["unspecified"] * 2

    def test_the_override_needs_every_pin_unspecified(self):
        # A named pin already recognised as power keeps the part an IC
        sym = symbol("GND", "1")
        infer_pin_types(sym, "R")
        assert types(sym) == ["power_in", "unspecified"]


class TestExistingTypes:
    def test_known_types_are_not_second_guessed(self):
        sym = symbol("VDD", elec="input")
        infer_pin_types(sym, "U")
        assert types(sym) == ["input"]

    def test_bidirectional_can_be_corrected(self):
        # EasyEDA marks power pins on ICs as bidirectional
        sym = symbol("VDD", "GND", elec="bidirectional")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in", "power_in"]


class TestEdges:
    def test_no_pins(self):
        sym = symbol()
        infer_pin_types(sym, "U")
        assert sym.pins == []

    def test_names_are_compared_without_surrounding_space(self):
        sym = symbol(" VDD ", " GND ")
        infer_pin_types(sym, "U")
        assert types(sym) == ["power_in", "power_in"]

    def test_an_empty_prefix_is_harmless(self):
        sym = symbol("VDD")
        infer_pin_types(sym, "")
        assert types(sym) == ["power_in"]
