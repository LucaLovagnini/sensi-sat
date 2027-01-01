"""Analysis 28 — what WSF Tracker's release of July 2026 changes, and the 2015/2016 join on it.

WSF Tracker records the half-year in which each 10 m square was first seen built. Its producer
deletes each release when the next one comes out (issue #58), and this one also revised the past.

1. **Old against new.** Our layer "Settlement extent 2016" as published on 2026-12-01, up to
   January 2026, against the one made of release 2607, up to July 2026, on the same squares.
2. **What was dropped.** The land that the new release no longer calls built: how much of it has
   a registered building in the same square, and how sealed it is (Copernicus, 2024), beside the
   same for the land that stayed. And two checks on each release: how well it agrees with
   Copernicus' map of what was built in 2021, made by another producer, as the area both call
   built over the area either does; and how much land appears in the last two half-years that
   both releases have, which are the ones a later release changes most.
3. **The join, a second time.** `derive.seam_record` measures how much less the first map of
   WSF Tracker shows than the last one of WSF Evolution. This measures it again without that
   function or the readers it uses: each source tile is opened by itself, every pixel is counted
   at the place its own file gives it, and the greenhouse parcels and outlines are drawn here.
   `scripts/verify_m2.py` compares the published record with it.

    python scripts/analysis_28_tracker_2607.py              # 1, 2 and 3, after a build
    python scripts/analysis_28_tracker_2607.py --seam       # only 3, from the sources

Needs our copy of the release (scripts/fetch_wsf_tracker.py) and, for 1 and 2, the old file:
https://data.sensisat.org/settlement-era-b/archipelago.tif, saved in
data/processed/settlement-era-b/. It stays on the server.

**The next release, before it is chosen.** With two names, the same three questions are asked of
our copies of those two releases, with the greenhouses taken out as the layer does. No build of
the new one is needed. The land is still described by the maps built last:

    python scripts/analysis_28_tracker_2607.py --releases World_WSF_2607 World_WSF_2701

Outputs: docs/figures/data/wsf_tracker_releases.csv, wsf_tracker_dropped.csv,
wsf_tracker_checks.csv, seam_2607.csv. With two names, tables of the same kind with the names
of the releases in theirs, in data/interim/, which is not in git: they are no evidence of what
is published. Once the new release is in use, --seam writes its table of the join beside the
others in docs/figures/data, where scripts/verify_m2.py looks for it. Without options the script
then refuses: docs/pipeline.md cites the first three tables for release 2607, and they have no
release in their names.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask, rasterize
from rasterio.transform import Affine
from rasterio.windows import from_bounds

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import zones  # noqa: E402
from sensisat.catalog import mosaic_path  # noqa: E402
from sensisat.config import FIGURES, INTERIM, ISLAND_BBOX, PROCESSED, RAW, pixel_area_m2  # noqa: E402
from sensisat.datasets import copernicus, crops  # noqa: E402
from sensisat.datasets import wsf_tracker as wt  # noqa: E402

OUT = FIGURES / "data"
OLD = PROCESSED / "settlement-era-b" / "archipelago.tif"
OLD_LAST = 20                                    # January 2026
MEASURED = "World_WSF_2607"                      # the release that the tables in OUT are about


def km2(mask: np.ndarray, transform) -> float:
    """Area of the True pixels: each row's count times the area of a pixel at its latitude."""
    lats = transform.f + (np.arange(mask.shape[0]) + .5) * transform.e
    return float(sum(n * pixel_area_m2(transform.a, lat) for n, lat in zip(mask.sum(axis=1), lats, strict=True)) / 1e6)


def outline(island: str):
    isl = zones.islands()
    return isl[isl["name"] == island].to_crs(4326).geometry


def part(path: Path, island: str, parts: int = 1) -> tuple[np.ndarray, Affine]:
    """An island's land in a published file. With `parts` 2, True where any of the four small
    pixels of a 10 m square holds something."""
    with rasterio.open(path) as src:
        window = from_bounds(*ISLAND_BBOX[island], src.transform).round_offsets().round_lengths()
        # From the corner of a 10 m square, whatever the pixels of the file.
        window = rasterio.windows.Window(window.col_off // parts * parts, window.row_off // parts * parts,
                                         window.width // parts * parts, window.height // parts * parts)
        data, transform = src.read(1, window=window), src.window_transform(window)
    if parts > 1:
        h, w = data.shape
        data = (data > 0).reshape(h // parts, parts, w // parts, parts).any(axis=(1, 3))
        transform = transform * Affine.scale(parts)
    return data, transform


def on(data: np.ndarray, at: Affine, to: Affine, shape: tuple[int, int]) -> np.ndarray:
    """`data` moved by whole pixels onto another window of the same grid."""
    c, r = round((to.c - at.c) / at.a), round((at.f - to.f) / at.a)
    out = np.zeros(shape, data.dtype)
    r0, c0 = max(0, -r), max(0, -c)
    piece = data[max(0, r):max(0, r) + shape[0] - r0, max(0, c):max(0, c) + shape[1] - c0]
    out[r0:r0 + piece.shape[0], c0:c0 + piece.shape[1]] = piece
    return out


def old_and_new(island: str, releases: list[str] | None) -> tuple[np.ndarray, np.ndarray, Affine]:
    """The settlement layer before and after, on the same squares: the two published files, or what the
    layer would hold if it were made of our copies of these two releases."""
    if not releases:
        old, t = part(OLD, island)
        new, at = part(mosaic_path(PROCESSED, "settlement-era-b"), island)
        return old, on(new, at, t, old.shape), t
    copies = []
    for release in releases:
        if not (path := wt.island_path(island, release)).exists():
            raise SystemExit(f"{path} is missing: python scripts/fetch_wsf_tracker.py --release {release} saves it, "
                             "while the producer has that release")
        with rasterio.open(path) as src:
            copies.append(src.read(1))
            t = src.transform
    under_plastic = crops.greenhouse_mask(island, transform=t, shape=copies[0].shape)[0]
    old, new = (np.where(under_plastic, 0, values) for values in copies)
    return old, new, t


def compare(releases: list[str] | None = None) -> None:
    if not releases and wt.RELEASE != MEASURED:
        raise SystemExit(f"The build uses {wt.RELEASE}, and docs/pipeline.md cites the tables in {OUT} for {MEASURED}. "
                         "This run would write over them, so nothing was written. To compare two releases: "
                         f"--releases {MEASURED} {wt.RELEASE}. For the join of the release in use: --seam")
    rows, seen = [], {}
    # The newest half-year that both have. What comes after it is one half-year, or more if we have
    # no copy of a release in between: "newer half-years" in the tables.
    shared = wt.epochs_in(releases[0]) if releases else OLD_LAST
    suffix = "".join(f"_{r[-4:]}" for r in releases or [])
    out = INTERIM if releases else OUT
    checks = {name: np.zeros(4) for name in releases or ("up to January 2026", wt.RELEASE)}
    by_2021 = wt.epochs_up_to(2021.5)                # July 2021
    for island in ISLAND_BBOX:
        old, new, t = old_and_new(island, releases)
        land = geometry_mask(outline(island), old.shape, t, invert=True)
        old, new = np.where(land, old, 0), np.where(land, new, 0)
        sealed, at = part(mosaic_path(PROCESSED, "density-current"), island)
        sealed = on(sealed, at, t, old.shape)
        building, at = part(mosaic_path(PROCESSED, "buildings-dated"), island, parts=2)
        building = on(building, at, t, old.shape)
        dropped = (old > 0) & (new == 0)
        theirs = (copernicus.on_grid("ibu_2021", island, transform=t, shape=old.shape)[0] == 1) & land
        for name, ours in zip(checks, (old, new), strict=True):
            then = (ours > 0) & (ours <= by_2021)
            checks[name] += [km2(then & theirs, t), km2(then | theirs, t),
                             km2(ours == shared - 1, t), km2(ours == shared, t)]
        rows.append({
            "island": island, "old_km2": km2(old > 0, t), "new_km2": km2(new > 0, t),
            "dropped_km2": km2(dropped, t), "dropped_from_first_map_km2": km2(dropped & (old == 1), t),
            "added_to_the_same_dates_km2": km2((old == 0) & (new > 0) & (new <= shared), t),
            "newer_half_years_km2": km2((old == 0) & (new > shared), t),
            "another_date_km2": km2((old > 0) & (new > 0) & (old != new), t),
            "first_map_old_km2": km2(old == 1, t), "first_map_new_km2": km2(new == 1, t)})
        for name, where in (("kept", (old > 0) & (new > 0)), ("dropped", dropped),
                            ("added", (old == 0) & (new > 0) & (new <= shared)),
                            ("newer half-years", (old == 0) & (new > shared))):
            s = seen.setdefault(name, np.zeros(3))
            lats = t.f + (np.arange(old.shape[0]) + .5) * t.e
            cell = np.array([pixel_area_m2(t.a, lat) for lat in lats]) / 1e6
            s += [where.sum(axis=1) @ cell, (where & building).sum(axis=1) @ cell,
                  np.where(where, sealed, 0).sum(axis=1) @ cell / 100]
    d = pd.DataFrame(rows)
    d.loc[len(d)] = ["archipelago", *d.drop(columns="island").sum()]
    d.round(3).to_csv(out / f"wsf_tracker_releases{suffix}.csv", index=False)
    print(d.round(2).to_string(index=False))
    kinds = pd.DataFrame([{"land": k, "km2": a, "with_a_building_pct": 100 * b / a, "mean_sealing_pct": 100 * c / a}
                          for k, (a, b, c) in seen.items()])
    kinds.round(2).to_csv(out / f"wsf_tracker_dropped{suffix}.csv", index=False)
    print("\n" + kinds.round(1).to_string(index=False))
    c = pd.DataFrame([{"release": name, "agreement_with_copernicus_2021": both / either,
                       f"first_seen_in_{wt.epoch_to_label(shared - 1)}_km2": before,
                       f"first_seen_in_{wt.epoch_to_label(shared)}_km2": last}
                      for name, (both, either, before, last) in checks.items()]).round(3)
    c.to_csv(out / f"wsf_tracker_checks{suffix}.csv", index=False)
    print("\n" + c.to_string(index=False))


def settled_in_tiles(product: str, island: str, is_built) -> float:
    """km² of an island's settlement in a WSF product, from its tiles one by one. Two tiles
    overlap a little: a pixel counts for the first tile that has its centre."""
    west, south, east, north = ISLAND_BBOX[island]
    total, done = 0.0, []
    for path in sorted((RAW / product).glob("*.tif")):
        with rasterio.open(path) as src:
            t, b = src.transform, src.bounds
            c0, c1 = max(0, int((west - t.c) / t.a) - 1), min(src.width, int((east - t.c) / t.a) + 2)
            r0, r1 = max(0, int((t.f - north) / t.a) - 1), min(src.height, int((t.f - south) / t.a) + 2)
            if c0 >= c1 or r0 >= r1:
                continue
            window = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
            data, at = src.read(1, window=window), src.window_transform(window)
        lon = at.c + (np.arange(data.shape[1]) + .5) * at.a
        lat = at.f + (np.arange(data.shape[0]) + .5) * at.e
        built = is_built(data) & geometry_mask(outline(island), data.shape, at, invert=True)
        for box in done:
            built &= ~(((lat > box.bottom) & (lat < box.top))[:, None] & ((lon > box.left) & (lon < box.right))[None])
        done.append(b)
        total += km2(built, at)
    # Without a tile its land would count as empty, and the record would be replaced with less.
    bare = [(lon, lat) for lon in np.linspace(west, east, 9) for lat in np.linspace(south, north, 9)
            if not any(b.left <= lon <= b.right and b.bottom <= lat <= b.top for b in done)]
    if bare:
        raise SystemExit(f"{RAW / product} has no tile for a part of {island}, near {bare[0][1]:.2f} N {-bare[0][0]:.2f} W: "
                         "nothing was written")
    return total


def seam(release: str = wt.RELEASE, out: Path = OUT) -> None:
    """`scripts/verify_m2.py` reads the file of the release that the build uses."""
    rows = []
    for island in ISLAND_BBOX:
        with rasterio.open(wt.island_path(island, release)) as src:
            first, t = src.read(1) == 1, src.transform
        first &= geometry_mask(outline(island), first.shape, t, invert=True)
        parcels = [g for g in crops.parcels(island).geometry if g is not None and not g.is_empty]
        under_plastic = rasterize(((g, 1) for g in parcels), first.shape, transform=t, dtype="uint8") if len(parcels) \
            else np.zeros(first.shape, "uint8")
        evo = settled_in_tiles("wsf_evolution", island, lambda d: (d > 0) & (d <= 2015))
        masked = km2(first & (under_plastic == 0), t)
        rows.append({"island": island, "evo30": evo, "wsf15": settled_in_tiles("wsf2015", island, lambda d: d == 255),
                     "trk_e1": km2(first, t), "trk_e1_nogh": masked, "net_evo_to_tracker_masked": masked / evo})
    d = pd.DataFrame(rows).round(3)
    d.to_csv(out / f"seam_{release[-4:]}.csv", index=False)
    print("\n" + d.to_string(index=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seam", action="store_true", help="only the join, which needs no build")
    ap.add_argument("--releases", nargs=2, metavar=("OLD", "NEW"), help="two releases that we have a copy of")
    args = ap.parse_args()
    if args.releases and wt.epochs_in(args.releases[0]) >= wt.epochs_in(args.releases[1]):
        ap.error("--releases takes the older one first")
    if not args.seam:
        compare(args.releases)
    if args.releases:
        seam(args.releases[1], INTERIM)
        print(f"\nThe tables are in {INTERIM}")
    else:
        seam()
