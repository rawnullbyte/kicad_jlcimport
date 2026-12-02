# JLCImport

A KiCad plugin that imports LCSC/JLCPCB parts (symbol, footprint and 3D model) into your project or global library, and writes the files for a JLCPCB assembly order.

- Search parts with stock and Basic/Extended filters, on JLCPCB's global catalog or China's SZLCSC, and import them in one step.
- Use a footprint from your KiCad libraries instead of JLC's, when one has the same pads ([details](docs/usage.md#using-a-kicad-library-footprint-instead-of-jlcs)).
- Write the Gerbers, BOM and placement (CPL) file for JLCPCB assembly, with stock checked and rotations solved for each part.
- Works as a KiCad plugin, a CLI and a desktop GUI, with KiCad 8, 9, 10 and 11 (including 10.99 development builds).

![Search and details](images/search_results.png)

## Install

1. In KiCad, open **Tools > Plugin and Content Manager**.
2. In the repository settings, add `https://github.com/rawnullbyte/kicad_jlcimport/releases/latest/download/repository.json`.
3. Refresh the repositories and install **JLCImport**.

Or install `JLCImport-vX.X.X.zip` (not "Source code") from [Releases](https://github.com/rawnullbyte/kicad_jlcimport/releases) with **Install from File**.

KiCad 11 and later run plugins as separate processes over the IPC API, so they get `JLCImport-vX.X.X-ipc.zip` instead. The Plugin and Content Manager picks the right one; on **Install from File**, take the `-ipc` archive for KiCad 11 and `JLCImport-v0.X.X.zip` for KiCad 8-10. The two packages share the release tag but not the version number: KiCad 11 gets `1.x`, KiCad 8-10 get the same minor and patch on the `0.x` line, because the Plugin and Content Manager looks a package's runtime up by version. That package needs the `kicad-python` client, which KiCad installs for it on first load (Preferences > Plugins sets the Python interpreter; the download needs an internet connection).

## Import a part

Open **PCB Editor > Tools > External Plugins > JLCImport**, search for a part, choose the Project or Global library, and click **Import**. If this creates `sym-lib-table` or `fp-lib-table` for the first time, reopen the project once.

## JLCPCB production files

On the **Production Files** tab, set the number of boards and click **Check JLCPCB**. Every part is looked up at JLCPCB (stock, Basic/Extended, price), and its rotation and position are solved against JLCPCB's own footprint. The summary lists the order, the fees, how well each placement solved, and any problems. **Generate** writes these files to `<project>/production/`:

| File | Contents |
| --- | --- |
| `<board>-gerbers.zip` | Gerbers and drill files (also left unzipped in `gerbers/`) |
| `<board>-bom.csv` | BOM: comment, designators, footprint, LCSC part number |
| `<board>-cpl.csv` | Placements: designator, position, rotation, side |
| `<board>-report.txt` | The check: summary, errors and warnings, and every part's stock and placement |

Before ordering, check the parts the report warns about in JLCPCB's placement preview. To correct a part for good, add a `JLCPCB Rotation Offset` or `JLCPCB Position Offset` field to its footprint. `jlcimport-cli production` does the same from a saved board, with `--json` for scripts. See the [production export guide](docs/production-export.md).

## CLI and GUI

```bash
jlcimport-cli search "100nF 0402" -t basic
jlcimport-cli import C427602 -p /path/to/project
jlcimport-cli production board.kicad_pcb -n 10
jlcimport-gui -p /path/to/project
```

On KiCad 8-10 the plugin needs no extra Python packages: it runs inside KiCad on `pcbnew`. On KiCad 11 the plugin process needs `kicad-python`, which KiCad installs from the package's `requirements.txt`. The GUI needs `wxPython` (`pip install -e '.[gui]'`). For development, run `source install.sh` (macOS/Linux) or `. .\install.ps1` (Windows) to set up the environment. On KiCad 8-10, link `src/kicad_jlcimport` into KiCad's plugin directory; on KiCad 11, run `python tools/build_pcm.py --install`, which installs the package (manifest, entry point and `requirements.txt`) the way the Plugin and Content Manager does, into `com_github_jvanderberg_kicad-jlcimport`.

Settings (the library name, project or global destination, a custom global library folder and the search region) are kept in `jlcimport.json` in KiCad's config directory and shared by the plugin, GUI and CLI ([locations](docs/usage.md#configuration-file)).

On Windows with KiCad 9, symbol preview can fail if `wx.svg._nanosvg` is missing; see [fixes/README.md](fixes/README.md).

## Recent Updates

- `v1.8.2`: imported symbols no longer look like a wall of "Unspecified" — EasyEDA stores no pin types, so power, ground, no-connect and exposed-pad pins are now inferred from their names (and passives from the reference prefix). The hidden properties (footprint, datasheet, description, keywords, LCSC, manufacturer) are laid out one per line instead of stacked at the symbol's centre, where KiCad's symbol editor draws them all on top of each other.
- `v1.8.1`: the plugin also appears in the **schematic editor**'s External Plugins menu, where it opens on the project (import only, since there is no board to export); KiCad 11's plugins are per-editor, so before this it only showed up in the PCB editor. The visual comparison CI no longer installs the 3 GB of KiCad libraries it never used.
- `v1.8.0`: KiCad 11 support through the IPC API, which also covers 10.99 development builds (they write the KiCad 11 file formats). Releases now ship two packages: the IPC one (`v1.8.0`) for KiCad 11, and the SWIG one for KiCad 8-10, versioned on the 0.x line (`v0.8.0`) so KiCad's Plugin and Content Manager can tell the two apart.
- `v1.7.1`: standalone CLI/GUI binaries now verify TLS against the OS trust store, fixing certificate errors on machines without the build's OpenSSL path; the bundled CA certificates are used only inside KiCad.
- `v1.7.0`: JLCPCB production export (Gerbers, BOM, CPL) with a placement solver, available from the plugin and CLI; 3D models placed from EasyEDA's outline; safer library writes and name validation.
- `v1.6.7`: snap tiny EasyEDA rounding errors to metric/imperial grids, keeping exact mil values.
- `v1.6.5`: fall back to the LCSC product page URL when JLCPCB's search omits it.
- `v1.6.4`: follow KiCad 10's chained (`Table`) fp-lib-tables in the footprint browser.
- `v1.4.0`: KiCad footprint browser with live preview, footprint/3D model renaming, KiCad library footprint reuse.
- `v1.2.10`: Python 3.9 fix in library handling.
- `v1.2.9`: non-modal plugin dialog, multi-unit symbols.
- `v1.2.8`: sturdier SVG path parsing.

## Documentation

- [Usage guide](docs/usage.md)
- [JLCPCB production export](docs/production-export.md)
- [3D models](docs/3d-models.md)
- [Architecture](docs/architecture.md)
- [Upstream project](https://github.com/jvanderberg/kicad_jlcimport), the original plugin this fork follows

## License

[MIT](LICENSE)
