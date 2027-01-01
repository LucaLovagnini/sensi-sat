"""The list of the source files behind the maps, for the repository: docs/figures/data/downloads.csv.

The downloads themselves are not in git (about 13 GiB, and the cadastre's licence does not let us
pass its files on). The list says which files they were: source, size, SHA-256 (a fingerprint of
the content: another file has another one), date, address, and whether that address still gives the
same file to somebody who asks for it later.

    python scripts/list_downloads.py            # add the new files: after every download
    python scripts/list_downloads.py --check    # exit 1 if a listed file here has another content

    python scripts/list_downloads.py --replace catastro    # a new edition took the place of the old

**The list is a record.** It grows when there is a new file, and a line changes only when somebody
says so. So it holds the same on every computer:

- a listed file that is not here stays in the list. A computer with a few of the sources cannot make
  the list shorter. To take a line out, delete it in the file;
- a listed file that is here must have the listed content. If it has another one, the script stops and writes
  nothing, because only a person knows if the file is damaged or a new edition. For a new edition,
  `--replace` with the name of its folder writes the lines of the files that are here again;
- a file with the listed content keeps its line, whatever date this computer has for it;
- a file that is not listed is added, and `--check` only mentions it. So a release that was saved to
  be compared can stand beside the one in use.

The package keeps its own record of each computer, data/raw/manifest.json, which is not in git. New
lines are copied from there, the newest entry of each file, because a source can move to another
address. Added are the files that no code downloaded: the archives that come from behind an account,
and the answers of OpenStreetMap. Their address is the page that they come from, and their date is
the one of the file on disk, which is what `date_from` says.

`tests/test_list_downloads.py` compares the listed files that are here with the list, so
`scripts/publish.py` does too, and the list with what the code says that the build reads.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import config, download  # noqa: E402
from sensisat.zones import NOMINATIM, OVERPASS  # noqa: E402

LIST = config.FIGURES / "data" / "downloads.csv"
COLUMNS = ["source", "file", "bytes", "sha256", "date", "date_from", "address", "same_file_again"]

VERSIONED = "yes: the address names one version"
REPLACED = "no: the address has no date, and a new edition takes the place of the old one"
BY_HAND = "not by a program: it needs an account, and we do not know if a new order gives the same file"
OSM = "no: it gives the map of the day, and volunteers change that map all the time"

#: Every folder of data/raw: what it holds, and whether the same files can be had again.
SOURCES = {
    "catastro": ("Spanish cadastre, INSPIRE Buildings", REPLACED),
    "corine": ("CORINE Land Cover 2018, Spain", BY_HAND),
    "enp": ("Protected areas, Gobierno de Canarias", REPLACED),
    "ghsl": ("GHSL GHS-BUILT-S R2023A", VERSIONED),
    "gisa": ("GISA v1", VERSIONED),
    "gisa_new": ("GISA-new", VERSIONED),
    "gisd30": ("GISD30", VERSIONED),
    "hisdac_es": ("HISDAC-ES", VERSIONED),
    "hrl": ("Copernicus Impervious Built-Up and Imperviousness", BY_HAND),
    "mapa_cultivos": ("Mapa de Cultivos, Gobierno de Canarias", REPLACED),
    "osm": ("OpenStreetMap roads, through Geofabrik", OSM),
    "pcg10": ("Global-PCG-10", VERSIONED),
    "wsf2015": ("WSF 2015", VERSIONED),
    "wsf2019": ("WSF 2019", VERSIONED),
    "wsf_evolution": ("WSF Evolution", VERSIONED),
    "wsf_tracker": ("WSF Tracker", "no: the producer deletes each release when the next one comes out"),
}
OUTLINES = "OpenStreetMap outlines: islands, protected places, roads and buildings in them"

#: What no code downloaded into data/raw, and the page that it comes from.
BY_HAND_FILES = {
    "corine/*.zip": "https://centrodedescargas.cnig.es",
    "hrl/*.zip": "https://land.copernicus.eu",
    "osm/*.pbf": "https://download.geofabrik.de/africa/canary-islands.html",
}


def _name(path: Path) -> str:
    """As the record writes it, from the top of the repository: never a path of this computer."""
    return path.relative_to(config.RAW.parent.parent).as_posix()


def _path(name: str) -> Path:
    return config.RAW.parent.parent / name


def folder_of(name: str) -> str:
    """The folder that says which source a listed file belongs to: "catastro", or "zones"."""
    parts = name.split("/")
    return parts[2] if parts[1] == "raw" else parts[1]


def listed() -> dict[str, dict]:
    """The list on file, by the name of each file."""
    if not LIST.exists():
        return {}
    with LIST.open(newline="") as fh:
        return {row["file"]: row for row in csv.DictReader(fh)}


def here() -> dict[str, dict]:
    """The source files on this computer: the address of each, and its entry in the record of the
    downloads if it has one. Nothing is read from the files."""
    newest: dict[str, dict] = {}
    for entry in download._load_manifest().values():
        if entry["path"] not in newest or entry["downloaded_at"] > newest[entry["path"]]["downloaded_at"]:
            newest[entry["path"]] = entry
    found = {name: {"address": entry["url"], "entry": entry} for name, entry in newest.items() if _path(name).exists()}
    by_hand = [(path, address) for pattern, address in BY_HAND_FILES.items() for path in config.RAW.glob(pattern)]
    by_hand += [(path, OVERPASS if "infra" in path.name or "roads" in path.name else NOMINATIM)
                for path in config.ZONES.glob("*.geojson")]
    for path, address in by_hand:
        found.setdefault(_name(path), {"address": address, "entry": None})
    return found


def line(name: str, address: str, entry: dict | None) -> dict:
    """A new line of the list, for a file that is here."""
    path, folder = _path(name), folder_of(name)
    if folder != "zones" and folder not in SOURCES:
        raise SystemExit(f"{name} is of a source that is not in SOURCES: name it in scripts/list_downloads.py")
    source, again = (OUTLINES, OSM) if folder == "zones" else SOURCES[folder]
    content = download._sha256(path)
    if entry and entry["sha256"] != content:
        raise SystemExit(f"{name} is not the file that the record of the downloads names")
    date = entry["downloaded_at"][:10] if entry else time.strftime("%Y-%m-%d", time.localtime(path.stat().st_mtime))
    return {"source": source, "file": name, "bytes": str(path.stat().st_size), "sha256": content, "date": date,
            "date_from": "the record of the downloads" if entry else "the file on disk",
            "address": address, "same_file_again": again}


def changed(rows: dict[str, dict]) -> list[str]:
    """The listed files that are here with another content."""
    return [name for name, row in rows.items() if _path(name).exists() and download._sha256(_path(name)) != row["sha256"]]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--check", action="store_true", help="write nothing; exit 1 if a listed file here has another content")
    what.add_argument("--replace", nargs="+", default=[], metavar="FOLDER", choices=[*SOURCES, "zones"],
                      help="write the lines of this source again, from the files that are here")
    args = ap.parse_args()
    rows, files = listed(), here()
    new = [name for name in files if name not in rows]
    absent = [name for name in rows if not _path(name).exists()]
    other = [name for name in changed(rows) if folder_of(name) not in args.replace]
    unknown = sorted(p.name for p in config.RAW.iterdir() if p.is_dir() and p.name not in SOURCES)
    if unknown:
        print(f"  Folders of data/raw that this script does not know, so nothing of them is listed unless a program downloaded it: {', '.join(unknown)}")
    if absent:
        print(f"  {len(absent)} of the {len(rows)} listed files are not here. They stay in the list")
    if other:
        print("  Listed with another content than the files here have:", *(f"    {name}" for name in other),
              "  If a file is damaged, put the right one back. If this is a new edition, and the maps are made from it:",
              f"    python scripts/list_downloads.py --replace {' '.join(sorted({folder_of(n) for n in other}))}", sep="\n")
        return 1
    if args.check:
        if new:
            print("  Not in the list yet (python scripts/list_downloads.py adds them):", *(f"    {name}" for name in new), sep="\n")
        print(f"  the {len(rows) - len(absent)} listed files that are here have the listed content")
        return 0
    again = [name for name in files if name in rows and folder_of(name) in args.replace]
    rows |= {name: line(name, **files[name]) for name in new + again}
    with LIST.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(rows.values(), key=lambda r: (r["source"], r["file"])))
    print(f"  {len(new)} files added, {len(again)} written again: {len(rows)} in docs/figures/data/{LIST.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
