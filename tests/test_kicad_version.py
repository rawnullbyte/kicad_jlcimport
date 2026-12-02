"""Tests for kicad_version.py - version constants and format helpers."""

import pytest

from kicad_jlcimport.kicad.version import (
    DEFAULT_KICAD_VERSION,
    KICAD_V8,
    KICAD_V9,
    KICAD_V10,
    KICAD_V11,
    SUPPORTED_VERSIONS,
    detect_kicad_version_from_pcbnew,
    footprint_format_version,
    has_embedded_fonts,
    has_generator_version,
    kicad_version_from_parts,
    parse_kicad_version,
    release_series,
    running_version_string,
    set_running_version,
    symbol_format_version,
    validate_kicad_version,
    version_dir_name,
)


class TestConstants:
    def test_kicad_v8(self):
        assert KICAD_V8 == 8

    def test_kicad_v9(self):
        assert KICAD_V9 == 9

    def test_default_version(self):
        assert DEFAULT_KICAD_VERSION == KICAD_V10

    def test_kicad_v10(self):
        assert KICAD_V10 == 10

    def test_kicad_v11(self):
        assert KICAD_V11 == 11

    def test_supported_versions(self):
        assert KICAD_V8 in SUPPORTED_VERSIONS
        assert KICAD_V9 in SUPPORTED_VERSIONS
        assert KICAD_V10 in SUPPORTED_VERSIONS
        assert KICAD_V11 in SUPPORTED_VERSIONS

    def test_newest_supported_is_v11(self):
        assert SUPPORTED_VERSIONS[-1] == KICAD_V11


class TestValidateKicadVersion:
    def test_valid_v8(self):
        assert validate_kicad_version(8) == 8

    def test_valid_v9(self):
        assert validate_kicad_version(9) == 9

    def test_invalid_version(self):
        with pytest.raises(ValueError, match="Unsupported KiCad version"):
            validate_kicad_version(7)

    def test_valid_v10(self):
        assert validate_kicad_version(10) == 10

    def test_valid_v11(self):
        assert validate_kicad_version(11) == 11

    def test_invalid_version_12(self):
        with pytest.raises(ValueError):
            validate_kicad_version(12)


class TestSymbolFormatVersion:
    def test_v8(self):
        assert symbol_format_version(KICAD_V8) == "20231120"

    def test_v9(self):
        assert symbol_format_version(KICAD_V9) == "20241209"

    def test_v10(self):
        assert symbol_format_version(KICAD_V10) == "20241209"

    def test_v11(self):
        assert symbol_format_version(KICAD_V11) == "20261123"

    def test_default(self):
        assert symbol_format_version() == "20241209"


class TestFootprintFormatVersion:
    def test_v8(self):
        assert footprint_format_version(KICAD_V8) == "20240108"

    def test_v9(self):
        assert footprint_format_version(KICAD_V9) == "20241229"

    def test_v10(self):
        assert footprint_format_version(KICAD_V10) == "20241229"

    def test_v11(self):
        assert footprint_format_version(KICAD_V11) == "20261031"

    def test_default(self):
        assert footprint_format_version() == "20241229"


class TestHasGeneratorVersion:
    def test_v8(self):
        assert has_generator_version(KICAD_V8) is False

    def test_v9(self):
        assert has_generator_version(KICAD_V9) is True

    def test_v10(self):
        assert has_generator_version(KICAD_V10) is True

    def test_v11(self):
        assert has_generator_version(KICAD_V11) is True


class TestHasEmbeddedFonts:
    def test_v8(self):
        assert has_embedded_fonts(KICAD_V8) is False

    def test_v9(self):
        assert has_embedded_fonts(KICAD_V9) is True

    def test_v10(self):
        assert has_embedded_fonts(KICAD_V10) is True

    def test_v11(self):
        assert has_embedded_fonts(KICAD_V11) is True


class TestParseKicadVersion:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("9.0.1", (9, 0, 1)),
            ("(9.0.1)", (9, 0, 1)),
            ("10.99.0", (10, 99, 0)),
            ("10.99.0-unknown", (10, 99, 0)),
            ("10.0.6-0-gcaf7377e9c", (10, 0, 6)),
            ("8.0", (8, 0, 0)),
            ("11", (11, 0, 0)),
        ],
    )
    def test_parses(self, text, expected):
        assert parse_kicad_version(text) == expected

    @pytest.mark.parametrize("text", ["", None, "unknown", "(none)", "abc.def"])
    def test_unparsable(self, text):
        assert parse_kicad_version(text) is None


class TestReleaseSeries:
    def test_stable_release(self):
        assert release_series(10, 0) == 10

    def test_development_series_leads_the_next_major(self):
        assert release_series(10, 99) == 11

    def test_below_threshold_stays(self):
        assert release_series(10, 89) == 10


class TestKicadVersionFromParts:
    def test_release(self):
        assert kicad_version_from_parts(10, 0) == KICAD_V10

    def test_development_build_writes_the_next_format(self):
        assert kicad_version_from_parts(10, 99) == KICAD_V11

    def test_eleven(self):
        assert kicad_version_from_parts(11, 0) == KICAD_V11

    def test_newer_than_supported_uses_the_newest_format(self):
        assert kicad_version_from_parts(12, 0) == KICAD_V11

    def test_older_than_supported_uses_the_default(self):
        assert kicad_version_from_parts(7, 0) == DEFAULT_KICAD_VERSION


class TestVersionDirName:
    def test_v8(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        monkeypatch.delitem(__import__("sys").modules, "pcbnew", raising=False)
        assert version_dir_name(KICAD_V8) == "8.0"

    def test_v10(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        monkeypatch.delitem(__import__("sys").modules, "pcbnew", raising=False)
        assert version_dir_name(KICAD_V10) == "10.0"

    def test_v11(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        monkeypatch.delitem(__import__("sys").modules, "pcbnew", raising=False)
        assert version_dir_name(KICAD_V11) == "11.0"

    def test_development_build_keeps_its_own_directory(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", "10.99")
        assert version_dir_name(KICAD_V11) == "10.99"

    def test_running_version_does_not_leak_into_other_formats(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", "10.99")
        assert version_dir_name(KICAD_V10) == "10.0"


class TestRunningVersion:
    def test_set_and_read(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        set_running_version("11.0.2")
        assert running_version_string() == "11.0"

    def test_set_from_full_version(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        set_running_version("10.99.0-7058-g34d8ba7e79")
        assert running_version_string() == "10.99"

    def test_cleared_by_empty_string(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        set_running_version("10.99.0")
        set_running_version("")
        assert running_version_string() is None

    def test_outside_kicad(self, monkeypatch):
        monkeypatch.setattr("kicad_jlcimport.kicad.version._running_version", None)
        monkeypatch.delitem(__import__("sys").modules, "pcbnew", raising=False)
        assert running_version_string() is None


class TestDetectKicadVersionFromPcbnew:
    def test_fallback_without_pcbnew(self, monkeypatch):
        monkeypatch.delitem(__import__("sys").modules, "pcbnew", raising=False)
        assert detect_kicad_version_from_pcbnew() == DEFAULT_KICAD_VERSION

    def test_detect_v8(self, monkeypatch):
        import types

        fake_pcbnew = types.ModuleType("pcbnew")
        fake_pcbnew.Version = lambda: "8.0.5"
        monkeypatch.setitem(__import__("sys").modules, "pcbnew", fake_pcbnew)
        assert detect_kicad_version_from_pcbnew() == 8

    def test_detect_v9(self, monkeypatch):
        import types

        fake_pcbnew = types.ModuleType("pcbnew")
        fake_pcbnew.Version = lambda: "(9.0.1)"
        monkeypatch.setitem(__import__("sys").modules, "pcbnew", fake_pcbnew)
        assert detect_kicad_version_from_pcbnew() == 9

    def test_detect_development_build(self, monkeypatch):
        import types

        fake_pcbnew = types.ModuleType("pcbnew")
        fake_pcbnew.Version = lambda: "10.99.0-7058-g34d8ba7e79"
        monkeypatch.setitem(__import__("sys").modules, "pcbnew", fake_pcbnew)
        assert detect_kicad_version_from_pcbnew() == 11

    def test_unparsable_version_returns_default(self, monkeypatch):
        import types

        fake_pcbnew = types.ModuleType("pcbnew")
        fake_pcbnew.Version = lambda: "(none)"
        monkeypatch.setitem(__import__("sys").modules, "pcbnew", fake_pcbnew)
        assert detect_kicad_version_from_pcbnew() == DEFAULT_KICAD_VERSION

    def test_detect_unsupported_returns_default(self, monkeypatch):
        import types

        fake_pcbnew = types.ModuleType("pcbnew")
        fake_pcbnew.Version = lambda: "7.0.0"
        monkeypatch.setitem(__import__("sys").modules, "pcbnew", fake_pcbnew)
        assert detect_kicad_version_from_pcbnew() == DEFAULT_KICAD_VERSION
