"""KiCad version constants and format helpers.

Encapsulates the differences between KiCad 8, 9, 10, and 11 file formats so
that writers and library management code can target any supported version
cleanly.

Development builds of KiCad announce themselves as ``<next major - 1>.99``
(KiCad 10.99 leads to KiCad 11): they write the file formats of the release
they lead to, but keep their own version directory (``10.99``, not ``11.0``),
so :func:`version_dir_name` prefers the directory of the KiCad we are running
inside over the one implied by the format generation.
"""

from typing import Optional, Tuple

# Supported major versions
KICAD_V8 = 8
KICAD_V9 = 9
KICAD_V10 = 10
KICAD_V11 = 11
DEFAULT_KICAD_VERSION = KICAD_V10
SUPPORTED_VERSIONS = (KICAD_V8, KICAD_V9, KICAD_V10, KICAD_V11)

# Minor version at which KiCad starts announcing the next major release.
_DEV_SERIES_MINOR = 90

# S-expression version stamps per major KiCad version
_SYMBOL_FORMAT_VERSIONS = {
    KICAD_V8: "20231120",
    KICAD_V9: "20241209",
    KICAD_V10: "20241209",
    KICAD_V11: "20261123",
}

_FOOTPRINT_FORMAT_VERSIONS = {
    KICAD_V8: "20240108",
    KICAD_V9: "20241229",
    KICAD_V10: "20241229",
    KICAD_V11: "20261031",
}

# The version directory of the KiCad this code runs inside, once known
# (e.g. "10.99").  Set by the IPC entry point, or read from pcbnew.
_running_version = None  # type: Optional[str]


def parse_kicad_version(text: str) -> Optional[Tuple[int, int, int]]:
    """Parse a KiCad version string into ``(major, minor, patch)``.

    Accepts what ``pcbnew.Version()`` and the IPC API return: ``"9.0.1"``,
    ``"(9.0.1)"``, ``"10.99.0-unknown"``, ``"10.0.6-0-gcaf7377e9c"``.
    Returns None when nothing version-like is in *text*.
    """
    cleaned = (text or "").strip().strip("()").strip()
    if not cleaned:
        return None

    parts = cleaned.split(".")
    numbers = []
    for part in parts[:3]:
        # Drop "-unknown", "-0-gabc", "+build" and the like
        digits = part.split("-")[0].split("+")[0].strip()
        if not digits.isdigit():
            return None
        numbers.append(int(digits))

    while len(numbers) < 3:
        numbers.append(0)

    return (numbers[0], numbers[1], numbers[2])


def release_series(major: int, minor: int) -> int:
    """The major release a version belongs to: ``10.99`` -> ``11``."""
    return major + 1 if minor >= _DEV_SERIES_MINOR else major


def kicad_version_from_parts(major: int, minor: int) -> int:
    """Map a KiCad version to the format generation this plugin writes.

    Versions newer than the newest supported one use the newest supported
    generation: an older stamp is always readable, a newer one is not.
    """
    generation = release_series(major, minor)
    if generation in SUPPORTED_VERSIONS:
        return generation
    if generation > SUPPORTED_VERSIONS[-1]:
        return SUPPORTED_VERSIONS[-1]
    return DEFAULT_KICAD_VERSION


def set_running_version(version: Optional[str]) -> None:
    """Record the KiCad version this process is talking to (``"10.99.0"``).

    Called by the IPC entry point, which has no pcbnew to ask.
    """
    global _running_version

    parsed = parse_kicad_version(version or "")
    _running_version = f"{parsed[0]}.{parsed[1]}" if parsed else None


def running_version_string() -> Optional[str]:
    """The ``major.minor`` of the KiCad this code runs inside, or None.

    Outside KiCad (CLI, TUI, tests) this is None and callers fall back to the
    version directory implied by the target version.
    """
    if _running_version is not None:
        return _running_version

    try:
        import pcbnew
    except Exception:
        return None

    try:
        parsed = parse_kicad_version(pcbnew.Version())
    except Exception:
        return None

    return f"{parsed[0]}.{parsed[1]}" if parsed else None


def validate_kicad_version(version: int) -> int:
    """Validate and return a KiCad major version number.

    Raises ValueError if the version is not supported.
    """
    if version not in SUPPORTED_VERSIONS:
        raise ValueError(f"Unsupported KiCad version: {version}. Supported: {SUPPORTED_VERSIONS}")
    return version


def symbol_format_version(kicad_version: int = DEFAULT_KICAD_VERSION) -> str:
    """Return the symbol library format version string for a KiCad version."""
    return _SYMBOL_FORMAT_VERSIONS[kicad_version]


def footprint_format_version(kicad_version: int = DEFAULT_KICAD_VERSION) -> str:
    """Return the footprint format version string for a KiCad version."""
    return _FOOTPRINT_FORMAT_VERSIONS[kicad_version]


def has_generator_version(kicad_version: int = DEFAULT_KICAD_VERSION) -> bool:
    """Whether the format includes a (generator_version ...) field."""
    return kicad_version >= KICAD_V9


def has_embedded_fonts(kicad_version: int = DEFAULT_KICAD_VERSION) -> bool:
    """Whether the footprint format includes (embedded_fonts no)."""
    return kicad_version >= KICAD_V9


# Directory version strings used in KiCad's data/config paths
_DIR_VERSION_NAMES = {
    KICAD_V8: "8.0",
    KICAD_V9: "9.0",
    KICAD_V10: "10.0",
    KICAD_V11: "11.0",
}


def version_dir_name(kicad_version: int = DEFAULT_KICAD_VERSION) -> str:
    """Return the directory version string (e.g. '8.0', '9.0') for path construction.

    Inside KiCad the directory of the running version wins when it writes the
    same file formats, so that a KiCad 10.99 development build uses its own
    ``10.99`` settings and library directories rather than ``11.0``.
    """
    running = running_version_string()
    if running:
        parsed = parse_kicad_version(running)
        if parsed:
            generation = release_series(parsed[0], parsed[1])
            if generation == kicad_version or (kicad_version == SUPPORTED_VERSIONS[-1] and generation >= kicad_version):
                return running

    return _DIR_VERSION_NAMES[kicad_version]


def detect_kicad_version_from_pcbnew() -> int:
    """Try to detect the KiCad major version from the pcbnew module.

    Returns the major version number, or DEFAULT_KICAD_VERSION if detection
    fails.
    """
    try:
        import pcbnew

        parsed = parse_kicad_version(pcbnew.Version())
    except Exception:
        return DEFAULT_KICAD_VERSION

    if parsed:
        return kicad_version_from_parts(parsed[0], parsed[1])

    return DEFAULT_KICAD_VERSION
