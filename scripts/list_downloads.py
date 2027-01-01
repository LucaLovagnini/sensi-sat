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
  `--replace` with the name of its folder writes the lines of the files that have changed again;
- a file with the listed content keeps its line, whatever date this computer has for it. The
  exception is `--replace catastro`. The cadastre's licence asks for the date of access, and
  `catalog.access_dates` takes the latest day in the record of the downloads, also when a file came
  again with the same content. So all its files that are here and in that record are written again,
  with the dates of the record, and the latest date in the list is the one that the maps state;
- a file that is not listed is added, and `--check` only mentions it. So a release that was saved to
  be compared can stand beside the one in use.

The package keeps its own record of each computer, data/raw/manifest.json, which is not in git. New
lines are copied from there, the newest entry of each file, because a source can move to another
address. Added are the files that no code downloaded: the archives that come from behind an account,
and the answers of OpenStreetMap. Their address is the page that they come from, and their date is
the one of the file on disk, which is what `date_from` says. So is the date of a changed file that
was copied here without its record; it keeps the listed address, the last one known.

`scripts/publish.py` makes the same comparison before it assembles the data, and refuses if a listed
file has another content. The tests do not: OpenStreetMap and the cadastre change, so the files of
somebody who downloads them today are others, and nothing is wrong with their copy of the code. The tests look only if
everything that the code says the build reads is listed.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import config, download  # noqa: E402
from sensisat.catalog import ACCESS_DATE_SOURCES  # noqa: E402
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


def _moment(entry: dict) -> datetime:
    """When a file was downloaded. The text of two times cannot be compared: each is in the clock of
    its day, and that changes in spring and autumn. WSF Tracker's files have only a day, which is taken
    as its first moment here."""
    moment = datetime.fromisoformat(entry["downloaded_at"])
    return moment if moment.tzinfo else moment.astimezone()


def here(rows: dict[str, dict]) -> dict[str, dict]:
    """The source files on this computer, those listed in `rows` and others: the address of each, and
    its entry in the record of the downloads if it has one. Nothing is read from the files."""
    newest: dict[str, dict] = {}
    for entry in download._load_manifest().values():
        if entry["path"] not in newest or _moment(entry) > _moment(newest[entry["path"]]):
            newest[entry["path"]] = entry
    found = {name: {"address": entry["url"], "entry": entry} for name, entry in newest.items() if _path(name).exists()}
    by_hand = [(path, address) for pattern, address in BY_HAND_FILES.items() for path in config.RAW.glob(pattern)]
    by_hand += [(path, OVERPASS if "infra" in path.name or "roads" in path.name else NOMINATIM)
                for path in config.ZONES.glob("*.geojson")]
    by_hand += [(_path(name), row["address"]) for name, row in rows.items() if _path(name).exists()]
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
        raise SystemExit(f"{name} is not the file that the record of the downloads names. Do not delete it. Put a saved copy "
                         f"of the right file in its place. Can it be downloaded again? {again}")
    date = entry["downloaded_at"][:10] if entry else time.strftime("%Y-%m-%d", time.localtime(path.stat().st_mtime))
    return {"source": source, "file": name, "bytes": str(path.stat().st_size), "sha256": content, "date": date,
            "date_from": "the record of the downloads" if entry else "the file on disk",
            "address": address, "same_file_again": again}


def compare(rows: dict[str, dict], files: dict[str, dict], replacing: tuple[str, ...] = ()) -> bool:
    """Has every listed file that is here the listed content? Says what to do if one has not, and
    which files are not listed. A source in `replacing` may be another one."""
    absent = [name for name in rows if not _path(name).exists()]
    differ = [name for name, row in rows.items() if name not in absent and download._sha256(_path(name)) != row["sha256"]]
    other = [name for name in differ if folder_of(name) not in replacing]
    unknown = sorted(p.name for p in config.RAW.iterdir() if p.is_dir() and p.name not in SOURCES)
    if unknown:
        print("  Folders of data/raw that scripts/list_downloads.py does not know. Of them it lists only what a program "
              f"downloaded: {', '.join(unknown)}")
    if absent:
        print(f"  {len(absent)} of the {len(rows)} listed files are not here. They stay in the list")
    if new := [name for name in files if name not in rows]:
        print("  Not in the list yet (python scripts/list_downloads.py adds them):", *(f"    {name}" for name in new), sep="\n")
    if other:
        print("  Listed with another content than the files here have:", *(f"    {name}" for name in other),
              "  If a file is damaged, put the right one back. If this is another edition, and the maps are made from it:",
              f"    python scripts/list_downloads.py --replace {' '.join(sorted({folder_of(n) for n in other}))}", sep="\n")
        return False
    print(f"  {len(rows) - len(absent) - len(differ)} listed files are here, with the listed content")
    if differ:
        print(f"  {len(differ)} more are here with another content, of what is to be replaced: {', '.join(replacing)}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--check", action="store_true", help="write nothing; exit 1 if a listed file here has another content")
    what.add_argument("--replace", nargs="+", default=[], metavar="FOLDER", choices=[*SOURCES, "zones"],
                      help="a new edition of this source: write the lines of its changed files again")
    args = ap.parse_args()
    rows = listed()
    files = here(rows)
    if not compare(rows, files, tuple(args.replace)):
        return 1
    if args.check:
        return 0
    new = [name for name in files if name not in rows]
    dated_together = tuple(ACCESS_DATE_SOURCES.values())
    again = [name for name in files if name in rows and folder_of(name) in args.replace
             and (download._sha256(_path(name)) != rows[name]["sha256"]
                  or (name.startswith(dated_together) and files[name]["entry"]))]
    rows |= {name: line(name, **files[name]) for name in new + again}
    with LIST.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(rows.values(), key=lambda r: (r["source"], r["file"])))
    print(f"  {len(new)} files added, {len(again)} written again: {len(rows)} in docs/figures/data/{LIST.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
