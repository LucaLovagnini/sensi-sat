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
one that has. No build reads either. The files take their own names together, when nothing is
wrong with any island. Stopped at any moment, or refused, the next run checks the files that are
there and downloads only the others: nothing is ever deleted or downloaded twice, because the
producer can delete the release meanwhile.

A refusal can be a mistake. It ends with a command for somebody who has looked at the places it
names and found the release right: `--accept-refused` and a code that stands for these files and
these reasons. Another file, or one more reason, has another code. SOURCE.json says what was
accepted and why it had been refused.

Exit codes: 0 saved, and every check passed or is accepted in SOURCE.json; 1 refused, with what
to do; 2 saved, but an island could not be checked for missing blocks, because our copy of the
release we build from is not here.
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

#: Each file says in this tag how large the store's blocks were, so a later run, without the store,
#: looks for the same ones.
BLOCKS_TAG = "SENSISAT_STORE_BLOCKS"


def part_of(path: Path) -> Path:
    return path.with_name(path.name + ".part")


def read(path: Path) -> tuple[np.ndarray, tuple[int, int]]:
    """The values, and the rows and columns of the blocks they came in."""
    with rasterio.open(path) as src:
        said = src.tags().get(BLOCKS_TAG)
        return src.read(1), tuple(json.loads(said)) if said else wt.BLOCKS


def on_disk(island: str, release: str) -> Path | None:
    """The file with one island's values, if an earlier run left it whole."""
    path = wt.island_path(island, release)
    here = [p for p in (path, part_of(path)) if p.exists()]
    if len(here) == 2:
        raise FileExistsError(f"there are two, {here[0]} and {here[1].name}: move the wrong one away")
    return here[0] if here else None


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
        dst.update_tags(**{BLOCKS_TAG: json.dumps(list(store().chunks))})
    return writing.replace(part_of(path))


def empty_blocks(island: str, values: np.ndarray, known: np.ndarray, blocks: tuple[int, int]) -> dict[str, int]:
    """The blocks of the producer's store with nothing in them where our copy has something,
    and how many squares it has there.

    A block that the store cannot give comes back as zeros, without an error: "no settlement",
    and a hole in the map for ever once the producer has deleted the release. The blocks are counted
    from the corner of the store and not from the island's, or a missing one would lie across four
    of ours, each with something left in it.
    """
    rows, cols, _ = wt.window_for(ISLAND_BBOX[island])
    found = {}
    for top in range(rows.start // blocks[0] * blocks[0], rows.stop, blocks[0]):
        for left in range(cols.start // blocks[1] * blocks[1], cols.stop, blocks[1]):
            r0, c0 = max(top - rows.start, 0), max(left - cols.start, 0)
            r1, c1 = min(top + blocks[0], rows.stop) - rows.start, min(left + blocks[1], cols.stop) - cols.start
            here = (slice(r0, r1), slice(c0, c1))
            if not values[here].any() and (n := int(np.count_nonzero(known[here]))):
                found[f"nothing is settled in rows {r0}-{r1}, columns {c0}-{c1}, where our copy has {n} squares"] = n
    return found


def refuse(release: str, wrong: dict[str, list[str]], files: dict[str, Path], failed: dict[str, str],
           code: str | None, empty: dict[str, dict[str, int]]) -> None:
    """Say what is wrong, where the files are, and what to do. `code` accepts it, None if nothing can.
    `empty`: what `empty_blocks` found on each island. The largest are named first, because one code
    accepts them all and a real hole must not hide among places of a few houses."""
    print(f"{release} was not saved:")
    blocks = sorted(((n, i, why) for i in wrong for why, n in empty.get(i, {}).items() if why in wrong[i]), reverse=True)
    for why in dict.fromkeys(w for i, reasons in wrong.items() for w in reasons if w not in empty.get(i, {})):
        print(f"  {', '.join(i for i in wrong if why in wrong[i])}: {why}")
    for _, island, why in blocks:
        print(f"  {island}: {why}")
    if blocks:
        print(f"  Empty blocks: {len(blocks)}, where our copy has {sum(n for n, _, _ in blocks):,} squares in all")
    for island, why in failed.items():
        print(f"  {island}: no file to check. {why}")
    if wrong:
        print("Nothing was deleted. To download one of these again, move it away first:",
              *(f"  {files[island]}" for island in wrong), sep="\n")
    print("Run this again: it downloads only what is missing. If it says the same, the producer's own copy is like "
          "that: https://source.coop/mindearth/wsf")
    if code:
        print("If somebody has looked at those places and the release is right:\n"
              f"  python scripts/fetch_wsf_tracker.py --release {release} --accept-refused {code}")


def not_checked(release: str, unchecked: dict[str, str]) -> None:
    if unchecked:
        print(f"NOT CHECKED for missing blocks, which read as \"no settlement\". Our copy of {wt.RELEASE} shows them, and here",
              *(f"  {wt.island_path(island)} {why}" for island, why in unchecked.items()),
              f"Put it back and run this again, while the producer still has {release}.", sep="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", default=wt.RELEASE)
    ap.add_argument("--accept-refused", metavar="CODE",
                    help="the code printed by a refusal: save these files, with these things wrong")
    args = ap.parse_args()
    release = args.release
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
    islands, sums, files, failed, unusable, unchecked = {}, {}, {}, {}, {}, {}
    wrong: dict[str, list[str]] = {island: [] for island in ISLAND_BBOX}
    newest, empty = 0, {}
    for island in ISLAND_BBOX:
        try:
            files[island] = on_disk(island, release) or fetch(island, release, store)
        except Exception as why:                    # the others are saved all the same: tomorrow may be too late
            failed[island] = f"{type(why).__name__}: {why}"
            continue
        try:
            values, blocks = read(files[island])
        except RasterioError as why:
            unusable[island] = [f"its file cannot be read ({why})"]
            continue
        rows, cols, _ = wt.window_for(ISLAND_BBOX[island])
        if values.shape != (shape := (rows.stop - rows.start, cols.stop - cols.start)):
            unusable[island] = [f"it is {values.shape} squares, and the island's box is {shape}"]
            continue
        sums[island] = hashlib.sha256(values.tobytes()).hexdigest()
        islands[island] = {"shape": list(values.shape), "max_epoch": int(values.max())}
        if release == wt.RELEASE:
            if sums[island] != wt.VALUES_SHA256[island]:            # the build would refuse them as well
                unusable[island] = ["not the values this code was written for"]
            continue
        newest = max(newest, int(values[values <= epochs].max(initial=0)))
        if not values.any():
            wrong[island].append("it has no settlement at all")
        if values.max() > epochs:
            wrong[island].append(f"it holds the number {values.max()}, and the release ends at {epochs}")
        try:
            known = wt._island(island)
        except FileNotFoundError:
            unchecked[island] = "is missing"
        except (OSError, ValueError) as why:        # a damaged file of the old release costs only the check
            unchecked[island] = f"cannot be used ({why})"
        else:
            empty[island] = empty_blocks(island, values, known, blocks)
            wrong[island] += empty[island]
    # Asked of the release and not of each island, where half a year can pass without a new building.
    if release != wt.RELEASE and not failed and not unusable and newest < epochs:
        for reasons in wrong.values():
            reasons.append(f"the newest half-year is number {newest}, and the release ends at {epochs}")

    # What somebody has accepted counts for the values and the reasons that they looked at, and no others.
    accepted = {i: was for i, was in kept.get("accepted", {}).items() if was["values_sha256"] == sums.get(i)}
    wrong = {island: new for island, reasons in wrong.items()
             if (new := [why for why in reasons if why not in accepted.get(island, {}).get("refused_because", [])])}
    code = hashlib.sha256(json.dumps([release, {i: [sums[i], wrong[i]] for i in wrong}]).encode()).hexdigest()[:8]
    if failed or unusable or (wrong and args.accept_refused != code):
        if args.accept_refused:
            print(f"{args.accept_refused} does not stand for what is wrong now:")
        refuse(release, wrong | unusable, files, failed, None if failed or unusable else code, empty)
        not_checked(release, unchecked)
        return 1
    for island, reasons in wrong.items():
        accepted[island] = {"values_sha256": sums[island], "accepted_on": time.strftime("%Y-%m-%d"),
                            "refused_because": accepted.get(island, {}).get("refused_because", []) + reasons}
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
                                             **({"accepted": accepted} if accepted else {}),
                                             "islands": islands}, indent=1, ensure_ascii=False) + "\n")
    print(f"{release}: {epochs} half-years, up to {wt.epoch_to_label(epochs)}, in {source.parent}")
    if release != wt.RELEASE:
        print(f"The build still reads {wt.RELEASE}. Compare the two: python scripts/analysis_28_tracker_2607.py "
              f"--releases {wt.RELEASE} {release}\nThen move it by changing RELEASE and VALUES_SHA256 in "
              "sensisat/datasets/wsf_tracker.py to:")
        print(json.dumps(sums, indent=4))
    not_checked(release, unchecked)
    return 2 if unchecked else 0


if __name__ == "__main__":
    raise SystemExit(main())
