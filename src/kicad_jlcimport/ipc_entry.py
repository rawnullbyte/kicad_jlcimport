"""Start JLCImport inside KiCad 11+ (the IPC API).

KiCad runs this file in the plugin's own virtual environment each time the
toolbar button is pressed, with ``KICAD_API_SOCKET`` and ``KICAD_API_TOKEN``
set and the plugin folder as the working directory.  The folder is named
after the package identifier (``com_github_jvanderberg_kicad-jlcimport``),
which is not a valid module name, so the package is loaded by path.
"""

import importlib.util
import os
import sys
from pathlib import Path

PACKAGE = "kicad_jlcimport"
PLUGIN_DIR = Path(__file__).resolve().parent


def load_package(folder: Path = PLUGIN_DIR):
    """Import the plugin folder as the ``kicad_jlcimport`` package."""
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]

    spec = importlib.util.spec_from_file_location(
        PACKAGE, folder / "__init__.py", submodule_search_locations=[str(folder)]
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = package
    try:
        spec.loader.exec_module(package)
    except BaseException:
        del sys.modules[PACKAGE]
        raise
    return package


def main() -> int:
    # Running a file puts its folder first on sys.path; here that would shadow
    # the package's own submodules with the top-level folders next to it.
    if sys.path and Path(sys.path[0] or os.curdir).resolve() == PLUGIN_DIR:
        del sys.path[0]

    load_package()

    from kicad_jlcimport.ipc.entry import run

    return run()


if __name__ == "__main__":
    sys.exit(main())
