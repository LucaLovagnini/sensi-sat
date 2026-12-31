"""Save our own copy of WSF Tracker: the part with the Canary Islands, one file an island.

    python scripts/fetch_wsf_tracker.py                            # the release we build from
    python scripts/fetch_wsf_tracker.py --release World_WSF_2701   # a newer one, to compare

The producer deletes each release when the next one comes out (issue #58), so the build reads
this copy and nothing else (`sensisat/datasets/wsf_tracker.py`). The copy goes to
data/raw/wsf_tracker/<release>/ with a SOURCE.json that says where it came from, and each file
into the download manifest, like every other source.

A file that is there already is kept and only checked. A release that is not the one named in
`wsf_tracker.py` is saved beside it, and no build looks at it: the script prints what would
have to change. Do that only after comparing the two releases, because a release
can revise the past. The producer lists the current release at
https://github.com/mindearth/opendata/blob/main/collections/wsf/collection.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import download  # noqa: E402
from sensisat.config import ISLAND_BBOX  # noqa: E402
from sensisat.datasets import wsf_tracker as wt  # noqa: E402


def fetch(island: str, release: str, store) -> np.ndarray:
    """One island's values: from disk if we have them, from the producer if not. New ones go to
    a file ending in .part, which takes its name only after `trouble` found none."""
    import rasterio

    path = wt.island_path(island, release)
    if path.exists():
        with rasterio.open(path) as src:
            return src.read(1)
    rows, cols, transform = wt.window_for(ISLAND_BBOX[island])
    values = np.asarray(store()[rows, cols])
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path.with_name(path.name + ".part"), "w", driver="GTiff", height=values.shape[0],
                       width=values.shape[1], count=1, dtype=values.dtype.name, crs="EPSG:4326",
                       transform=transform, compress="deflate", tiled=True, blockxsize=256, blockysize=256) as dst:
        dst.write(values, 1)
    return values


def trouble(island: str, values: np.ndarray, epochs: int, known: np.ndarray | None) -> str | None:
    """What is wrong with one island's values, or None.

    A block that the store cannot give comes back as zeros, without an error: "no settlement",
    and a hole in the map for ever once the producer has deleted the release. So the newest
    half-year must be there on every island, and no block of 512 squares where the copy we
    build from has more than a few may be empty (`known`, None if there is no such copy).
    """
    if values.max() != epochs:
        return f"its newest half-year is number {values.max()}, and the release ends at {epochs}"
    if known is None:
        return None
    for r in range(0, values.shape[0], 512):
        for c in range(0, values.shape[1], 512):
            here = (slice(r, r + 512), slice(c, c + 512))
            if not values[here].any() and (n := np.count_nonzero(known[here])) > 50:
                return f"nothing is settled in rows {r}-{r + 512}, columns {c}-{c + 512}, where our copy has {n} squares"
    return None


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
    islands, sums, wrong = {}, {}, []
    for island in ISLAND_BBOX:
        values = fetch(island, release, store)
        ours = wt.island_path(island)
        known = wt._island(island) if release != wt.RELEASE and ours.exists() else None
        if why := trouble(island, values, epochs, known):
            wrong.append(f"  {island}: {why}")
        sums[island] = hashlib.sha256(values.tobytes()).hexdigest()
        islands[island] = {"shape": list(values.shape), "max_epoch": int(values.max())}
    if release == wt.RELEASE:
        wrong += [f"  {i}: not the values this code was written for" for i in sums if sums[i] != wt.VALUES_SHA256[i]]
    if wrong:
        print(f"{release} is not complete, so nothing was kept:", *wrong, sep="\n")
        for part in source.parent.glob("*.part"):
            part.unlink()
        return 1
    # All the names first. Stopped after this, the next run finds every file and writes the records
    # without asking the producer, who may have deleted the release by then.
    for island in ISLAND_BBOX:
        path = wt.island_path(island, release)
        if (part := path.with_name(path.name + ".part")).exists():
            part.replace(path)
    for island in ISLAND_BBOX:
        path = wt.island_path(island, release)
        islands[island] = {"file": path.name, "bytes": path.stat().st_size, "sha256": download._sha256(path),
                           **islands[island]}
        url = f"{wt.store_url(release)}#{path.stem}"
        when = known_downloads.get(url, {}).get("downloaded_at", read_on)
        download._record(download.Asset(url, path, path.stat().st_size, islands[island]["sha256"], when))
        print(f"  {island:14s} {path.stat().st_size / 1024:7.0f} KiB  {sums[island][:16]}")
    source.write_text(json.dumps({"release": release, "url": wt.store_url(release),
                                  "licence": "CC BY 4.0, DLR and MindEarth", "read_on": read_on,
                                  "islands": islands}, indent=1, ensure_ascii=False) + "\n")
    print(f"{release}: {epochs} half-years, up to {wt.epoch_to_label(epochs)}, in {source.parent}")
    if release != wt.RELEASE:
        print(f"The build still reads {wt.RELEASE}. After comparing the two, move it by changing RELEASE and "
              "VALUES_SHA256 in sensisat/datasets/wsf_tracker.py to:")
        print(json.dumps(sums, indent=4))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
