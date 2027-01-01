"""The list of the source files behind the maps, for the repository: docs/figures/data/downloads.csv.

The downloads themselves are not in git (about 13 GiB, and the cadastre's licence does not let us
pass its files on). The list says which files they were: source, size, SHA-256 (a fingerprint of
the content: another file has another one), date, address, and whether that address still gives the
same file to somebody who asks for it later.

    python scripts/list_downloads.py            # write the list again: after every download
    python scripts/list_downloads.py --check    # exit 1 if the list on file says something else

The package keeps its own record, data/raw/manifest.json, and goes on reading and writing that one.
It is not in git. This script copies it, and adds the files that no code downloaded: the archives
that come from behind an account, and the answers of OpenStreetMap. Their address is the page that
they come from, and their date is the one of the file on disk, which is what `date_from` says.

It reads every file again, and stops if one is missing, is not the one in the record, or belongs to
a source that is not named below. `tests/test_list_downloads.py` runs the check wherever there are
downloads, so `scripts/publish.py` does too: a list that was forgotten stops the next publication.
"""

from __future__ import annotations

import argparse
import csv
import io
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


def _on_disk(path: Path, source: str, address: str, again: str) -> dict:
    return {"source": source, "file": _name(path), "bytes": path.stat().st_size, "sha256": download._sha256(path),
            "date": time.strftime("%Y-%m-%d", time.localtime(path.stat().st_mtime)), "date_from": "the file on disk",
            "address": address, "same_file_again": again}


def rows(listed: dict[str, dict]) -> list[dict]:
    """The list as it should be now. `listed` is the one on file, by file name: a file that has not
    changed keeps the date given there, because a copy to another disk can move the one on disk."""
    unknown = sorted(p.name for p in config.RAW.iterdir() if p.is_dir() and p.name not in SOURCES)
    if unknown:
        raise SystemExit(f"data/raw has a source that is not in SOURCES: {', '.join(unknown)}. Name it in {__file__}")
    out = []
    for entry in download._load_manifest().values():
        path = config.RAW.parent.parent / entry["path"]
        if not path.exists():
            raise SystemExit(f"{entry['path']} is in the record of the downloads and not on disk")
        if download._sha256(path) != entry["sha256"]:
            raise SystemExit(f"{entry['path']} is not the file that the record of the downloads names")
        source, again = SOURCES[path.relative_to(config.RAW).parts[0]]
        out.append({"source": source, "file": entry["path"], "bytes": entry["bytes"], "sha256": entry["sha256"],
                    "date": entry["downloaded_at"][:10], "date_from": "the record of the downloads",
                    "address": entry["url"], "same_file_again": again})
    for pattern, address in BY_HAND_FILES.items():
        out += [_on_disk(path, SOURCES[pattern.split("/")[0]][0], address, SOURCES[pattern.split("/")[0]][1])
                for path in sorted(config.RAW.glob(pattern))]
    for path in sorted(config.ZONES.glob("*.geojson")):
        from_overpass = "infra" in path.name or "roads" in path.name
        out.append(_on_disk(path, OUTLINES, OVERPASS if from_overpass else NOMINATIM, OSM))
    for row in out:
        before = listed.get(row["file"])
        if row["date_from"] == "the file on disk" and before and before["sha256"] == row["sha256"]:
            row["date"] = before["date"]
    return sorted(out, key=lambda r: (r["source"], r["file"], r["address"]))


def as_text(table: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return out.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if the list on file is not this one")
    args = ap.parse_args()
    if not download.MANIFEST.exists():
        raise SystemExit("no downloads here: data/raw/manifest.json is missing, and the list on file stays as it is")
    now = LIST.read_text() if LIST.exists() else ""
    table = rows({r["file"]: r for r in csv.DictReader(io.StringIO(now))})
    text = as_text(table)
    if args.check:
        if text == now:
            print(f"  the list of downloads is current: {len(table)} files")
            return 0
        old, new = set(now.splitlines()), set(text.splitlines())
        print("  STALE: docs/figures/data/downloads.csv is not what is in data/raw. Run python scripts/list_downloads.py",
              *(f"    - {line}" for line in sorted(old - new)), *(f"    + {line}" for line in sorted(new - old)), sep="\n")
        return 1
    LIST.write_text(text)
    print(f"  {len(table)} files of {len({r['source'] for r in table})} sources -> docs/figures/data/{LIST.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
