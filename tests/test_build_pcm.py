"""Tests for tools/build_pcm.py - the two runtime packages it builds."""

import importlib.util
import json
import os
import zipfile

import pytest

_TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "build_pcm.py")


@pytest.fixture(scope="module")
def build_pcm():
    spec = importlib.util.spec_from_file_location("build_pcm", _TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestSourceFiles:
    def test_swig_package_leaves_out_the_ipc_files(self, build_pcm):
        names = [archive for _full, archive in build_pcm._iter_source_files(build_pcm.SRC_DIR, "swig")]
        for excluded in ("plugins/plugin.json", "plugins/ipc_entry.py", "plugins/requirements.txt"):
            assert excluded not in names
        assert "plugins/__init__.py" in names
        assert "plugins/cli.py" in names

    def test_ipc_package_has_them(self, build_pcm):
        names = [archive for _full, archive in build_pcm._iter_source_files(build_pcm.SRC_DIR, "ipc")]
        for included in ("plugins/plugin.json", "plugins/ipc_entry.py", "plugins/requirements.txt"):
            assert included in names

    def test_bytecode_is_never_packaged(self, build_pcm):
        names = [archive for _full, archive in build_pcm._iter_source_files(build_pcm.SRC_DIR, "ipc")]
        assert not [name for name in names if name.endswith((".pyc", ".pyo"))]


class TestMetadata:
    def test_every_version_entry_gets_the_release_version(self, build_pcm):
        template = {
            "identifier": "x",
            "versions": [{"version": "0.1", "runtime": "swig"}, {"version": "0.1", "runtime": "ipc"}],
        }
        released = build_pcm._release_metadata(template, "2.0.0")
        assert [entry["version"] for entry in released["versions"]] == ["2.0.0", "2.0.0"]

    def test_metadata_without_versions_is_rejected(self, build_pcm):
        with pytest.raises(ValueError, match="versions"):
            build_pcm._release_metadata({"identifier": "x"}, "1.0")

    def test_the_real_metadata_declares_both_runtimes(self, build_pcm):
        metadata = build_pcm._read_metadata(build_pcm.METADATA_PATH)
        runtimes = [entry.get("runtime") for entry in metadata["versions"]]
        assert runtimes == ["swig", "ipc"]
        # A 10.99 development build reports itself as 10.99, not 11.0
        assert metadata["versions"][1]["kicad_version"] == "10.99"


class TestZipNames:
    def test_release_names(self, build_pcm):
        assert build_pcm._zip_name("v1.2.3", "swig") == "JLCImport-v1.2.3.zip"
        assert build_pcm._zip_name("v1.2.3", "ipc") == "JLCImport-v1.2.3-ipc.zip"

    def test_dev_names(self, build_pcm):
        assert build_pcm._zip_name(None, "swig") == "JLCImport-dev.zip"
        assert build_pcm._zip_name(None, "ipc") == "JLCImport-dev-ipc.zip"

    def test_download_urls_point_at_the_release(self, build_pcm):
        urls = build_pcm._download_urls("v1.2.3", "me/repo", {"swig": "a.zip", "ipc": "b.zip"})
        assert urls["swig"] == "https://github.com/me/repo/releases/download/v1.2.3/a.zip"
        assert urls["ipc"] == "https://github.com/me/repo/releases/download/v1.2.3/b.zip"


class TestPackagesJson:
    def _downloads(self):
        return {
            "swig": {"url": "http://x/JLCImport.zip", "sha256": "a" * 64, "size": 10, "install_size": 20},
            "ipc": {"url": "http://x/JLCImport-ipc.zip", "sha256": "b" * 64, "size": 11, "install_size": 21},
        }

    def test_one_entry_per_runtime(self, build_pcm):
        metadata = {
            "identifier": "x",
            "name": "X",
            "versions": [{"version": "1.0", "runtime": "swig"}, {"version": "1.0", "runtime": "ipc"}],
        }
        doc = build_pcm._build_packages_json(metadata, "1.0", self._downloads())
        versions = doc["packages"][0]["versions"]
        assert [v["runtime"] for v in versions] == ["swig", "ipc"]
        assert versions[0]["download_url"].endswith("JLCImport.zip")
        assert versions[1]["download_url"].endswith("JLCImport-ipc.zip")
        assert versions[1]["download_sha256"] == "b" * 64

    def test_swig_only_release_drops_the_ipc_entry(self, build_pcm):
        metadata = {
            "identifier": "x",
            "name": "X",
            "versions": [{"version": "1.0", "runtime": "swig"}, {"version": "1.0", "runtime": "ipc"}],
        }
        doc = build_pcm._build_packages_json(metadata, "1.0", {"swig": self._downloads()["swig"]})
        assert [v["runtime"] for v in doc["packages"][0]["versions"]] == ["swig"]

    def test_nothing_to_publish_is_an_error(self, build_pcm):
        metadata = {"identifier": "x", "name": "X", "versions": [{"version": "1.0", "runtime": "ipc"}]}
        with pytest.raises(ValueError, match="no package versions"):
            build_pcm._build_packages_json(metadata, "1.0", {"swig": self._downloads()["swig"]})


class TestBuildZip:
    def test_swig_zip_has_no_plugin_json(self, build_pcm, tmp_path):
        zip_path = str(tmp_path / "swig.zip")
        build_pcm._build_pcm_zip(zip_path, build_pcm.METADATA_PATH, None, "swig")
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
        assert "metadata.json" in names
        assert "plugins/__init__.py" in names
        assert "plugins/plugin.json" not in names

    def test_ipc_zip_carries_the_manifest(self, build_pcm, tmp_path):
        zip_path = str(tmp_path / "ipc.zip")
        build_pcm._build_pcm_zip(zip_path, build_pcm.METADATA_PATH, None, "ipc")
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            manifest = json.loads(zf.read("plugins/plugin.json"))
        assert "plugins/ipc_entry.py" in names
        assert "plugins/requirements.txt" in names
        assert manifest["identifier"] == "com.github.jvanderberg.kicad-jlcimport"
        assert manifest["actions"][0]["entrypoint"] == "ipc_entry.py"

    def test_unknown_variant_is_rejected(self, build_pcm, tmp_path):
        with pytest.raises(ValueError, match="unknown variant"):
            build_pcm._build_pcm_zip(str(tmp_path / "x.zip"), build_pcm.METADATA_PATH, None, "nope")


class TestMain:
    def test_builds_both_packages_and_one_packages_json(self, build_pcm, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "sys.argv",
            ["build_pcm.py", "--tag", "v9.9.9", "--github-repo", "me/repo", "--output-dir", str(tmp_path)],
        )
        build_pcm.main()

        swig_zip = tmp_path / "JLCImport-v9.9.9.zip"
        ipc_zip = tmp_path / "JLCImport-v9.9.9-ipc.zip"
        assert swig_zip.is_file() and ipc_zip.is_file()

        packages = json.loads((tmp_path / "packages.json").read_text())
        versions = packages["packages"][0]["versions"]
        assert [v["runtime"] for v in versions] == ["swig", "ipc"]
        assert all(v["version"] == "9.9.9" for v in versions)
        assert versions[1]["download_url"].endswith("JLCImport-v9.9.9-ipc.zip")

        with zipfile.ZipFile(swig_zip) as zf:
            assert json.loads(zf.read("metadata.json"))["versions"][0]["version"] == "9.9.9"

    def test_one_variant_only(self, build_pcm, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "sys.argv",
            ["build_pcm.py", "--variants", "ipc", "--output-dir", str(tmp_path)],
        )
        build_pcm.main()

        assert (tmp_path / "JLCImport-dev-ipc.zip").is_file()
        assert not (tmp_path / "JLCImport-dev.zip").exists()
        packages = json.loads((tmp_path / "packages.json").read_text())
        assert [v["runtime"] for v in packages["packages"][0]["versions"]] == ["ipc"]

    def test_unknown_variant_stops_before_building(self, build_pcm, tmp_path, monkeypatch):
        monkeypatch.setattr("sys.argv", ["build_pcm.py", "--variants", "ipc,nope", "--output-dir", str(tmp_path)])
        with pytest.raises(SystemExit):
            build_pcm.main()
        assert not list(tmp_path.iterdir())
