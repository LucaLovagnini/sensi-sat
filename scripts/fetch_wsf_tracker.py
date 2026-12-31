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
A download that is refused is kept as `<island>.tif.refused-<checksum>`. Nothing reads it, but the
refusal can be a mistake and the producer can delete the release. After somebody has looked, the
command that is printed, with `--accept-refused` and its name, takes it as it is, and SOURCE.json
says why it had been refused.

Exit codes: 0 saved and checked; 1 refused, with what to do; 2 saved, but an island could not be
checked for missing blocks, because our copy of the release we build from is not here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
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
#: What a refused download is called after its own name. The checksum follows.
REFUSED = ".refused-"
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
        dst.update_tags(**{BLOCKS_TAG: json.dumps(list(store().chunks))})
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


def trouble(values: np.ndarray, epochs: int) -> str | None:
    """What is wrong with one island's values by themselves, or None. An island may have nothing in
    the newest half-year: only the release as a whole must reach it."""
    if not values.any():
        return "it has no settlement at all"
    if values.max() > epochs:
        return f"it holds the number {values.max()}, and the release ends at {epochs}"
    return None


def set_aside(file: Path, path: Path) -> Path:
    """Keep a refused download under a name that nothing reads. The refusal can be a mistake, and the
    producer can delete the release, so it is never deleted. The first digits of its checksum are in
    the name, so another download of the same island does not take its place."""
    if file != part_of(path):
        return file
    return file.replace(path.with_name(f"{path.name}{REFUSED}{download._sha256(file)[:8]}"))


def refuse(release: str, wrong: dict[str, str], failed: dict[str, str], files: dict[str, Path],
           chosen: dict[str, Path], never: set[str]) -> int:
    """Say what is wrong and what to do. No file is deleted, and one that has its own name is not even
    renamed. `failed`: the islands that could not be downloaded; `chosen`: the files accepted in this
    run, to be named again; `never`: the islands whose file cannot be accepted."""
    print(f"{release} was not saved:")
    for why in dict.fromkeys(wrong.values()):
        print(f"  {', '.join(i for i in wrong if wrong[i] == why)}: {why}")
    for island, why in failed.items():
        print(f"  {island}: it could not be downloaded ({why})")
    bad = {island: set_aside(files[island], wt.island_path(island, release)) for island in wrong}
    named = [file for island, file in bad.items() if file == wt.island_path(island, release)]
    aside = [file for file in bad.values() if file not in named]
    if aside:
        print("Refused, kept under these names, and read by nothing:", *(f"  {file}" for file in aside), sep="\n")
    if named:
        print("Already here before this run, and not changed. To download again, move away:",
              *(f"  {file}" for file in named), sep="\n")
    if right := [island for island in files if island not in wrong and island not in chosen]:
        print(f"Right, and kept for the next run: {', '.join(right)}")
    if aside or failed:
        print("Run this again: it downloads only what is missing. If it says the same, the producer's own copy is like "
              "that: https://source.coop/mindearth/wsf")
    if can := [file for island, file in bad.items() if island not in never]:
        print("If somebody has looked at those places and the release is right:\n  " + shlex.join(
            ["python", "scripts/fetch_wsf_tracker.py", "--release", release, "--accept-refused",
             *(str(file) for file in [*can, *(chosen[i] for i in chosen if i not in wrong)])]))
    return 1


def not_checked(release: str, unchecked: dict[str, str]) -> None:
    if unchecked:
        print(f"NOT CHECKED for missing blocks, which read as \"no settlement\". Our copy of {wt.RELEASE} shows them, and here",
              *(f"  {wt.island_path(island)} {why}" for island, why in unchecked.items()),
              f"Put it back and run this again, while the producer still has {release}.", sep="\n")


def accepted_files(names: list[str], release: str, error) -> dict[str, Path]:
    """The files of `--accept-refused`, by island. Only whole ones of this release."""
    chosen: dict[str, Path] = {}
    for file in (Path(name).resolve() for name in names):
        island = next((i for i in ISLAND_BBOX if file.parent == (path := wt.island_path(i, release)).parent.resolve()
                       and (file.name == path.name or file.name.startswith(path.name + REFUSED))), None)
        if island is None or not file.exists():
            error(f"{file} is not a refused file of {release}. If an accepting run was stopped, it may have its own "
                  "name already: run this without --accept-refused, which says what to do")
        path = wt.island_path(island, release)
        if island in chosen or (file.name != path.name and path.exists()):
            error(f"there is more than one file for {island}: {file} and {chosen.get(island, path)}")
        chosen[island] = path.with_name(file.name)
    return chosen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", default=wt.RELEASE)
    ap.add_argument("--accept-refused", nargs="+", default=[], metavar="FILE",
                    help="take these files as they are, after somebody has looked at what is wrong with them")
    args = ap.parse_args()
    release = args.release
    chosen = accepted_files(args.accept_refused, release, ap.error)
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
    failed, never, accepted = {}, set(), kept.get("accepted", {})

    def bad(island: str, why: str) -> None:
        """Refuse this island, unless somebody has accepted these values, now or in an earlier run."""
        same = accepted.get(island, {}).get("values_sha256") == sums[island]
        if island in chosen:
            before = accepted[island]["refused_because"] if same else []
            accepted[island] = {"values_sha256": sums[island], "accepted_on": time.strftime("%Y-%m-%d"),
                                "refused_because": [*before, *([why] if why not in before else [])]}
        elif not same:
            wrong[island] = why

    for island in ISLAND_BBOX:
        try:
            files[island] = chosen.get(island) or on_disk(island, release) or fetch(island, release, store)
        except Exception as why:                    # the others are saved all the same: tomorrow may be too late
            failed[island] = f"{type(why).__name__}: {why}"
            continue
        try:
            values, blocks = read(files[island])
        except RasterioError as why:
            wrong[island] = f"its file cannot be read ({why})"
            never.add(island)
            continue
        rows, cols, _ = wt.window_for(ISLAND_BBOX[island])
        if values.shape != (shape := (rows.stop - rows.start, cols.stop - cols.start)):
            wrong[island] = f"it is {values.shape} squares, and the island's box is {shape}"
            never.add(island)
            continue
        sums[island] = hashlib.sha256(values.tobytes()).hexdigest()
        islands[island] = {"shape": list(values.shape), "max_epoch": int(values.max())}
        if release == wt.RELEASE:
            if sums[island] != wt.VALUES_SHA256[island]:
                wrong[island] = "not the values this code was written for"
                never.add(island)                   # the build would refuse them as well
            continue
        if why := trouble(values, epochs):
            bad(island, why)
            continue
        try:
            known = wt._island(island)
        except FileNotFoundError:
            unchecked[island] = "is missing"
        except (OSError, ValueError) as why:        # a damaged file of the old release costs only the check
            unchecked[island] = f"cannot be used ({why})"
        else:
            empty = empty_blocks(island, values, known, blocks)
            if holes := [where for n, where in empty if n > FEW]:
                bad(island, "; ".join(holes))
            few += [f"  {island}: {where}" for n, where in empty if n <= FEW]
    newest = max((i["max_epoch"] for i in islands.values()), default=0)
    if not wrong and not failed and newest != epochs:
        for island in ISLAND_BBOX:                  # all of them: which one stops too early is not known
            bad(island, f"the newest half-year is number {newest}, and the release ends at {epochs}")
    if wrong or failed:
        code = refuse(release, wrong, failed, files, chosen, never)
        not_checked(release, unchecked)
        return code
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
    if few:
        print("Saved, but look at these places before you use it: a few houses that the producer took back, or a hole:",
              *few, sep="\n")
    not_checked(release, unchecked)
    return 2 if unchecked else 0


if __name__ == "__main__":
    raise SystemExit(main())
