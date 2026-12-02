#!/usr/bin/env python3
"""Build PCM ZIP + repository metadata for local testing and tagged releases.

Two packages come out of one source tree, because KiCad runs plugins two ways:

    swig   KiCad 8-10, in-process through pcbnew
    ipc    KiCad 11+, a separate process on the kicad-python client

The IPC zip carries ``plugin.json``, ``ipc_entry.py`` and ``requirements.txt``;
the SWIG zip must not, or a KiCad 8-10 install would also register the IPC
action.  Both entries point at the same version in ``packages.json``, and the
Plugin and Content Manager picks the one its runtime supports.

Local dev defaults:
    python tools/build_pcm.py
    python tools/build_pcm.py --install

Release usage:
    python tools/build_pcm.py --tag v1.2.10 --github-repo owner/repo --output-dir .
"""

import argparse
import copy
import hashlib
import json
import os
import shutil
import time
import zipfile
from typing import Dict, Iterable, Optional, Tuple

SCHEMA_URL = "https://go.kicad.org/pcm/schemas/v1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "src", "kicad_jlcimport")
METADATA_PATH = os.path.join(ROOT, "metadata.json")
DIST_DIR = os.path.join(ROOT, "dist")
RESOURCES_DIR = os.path.join(ROOT, "resources")

VARIANTS = ("swig", "ipc")

# Files that make the plugin an IPC plugin.  Kept out of the SWIG zip.
IPC_ONLY_FILES = ("plugin.json", "ipc_entry.py", "requirements.txt")


def _normalize_tag(tag: str) -> str:
    if tag.startswith("refs/tags/"):
        return tag[len("refs/tags/") :]
    return tag


def _version_from_tag(tag: str) -> str:
    normalized = _normalize_tag(tag)
    return normalized[1:] if normalized.startswith("v") else normalized


def _json_bytes(doc: Dict) -> bytes:
    return (json.dumps(doc, indent=2) + "\n").encode("utf-8")


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _read_metadata(path: str) -> Dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: str, doc: Dict) -> None:
    with open(path, "wb") as handle:
        handle.write(_json_bytes(doc))


def _iter_source_files(src_dir: str, variant: str = "ipc") -> Iterable[Tuple[str, str]]:
    for dirpath, dirnames, filenames in os.walk(src_dir):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for filename in filenames:
            if filename.endswith((".pyc", ".pyo")):
                continue
            if variant == "swig" and filename in IPC_ONLY_FILES:
                continue
            full_path = os.path.join(dirpath, filename)
            rel_path = os.path.relpath(full_path, src_dir)
            yield full_path, os.path.join("plugins", rel_path)


def _kicad_3rdparty_plugins() -> str:
    """Return the KiCad 3rdparty plugins directory for the current platform.

    Reuses the canonical path discovery from the main package (available when
    the venv is active).  Only called by ``--install`` / ``--print-install-dir``
    which are local-dev operations.
    """
    from kicad_jlcimport.kicad.library import _detect_kicad_version, _kicad_data_base

    base = _kicad_data_base()
    ver = _detect_kicad_version()
    return os.path.join(base, ver, "3rdparty", "plugins", "com_github_jvanderberg_kicad-jlcimport")


def _detect_runtime() -> str:
    """Which variant the KiCad on this machine runs: ``ipc`` from 11 on."""
    from kicad_jlcimport.kicad.library import _detect_kicad_version
    from kicad_jlcimport.kicad.version import parse_kicad_version, release_series

    parsed = parse_kicad_version(_detect_kicad_version())
    if parsed and release_series(parsed[0], parsed[1]) >= 11:
        return "ipc"
    return "swig"


def _release_version(template: Dict) -> str:
    """The version a release of this template is tagged with: the IPC entry's."""
    for entry in template.get("versions", []):
        if entry.get("runtime", "swig") == "ipc":
            return entry["version"]
    return template["versions"][0]["version"]


def _version_for_runtime(version: str, runtime: str) -> str:
    """The version the package for *runtime* is published under.

    KiCad's Plugin and Content Manager looks a package version's runtime up by
    its version *string*, so two entries with the same version would both be
    judged by whichever came first: give the SWIG package the same minor and
    patch on the legacy 0.x line, and the IPC package the release version.
    (KiCad 11 then sees only the IPC package, KiCad 8-10 only the SWIG one.)
    """
    if runtime != "swig":
        return version

    parts = version.split(".")
    if len(parts) < 3:
        raise ValueError(f"a release version needs three parts (got {version!r})")
    return "0." + ".".join(parts[1:])


def _release_metadata(template: Dict, version: str) -> Dict:
    """The template with each version entry set to its runtime's version."""
    metadata_doc = copy.deepcopy(template)
    versions = metadata_doc.get("versions")
    if not isinstance(versions, list) or len(versions) == 0:
        raise ValueError("metadata.json must include at least one entry in versions[]")

    for entry in versions:
        entry["version"] = _version_for_runtime(version, entry.get("runtime", "swig"))

    published = [entry["version"] for entry in versions]
    if len(set(published)) != len(published):
        raise ValueError(
            f"the SWIG and IPC packages would both be published as {published[0]}; "
            "release on the 1.x line so the legacy package can use 0.x"
        )
    return metadata_doc


def _variant_metadata(template: Dict, version: str, variant: str) -> Dict:
    """The metadata a single package archive carries.

    Only that runtime's entry, at its own version: KiCad's "Install from File"
    refuses an archive whose metadata lists more than one version, and it reads
    the runtime from the version entry it installs.
    """
    doc = copy.deepcopy(template)
    entries = [entry for entry in doc.get("versions", []) if entry.get("runtime", "swig") == variant]
    if not entries:
        raise ValueError(f"metadata.json has no entry with runtime {variant!r}")

    entry = entries[0]
    entry["version"] = _version_for_runtime(version, variant)
    doc["versions"] = [entry]
    return doc


def _build_pcm_zip(zip_path: str, metadata_doc: Dict, variant: str = "ipc") -> int:
    """Write one package archive and return its installed size.

    *metadata_doc* describes just this variant: KiCad's "Install from File"
    rejects an archive whose metadata lists more than one version.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant: {variant}")

    os.makedirs(os.path.dirname(zip_path) or ".", exist_ok=True)
    install_size = 0

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        metadata_bytes = _json_bytes(metadata_doc)
        zf.writestr("metadata.json", metadata_bytes)
        install_size += len(metadata_bytes)

        icon_path = os.path.join(RESOURCES_DIR, "icon.png")
        if os.path.isfile(icon_path):
            zf.write(icon_path, "resources/icon.png")
            install_size += os.path.getsize(icon_path)

        toolbar_icon_path = os.path.join(RESOURCES_DIR, "icon_toolbar.png")
        if os.path.isfile(toolbar_icon_path):
            zf.write(toolbar_icon_path, "plugins/icon.png")
            install_size += os.path.getsize(toolbar_icon_path)

        for full_path, archive_path in _iter_source_files(SRC_DIR, variant):
            zf.write(full_path, archive_path)
            install_size += os.path.getsize(full_path)

    return install_size


def _build_packages_json(
    release_metadata: Dict,
    downloads: Dict[str, Dict],
) -> Dict:
    """``packages.json`` for one release.

    *downloads* maps a runtime (``swig``/``ipc``) to its ``url``, ``sha256``,
    ``size`` and ``install_size``; every metadata entry whose runtime has one
    becomes a version entry in the package.
    """
    package_doc = copy.deepcopy(release_metadata)
    package_doc.pop("$schema", None)

    versions = []
    for entry in package_doc.get("versions", []):
        runtime = entry.get("runtime", "swig")
        download = downloads.get(runtime)
        if not download:
            continue
        entry = copy.deepcopy(entry)
        entry["download_url"] = download["url"]
        entry["download_sha256"] = download["sha256"]
        entry["download_size"] = download["size"]
        entry["install_size"] = download["install_size"]
        versions.append(entry)

    if not versions:
        raise ValueError("no package versions were built")

    package_doc["versions"] = versions
    return {"$schema": SCHEMA_URL, "packages": [package_doc]}


def _build_resources_zip(resources_zip_path: str, package_identifier: str) -> bool:
    os.makedirs(os.path.dirname(resources_zip_path) or ".", exist_ok=True)
    icon_path = os.path.join(RESOURCES_DIR, "icon.png")
    if not os.path.isfile(icon_path):
        return False

    with zipfile.ZipFile(resources_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(icon_path, os.path.join(package_identifier, "icon.png"))

    return True


def _build_repository_json(
    release_metadata: Dict,
    packages_url: str,
    packages_sha256: str,
    update_timestamp: int,
    resources_ref: Optional[Dict] = None,
) -> Dict:
    author = release_metadata.get("author")
    if not isinstance(author, dict):
        raise ValueError("metadata.json must include an author object")
    maintainer = {"name": author.get("name", "Unknown")}
    contact = author.get("contact")
    if isinstance(contact, dict) and contact:
        maintainer["contact"] = contact
    repository_name = f"{release_metadata.get('name', 'KiCad Add-ons')} Repository"
    repository_doc = {
        "$schema": SCHEMA_URL,
        "name": repository_name,
        "maintainer": maintainer,
        "packages": {
            "url": packages_url,
            "sha256": packages_sha256,
            "update_timestamp": update_timestamp,
        },
    }
    if resources_ref:
        repository_doc["resources"] = resources_ref
    return repository_doc


def _install(zip_path: str) -> str:
    """Extract the PCM ZIP into KiCad's 3rdparty plugins directory."""
    dest = _kicad_3rdparty_plugins()
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(dest)
    return dest


def _zip_name(tag: Optional[str], variant: str, version: Optional[str] = None) -> str:
    """File name of one package: ``JLCImport-v1.8.0-ipc.zip``, ``JLCImport-v0.8.0.zip``."""
    if tag and version:
        base = f"JLCImport-v{version}"
    elif tag:
        base = f"JLCImport-{tag}"
    else:
        base = "JLCImport-dev"
    return f"{base}.zip" if variant == "swig" else f"{base}-ipc.zip"


def _download_urls(tag: Optional[str], github_repo: Optional[str], zip_names: Dict[str, str]) -> Dict[str, str]:
    if tag and github_repo:
        return {
            variant: f"https://github.com/{github_repo}/releases/download/{tag}/{name}"
            for variant, name in zip_names.items()
        }
    return {variant: f"http://localhost:8000/{name}" for variant, name in zip_names.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build PCM ZIP and repository metadata")
    parser.add_argument("--tag", default=None, help="Release tag (example: v1.2.10)")
    parser.add_argument("--version", default=None, help="Version override (default: metadata.json version)")
    parser.add_argument("--github-repo", default=None, help="GitHub repo in owner/name format")
    parser.add_argument("--download-url", default=None, help="Override download URL in packages.json")
    parser.add_argument("--packages-url", default=None, help="Override packages URL in repository.json")
    parser.add_argument("--resources-url", default=None, help="Override resources URL in repository.json")
    parser.add_argument("--zip-name", default=None, help="Override the generated SWIG ZIP filename")
    parser.add_argument("--output-dir", default=DIST_DIR, help="Directory for generated assets")
    parser.add_argument("--metadata", default=METADATA_PATH, help="Path to metadata.json template")
    parser.add_argument(
        "--variants",
        default=",".join(VARIANTS),
        help="Comma-separated runtimes to package: swig, ipc, or both (default)",
    )
    parser.add_argument(
        "--install",
        nargs="?",
        const="auto",
        choices=("auto",) + VARIANTS,
        help="Install the built ZIP into KiCad's 3rdparty dir (auto picks by KiCad version)",
    )
    parser.add_argument(
        "--print-install-dir", action="store_true", help="Print KiCad plugin install directory and exit"
    )
    args = parser.parse_args()

    if args.print_install_dir:
        print(_kicad_3rdparty_plugins())
        return

    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    unknown = [v for v in variants if v not in VARIANTS]
    if unknown or not variants:
        parser.error(f"--variants must list some of {', '.join(VARIANTS)}")

    tag = _normalize_tag(args.tag) if args.tag else None
    template_metadata = _read_metadata(args.metadata)
    # The IPC entry carries the release version; the SWIG one is derived from it
    version = args.version or (_version_from_tag(tag) if tag else _release_version(template_metadata))

    # Both runtimes are published from one tag, each under its own version.
    release_metadata = _release_metadata(template_metadata, version)
    versions = {entry.get("runtime", "swig"): entry["version"] for entry in release_metadata["versions"]}

    zip_names = {variant: _zip_name(tag, variant, versions.get(variant)) for variant in variants}
    if args.zip_name:
        zip_names["swig"] = args.zip_name

    urls = _download_urls(tag, args.github_repo, zip_names)
    if args.download_url:
        urls["swig"] = args.download_url
        if "ipc" in urls:
            urls["ipc"] = args.download_url.replace(".zip", "-ipc.zip")

    downloads = {}  # type: Dict[str, Dict]
    built = []  # type: List[str]
    for variant in variants:
        zip_path = os.path.join(args.output_dir, zip_names[variant])
        install_size = _build_pcm_zip(zip_path, _variant_metadata(template_metadata, version, variant), variant)
        downloads[variant] = {
            "url": urls[variant],
            "sha256": _sha256_file(zip_path),
            "size": os.path.getsize(zip_path),
            "install_size": install_size,
        }
        built.append(zip_path)

    packages_doc = _build_packages_json(release_metadata, downloads)
    packages_path = os.path.join(args.output_dir, "packages.json")
    _write_json(packages_path, packages_doc)

    packages_sha256 = _sha256_file(packages_path)
    if args.packages_url:
        packages_url = args.packages_url
    elif tag and args.github_repo:
        packages_url = f"https://github.com/{args.github_repo}/releases/latest/download/packages.json"
    else:
        packages_url = "http://localhost:8000/packages.json"

    update_timestamp = int(time.time())
    resources_zip_path = os.path.join(args.output_dir, "resources.zip")
    resources_ref = None
    if _build_resources_zip(resources_zip_path, release_metadata["identifier"]):
        if args.resources_url:
            resources_url = args.resources_url
        elif args.github_repo:
            resources_url = f"https://github.com/{args.github_repo}/releases/latest/download/resources.zip"
        elif args.packages_url and "/" in args.packages_url:
            resources_url = f"{args.packages_url.rsplit('/', 1)[0]}/resources.zip"
        else:
            resources_url = "http://localhost:8000/resources.zip"
        resources_ref = {
            "url": resources_url,
            "sha256": _sha256_file(resources_zip_path),
            "update_timestamp": update_timestamp,
        }

    repository_doc = _build_repository_json(
        release_metadata=release_metadata,
        packages_url=packages_url,
        packages_sha256=packages_sha256,
        update_timestamp=update_timestamp,
        resources_ref=resources_ref,
    )
    repository_path = os.path.join(args.output_dir, "repository.json")
    _write_json(repository_path, repository_doc)

    print("Prepared PCM assets:")
    for zip_path in built:
        print(f"  {zip_path}")
    print(f"  {packages_path}")
    print(f"  {repository_path}")
    if resources_ref:
        print(f"  {resources_zip_path}")
    for variant, download in downloads.items():
        print(f"{variant} package version: {versions.get(variant, version)}")
        print(f"{variant} download URL: {download['url']}")
    print(f"Packages URL in repository.json: {packages_url}")

    if args.install:
        variant = _detect_runtime() if args.install == "auto" else args.install
        if variant not in zip_names:
            parser.error(f"--install {variant} needs --variants to include {variant}")
        dest = _install(os.path.join(args.output_dir, zip_names[variant]))
        print(f"Installed the {variant} package to: {dest}")
        print("Restart KiCad to load the updated plugin.")


if __name__ == "__main__":
    main()
