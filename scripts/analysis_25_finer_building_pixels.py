"""Analysis 25 — why the building layer's areas moved when its pixels went from 10 m to 5 m.

A pixel is set when a building covers its CENTRE, so a raster of buildings is a count of
points on a regular grid: each building's area comes out a little high or a little low
depending on where the grid happens to fall on it, and over many buildings the errors
cancel. If that is all that happened between the two versions, two things follow, and
this script tests both instead of assuming them:

1. The true area does not depend on any grid. It is measured here from the outlines
   themselves (their union, cut to the island), with the same area formula as the layers
   (`raster.row_areas_m2`), and each raster's total should sit close to it.
2. Moving a grid by a fraction of a pixel, which changes nothing in the world, should move
   its areas by as much as the change of pixel size did. So the same buildings are drawn
   again on grids moved by random fractions, and the spread (standard deviation) of those
   areas is the size of a difference that means nothing. The difference between the two
   versions is then given in units of it, `z`: chance alone gives |z| above 2 about one
   time in twenty (5 %).

Per island for the total, and per year for the ground added, over all the islands.

3. EXTENT did move, by much more than chance, and for another reason. It is the area of
   the 30 m squares holding any building, and "holding" is decided by the same centres: 9
   in a square at 10 m, 36 at 5 m. A square that a building only just enters is missed
   less often with more centres. If that is the reason, both extents must sit below the
   extent of the outlines themselves (every square an outline enters, no centres), and
   the finer one must sit nearer to it, in 1990 as in 2015.

Outputs
  docs/figures/data/m5_pixel_size_area_by_island.csv
  docs/figures/data/m5_pixel_size_area_by_year.csv
  docs/figures/data/m5_pixel_size_extent.csv

    python scripts/analysis_25_finer_building_pixels.py               # about 15 minutes
    python scripts/analysis_25_finer_building_pixels.py --extent-only  # part 3, one minute
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import cache

import numpy as np
import pandas as pd
import shapely
from rasterio.features import rasterize
from rasterio.transform import Affine

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import derive, zones
from sensisat import encoding as enc
from sensisat.config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG, FIGURES, ISLAND_BBOX
from sensisat.datasets import cadastre
from sensisat.grid import for_island, split
from sensisat.raster import row_areas_m2

OUT = FIGURES / "data"
PARTS = {10: 1, 5: 2}            # pixel size -> cuts per side of a shared 10 m pixel
SQUARE = 3                       # shared pixels along a 30 m square
SHIFTS = 20                      # random grid positions per pixel size, in the recorded tables
UP_TO = (1990, 2015)             # the years of the growth table (analysis 22)
SEED = 86


def km2_by_value(island: str, transform: Affine, shape: tuple[int, int]) -> np.ndarray:
    """km² held by each stored value (0 to 255) when the island is drawn on this grid."""
    years, _, crs = cadastre.year_first_built(island, transform=transform, shape=shape, progress=False)
    years = np.where(derive.island_mask(island, transform, shape, crs), years, enc.NOT_BUILT)
    counts = np.stack([np.bincount(row, minlength=256) for row in years])
    return (counts * row_areas_m2(shape, transform)).sum(axis=0) / 1e6


def equal_area(xy: np.ndarray) -> np.ndarray:
    """Degrees to metres so that a plane area equals the one `row_areas_m2` integrates:
    a degree north is a constant, a degree east shrinks with the cosine of the latitude."""
    lon, lat = xy[:, 0], np.radians(xy[:, 1])
    return np.column_stack([lon * EARTH_EQUATORIAL_M_PER_DEG,
                            np.sin(lat) * np.degrees(1) * EARTH_MERIDIONAL_M_PER_DEG])


def outline_km2(island: str) -> float:
    """The ground the island's outlines cover, counted once where they overlap. No pixels."""
    outlines = np.concatenate([shapely.make_valid(g.to_crs("EPSG:4326").geometry.dropna().to_numpy())
                               for code in cadastre.codes_for(island) for g in [cadastre.buildings(code)]])
    isl = zones.islands()
    land = isl[isl["name"] == island].to_crs("EPSG:4326").geometry.iloc[0]
    shapely.prepare(land)
    outlines = outlines[shapely.intersects(land, outlines)]
    inside = shapely.contains_properly(land, outlines)
    outlines[~inside] = shapely.intersection(outlines[~inside], land)
    return shapely.area(shapely.transform(shapely.union_all(outlines), equal_area)) / 1e6


def extents(island: str) -> dict:
    """km² of the 30 m squares holding a building dated up to each year of `UP_TO`."""
    transform, shape = for_island(island)
    height, width = (-(-n // SQUARE) for n in shape)
    squares = transform * Affine.scale(SQUARE, SQUARE)
    cell = row_areas_m2((height, width), squares)
    land = derive.island_mask(island, squares, (height, width))
    out = {"island": island}

    def area(mask: np.ndarray) -> float:
        return float(((mask & land) * cell).sum() / 1e6)

    for size, parts in PARTS.items():
        k = SQUARE * parts
        at, its_shape = split(transform, shape, parts)
        years, _, _ = cadastre.year_first_built(island, transform=at, shape=its_shape, progress=False)
        years = np.pad(years, ((0, height * k - its_shape[0]), (0, width * k - its_shape[1])))
        for y in UP_TO:
            built = enc.built_by(years, y).reshape(height, k, width, k).any(axis=(1, 3))
            out[f"{size}m_{y}"] = area(built)
    outlines = [cadastre.buildings(code).to_crs("EPSG:4326") for code in cadastre.codes_for(island)]
    for y in UP_TO:
        entered = np.zeros((height, width), "uint8")
        for g in outlines:
            shapes = [s for s in g.geometry[(g["year"] > 0) & (g["year"] <= y)] if s is not None and not s.is_empty]
            if shapes:
                entered |= rasterize(shapes, out_shape=entered.shape, transform=squares, all_touched=True, dtype="uint8")
        out[f"outlines_{y}"] = area(entered > 0)
    return out


def compare_extents() -> None:
    with ProcessPoolExecutor(max_workers=4) as pool:
        d = pd.DataFrame(pool.map(extents, sorted(ISLAND_BBOX)))
    d.loc[len(d)] = ["archipelago", *d.drop(columns="island").sum()]
    for name in ("10m", "5m", "outlines"):
        d[f"{name}_growth_pct"] = 100 * (d[f"{name}_{UP_TO[1]}"] / d[f"{name}_{UP_TO[0]}"] - 1)
    print("\nkm² of the 30 m squares holding a dated building, and its growth\n" + d.round(1).to_string(index=False))
    d.round(3).to_csv(OUT / "m5_pixel_size_extent.csv", index=False)


def measure(job: tuple[str, int]) -> dict:
    island, shifts = job
    cadastre.buildings = cache(cadastre.buildings)          # the same files are drawn many times
    rng = np.random.default_rng([SEED, sorted(ISLAND_BBOX).index(island)])
    out = {"island": island, "outlines": outline_km2(island)}
    for size, parts in PARTS.items():
        transform, shape = split(*for_island(island), parts)
        out[size] = km2_by_value(island, transform, shape)
        out[f"moved_{size}"] = np.stack([
            km2_by_value(island, transform * Affine.translation(*rng.random(2)), shape) for _ in range(shifts)])
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--shifts", type=int, default=SHIFTS,
                    help="random grid positions per pixel size; the tables are written only with the default")
    ap.add_argument("--extent-only", action="store_true", help="part 3 alone")
    args = ap.parse_args()
    if args.shifts < 2:
        ap.error("--shifts must be 2 or more: one position has no spread to compare a difference with")
    compare_extents()
    if args.extent_only:
        return
    shifts = args.shifts
    with ProcessPoolExecutor(max_workers=6) as pool:
        islands = list(pool.map(measure, [(name, shifts) for name in sorted(ISLAND_BBOX)]))

    everything = {"island": "archipelago", **{k: sum(r[k] for r in islands) for k in islands[0] if k != "island"}}
    built = slice(1, 256)
    rows = []
    for r in [*islands, everything]:
        spread = {s: r[f"moved_{s}"][:, built].sum(axis=1).std(ddof=1) for s in PARTS}
        old, new = (r[s][built].sum() for s in (10, 5))
        rows.append({"island": r["island"], "outlines_km2": r["outlines"], "km2_10m": old, "km2_5m": new,
                     "difference_km2": new - old, "spread_10m_km2": spread[10], "spread_5m_km2": spread[5],
                     "z": (new - old) / np.hypot(spread[10], spread[5])})
    by_island = pd.DataFrame(rows)
    print(by_island.round(4).to_string(index=False))

    e, rows = everything, []
    for value in range(1, enc.UNDATED + 1):
        if not e[10][value] and not e[5][value]:
            continue
        spread = np.hypot(*(e[f"moved_{s}"][:, value].std(ddof=1) for s in PARTS))
        rows.append({"year": "undated" if value == enc.UNDATED else value + enc.YEAR_OFFSET,
                     "added_10m_km2": e[10][value], "added_5m_km2": e[5][value],
                     "spread_km2": spread, "z": (e[5][value] - e[10][value]) / spread})
    by_year = pd.DataFrame(rows)
    beyond = by_year[by_year["z"].abs() > 2]
    print(f"\n{len(by_year)} years (the undated class counted as one): |z| above 2 in {len(beyond)}, "
          f"about {0.05 * len(by_year):.0f} expected from chance; root mean square of z {np.sqrt((by_year['z'] ** 2).mean()):.2f}")
    print(beyond.round(4).to_string(index=False))

    if shifts != SHIFTS:
        print(f"\nnot written: m5_pixel_size_area_by_island.csv and m5_pixel_size_area_by_year.csv. They record "
              f"{SHIFTS} positions, and this run used {shifts}")
        return
    by_island.round(4).to_csv(OUT / "m5_pixel_size_area_by_island.csv", index=False)
    by_year.round(5).to_csv(OUT / "m5_pixel_size_area_by_year.csv", index=False)


if __name__ == "__main__":
    main()
