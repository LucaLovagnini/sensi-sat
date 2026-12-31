"""Save our own copy of WSF Tracker: the part with the Canary Islands, one file an island.

    python scripts/fetch_wsf_tracker.py                            # the release we build from
    python scripts/fetch_wsf_tracker.py --release World_WSF_2701   # a newer one, to compare

The producer deletes each release when the next one comes out (issue #58), so the build reads
this copy and nothing else (`sensisat/datasets/wsf_tracker.py`). The copy goes to
data/raw/wsf_tracker/<release>/ with a SOURCE.json that says where it came from, and each file
into the download manifest, like every other source.

A file that is there already is kept and only checked. A release that is not the one named in
`wsf_tracker.py` is saved beside it, and no build looks at it: the script prints what would
have to change. Do that only after comparing the two releases
(`scripts/analysis_28_tracker_2607.py --releases OLD NEW`), because a release can revise the past.
The producer lists the current release at
https://github.com/mindearth/opendata/blob/main/collections/wsf/collection.json

While it works, `<island>.tif.writing` is a download that has not ended and `<island>.tif.part`
one that has. No file takes its own name before all the islands are right. Stopped at any moment,
or refused, the next run uses the `.part` files that are there and downloads only the others.

Exit codes: 0 saved and checked; 1 refused, with what to do; 2 saved, but an island could not be
checked for missing blocks, because our copy of the release we build from is not here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.errors import RasterioError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import download  # noqa: E402
from sensisat.config import ISLAND_BBOX  # noqa: E402
from sensisat.datasets import wsf_tracker as wt  # noqa: E402

#: A block where our copy has more settled squares than this cannot be empty in another release.
#: With fewer, the producer may have taken a few houses back: it is saved, and said.
FEW = 50


def part_of(path: Path) -> Path:
    return path.with_name(path.name + ".part")


def read(path: Path) -> np.ndarray:
    with rasterio.open(path) as src:
        return src.read(1)


def on_disk(island: str, release: str) -> Path | None:
    """The file with one island's values, if an earlier run left it whole."""
    path = wt.island_path(island, release)
    return next((p for p in (path, part_of(path)) if p.exists()), None)


def fetch(island: str, release: str, store) -> Path:
    """Download one island's values. The file is called `.part` only when it is whole."""
    path = wt.island_path(island, release)
    rows, cols, transform = wt.window_for(ISLAND_BBOX[island])
    values = np.asarray(store()[rows, cols])
    path.parent.mkdir(parents=True, exist_ok=True)
    writing = path.with_name(path.name + ".writing")
    with rasterio.open(writing, "w", driver="GTiff", height=values.shape[0], width=values.shape[1], count=1,
                       dtype=values.dtype.name, crs="EPSG:4326", transform=transform, compress="deflate",
                       tiled=True, blockxsize=256, blockysize=256) as dst:
        dst.write(values, 1)
    return writing.replace(part_of(path))


def empty_blocks(island: str, values: np.ndarray, known: np.ndarray, blocks: tuple[int, int]) -> list[tuple[int, str]]:
    """The blocks of the producer's store with nothing in them where our copy has something: how many
    squares it has there, and where.

    A block that the store cannot give comes back as zeros, without an error: "no settlement",
    and a hole in the map for ever once the producer has deleted the release. The blocks are counted
    from the corner of the store and not from the island's, or a missing one would lie across four
    of ours, each with something left in it.
    """
    rows, cols, _ = wt.window_for(ISLAND_BBOX[island])
    found = []
    for top in range(rows.start // blocks[0] * blocks[0], rows.stop, blocks[0]):
        for left in range(cols.start // blocks[1] * blocks[1], cols.stop, blocks[1]):
            r0, c0 = max(top - rows.start, 0), max(left - cols.start, 0)
            r1, c1 = min(top + blocks[0], rows.stop) - rows.start, min(left + blocks[1], cols.stop) - cols.start
            here = (slice(r0, r1), slice(c0, c1))
            if not values[here].any() and (n := int(np.count_nonzero(known[here]))):
                found.append((n, f"nothing is settled in rows {r0}-{r1}, columns {c0}-{c1}, where our copy has {n} squares"))
    return found


def trouble(island: str, values: np.ndarray, epochs: int) -> str | None:
    """What is wrong with one island's values by themselves, or None. An island may have nothing in
    the newest half-year: only the release as a whole must reach it."""
    rows, cols, _ = wt.window_for(ISLAND_BBOX[island])
    if values.shape != (shape := (rows.stop - rows.start, cols.stop - cols.start)):
        return f"it is {values.shape} squares, and the island's box is {shape}"
    if not values.any():
        return "it has no settlement at all"
    if values.max() > epochs:
        return f"it holds the number {values.max()}, and the release ends at {epochs}"
    return None


def refuse(release: str, wrong: dict[str, str], files: dict[str, Path], whole: str | None) -> int:
    """Say what is wrong and what to do. Of the files, only the downloads that are wrong go: all of
    them if it is the release as a whole, which has to be downloaded again. A file that has its own
    name is never touched."""
    print(f"{release} was not saved:", *(f"  {island}: {why}" for island, why in wrong.items()),
          *([f"  {whole}"] if whole else []), sep="\n")
    bad = list(files) if whole else list(wrong)
    again = [island for island in bad if files[island] == part_of(wt.island_path(island, release))]
    for island in again:
        files[island].unlink()
    if named := [files[island] for island in bad if island not in again]:
        print("Already here before this run, and not changed. Move away, then run this again:",
              *(f"  {path}" for path in named), sep="\n")
    if again:
        print(f"To download again, run this again: {', '.join(again)}. If it says the same, the producer's own copy "
              "is not complete: do not use it, and look at https://source.coop/mindearth/wsf")
    if kept := [island for island in files if island not in bad]:
        print(f"Kept for the next run: {', '.join(kept)}")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", default=wt.RELEASE)
    release = ap.parse_args().release
    epochs, opened, known_downloads = wt.epochs_in(release), [], download._load_manifest()

    def store():
        if not opened:
            opened.append(wt.open_store(release))
            if opened[0].shape != wt.SHAPE or opened[0].dtype != np.uint8:
                raise SystemExit(f"{release} is {opened[0].shape} {opened[0].dtype}, not {wt.SHAPE} uint8: "
                                 "read the producer's README again before using it")
        return opened[0]

    source = wt.island_path("El Hierro", release).with_name("SOURCE.json")
    kept = json.loads(source.read_text()) if source.exists() else {}
    read_on = kept.get("read_on", time.strftime("%Y-%m-%d"))
    islands, sums, files, wrong, few, unchecked = {}, {}, {}, {}, [], {}
    for island in ISLAND_BBOX:
        files[island] = on_disk(island, release) or fetch(island, release, store)
        try:
            values = read(files[island])
        except RasterioError as why:
            wrong[island] = f"its file cannot be read ({why})"
            continue
        if why := trouble(island, values, epochs):
            wrong[island] = why
            continue
        sums[island] = hashlib.sha256(values.tobytes()).hexdigest()
        islands[island] = {"shape": list(values.shape), "max_epoch": int(values.max())}
        if release == wt.RELEASE:
            if sums[island] != wt.VALUES_SHA256[island]:
                wrong[island] = "not the values this code was written for"
            continue
        try:
            known = wt._island(island)
        except FileNotFoundError:
            unchecked[island] = "is missing"
        except (OSError, ValueError) as why:        # a damaged file of the old release costs only the check
            unchecked[island] = f"cannot be used ({why})"
        else:
            empty = empty_blocks(island, values, known, opened[0].chunks if opened else wt.BLOCKS)
            if holes := [where for n, where in empty if n > FEW]:
                wrong[island] = "; ".join(holes)
            few += [f"  {island}: {where}" for n, where in empty if n <= FEW]
    newest, whole = max((i["max_epoch"] for i in islands.values()), default=0), None
    if not wrong and newest != epochs:
        whole = f"its newest half-year is number {newest}, and the release ends at {epochs}"
    if wrong or whole:
        return refuse(release, wrong, files, whole)
    # All the names first. Stopped after this, the next run finds every file and writes the records
    # without asking the producer, who may have deleted the release by then.
    for island in ISLAND_BBOX:
        path = wt.island_path(island, release)
        if files[island] != path:
            files[island].replace(path)
    for island in ISLAND_BBOX:
        path = wt.island_path(island, release)
        islands[island] = {"file": path.name, "bytes": path.stat().st_size, "sha256": download._sha256(path),
                           **islands[island]}
        url = f"{wt.store_url(release)}#{path.stem}"
        when = known_downloads.get(url, {}).get("downloaded_at", read_on)
        download._record(download.Asset(url, path, path.stat().st_size, islands[island]["sha256"], when))
        print(f"  {island:14s} {path.stat().st_size / 1024:7.0f} KiB  {sums[island][:16]}")
    download.write_whole(source, json.dumps({"release": release, "url": wt.store_url(release),
                                             "licence": "CC BY 4.0, DLR and MindEarth", "read_on": read_on,
                                             "islands": islands}, indent=1, ensure_ascii=False) + "\n")
    print(f"{release}: {epochs} half-years, up to {wt.epoch_to_label(epochs)}, in {source.parent}")
    if release != wt.RELEASE:
        print(f"The build still reads {wt.RELEASE}. Compare the two: python scripts/analysis_28_tracker_2607.py "
              f"--releases {wt.RELEASE} {release}\nThen move it by changing RELEASE and VALUES_SHA256 in "
              "sensisat/datasets/wsf_tracker.py to:")
        print(json.dumps(sums, indent=4))
    if few:
        print("Saved, but look at these places before you use it: a few houses that the producer took back, or a hole:",
              *few, sep="\n")
    if unchecked:
        print(f"NOT CHECKED for missing blocks, which read as \"no settlement\". Our copy of {wt.RELEASE} shows them, and here",
              *(f"  {wt.island_path(island)} {why}" for island, why in unchecked.items()),
              f"Put it back and run this again, while the producer still has {release}.", sep="\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
