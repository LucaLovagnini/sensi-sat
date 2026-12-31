"""Analysis 27 — where the years of "Settlement extent to 2015" were drawn, and where they belong.

The layer takes its places from WSF Tracker and its years from WSF Evolution. Until
2026-12-25 the WSF Evolution tiles were joined in a way that moved each of them by up to
one of its 30 m pixels (`raster.read_window`, issue #69). This measures what that did, on the two
published files: `archipelago.tif`, which stays on the server, and the one that replaced it.

1. By island: the settled land whose year changed, got a year, or lost it. And of the land
   without a year now, how much has no square of WSF Evolution on it or touching it. It is
   what "places that WSF Evolution missed" means on the page about the data.
2. By tile: how far the years of each file are from the tile they come from. The tile is put
   on our grid by GDAL's own reprojection, not by the code that builds the layer. Then the
   published years are compared with it at every shift of up to six 10 m squares, and the
   best one is where they were drawn.
3. By tile: how far WSF Evolution itself, in its true position, is from two datasets it was
   not made from: the places of WSF Tracker, and the buildings of the cadastre standing by
   2015. The overlap of the two maps is computed at every shift; where it is largest, they
   fit best. This offset belongs to WSF Evolution, and no placement of ours can remove it.
   It is left empty where less than 2 km² is settled (La Graciosa, El Hierro and the southern
   tip of Tenerife): so little land has no clear best fit.

A shift is written in metres to the north and to the east of the true position.

Outputs
  docs/figures/data/settlement_years_moved.csv
  docs/figures/data/settlement_years_position.csv

    python scripts/analysis_27_where_the_years_were.py

Three files of December 2026 are needed, which a build no longer makes. They stay on the server:
save each under data/processed/ in the folder of its layer.
  https://data.sensisat.org/settlement-era-a/archipelago.tif
  https://data.sensisat.org/settlement-era-a/archipelago-aligned.tif
  https://data.sensisat.org/settlement-era-b/archipelago.tif
"""

from __future__ import annotations

import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import derive
from sensisat import encoding as enc
from sensisat.catalog import mosaic_path
from sensisat.config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG, FIGURES, ISLAND_BBOX, PROCESSED, RAW
from sensisat.datasets import wsf
from sensisat.grid import PIXEL_DEG, for_island, parts_of, snap
from sensisat.raster import area_km2

OUT = FIGURES / "data"
# The files of December 2026 by name: later ones stand on the places of another release.
NEW = PROCESSED / "settlement-era-a" / "archipelago-aligned.tif"
OLD = NEW.with_name("archipelago.tif")
PLACES = PROCESSED / "settlement-era-b" / "archipelago.tif"
REACH = 6                                       # 10 m squares, in each direction
LEAST_SETTLED_KM2 = 2                           # below it, WSF Evolution's own offset is not given
#: The edges of the tiles that cross an island, where the join changed from one to the next.
NORTH_EDGE, WEST_EDGE, EAST_EDGE = 28.01018921107398, -17.98984154283436, -14.010215002656471


def part_of(island: str, lon: np.ndarray, lat: np.ndarray) -> list[tuple[str, str, np.ndarray]]:
    """(part, tile, where) for the parts of an island that come from different tiles."""
    everywhere = np.ones((lat.size, lon.size), bool)
    south, west, far_west = (lat < NORTH_EDGE)[:, None], (lon < WEST_EDGE)[None], (lon < EAST_EDGE)[None]
    if island == "Gran Canaria":
        return [("south", "-16_26", everywhere & south), ("north", "-16_28", everywhere & ~south)]
    if island == "Tenerife":
        return [("south", "-18_26", everywhere & south), ("north", "-18_28", everywhere & ~south)]
    if island == "El Hierro":
        return [("west", "-20_26", everywhere & west), ("east", "-18_26", everywhere & ~west)]
    if island == "Fuerteventura":
        return [("west", "-16_28", everywhere & far_west), ("east", "-14_28", everywhere & ~far_west)]
    tile = "-14_28" if island in ("Lanzarote", "La Graciosa") else "-18_28"
    return [("all", tile, everywhere)]


def read(path, transform, shape) -> np.ndarray:
    with rasterio.open(path) as src:
        n = parts_of(src.transform)
        col, row = (round(v) for v in ~src.transform * (transform.c, transform.f))
        return src.read(1, window=Window(col, row, shape[1] * n, shape[0] * n), boundless=True, fill_value=0)


def tile_years(tile: str, transform, shape) -> np.ndarray:
    with rasterio.open(RAW / "wsf_evolution" / f"WSFevolution_v1_{tile}.tif") as src, WarpedVRT(
            src, crs="EPSG:4326", transform=transform, width=shape[1], height=shape[0],
            resampling=Resampling.nearest, nodata=0) as on_grid:
        years = on_grid.read(1)
    # The warper writes a measured 0 as 1 (issue #32), so anything that is not a year is 0.
    return np.where((years >= 1985) & (years <= 2015), years, 0).astype("int16")


def best_shift(score) -> tuple[float, float, float, float]:
    """(rows, columns, the best score, the score at no shift), with the peak read between squares."""
    span = range(-REACH, REACH + 1)
    table = np.array([[score(dr, dc) for dc in span] for dr in span])
    r, c = np.unravel_index(table.argmax(), table.shape)

    def peak(line, at):
        if not 0 < at < 2 * REACH:
            return at
        a, b, d = line[at - 1:at + 2]
        return at + (.5 * (a - d) / (a - 2 * b + d) if a - 2 * b + d else 0)
    return peak(table[:, c], r) - REACH, peak(table[r], c) - REACH, table[r, c], table[REACH, REACH]


def island(name: str) -> tuple[dict, list[dict]]:
    transform, shape = for_island(name)
    land = derive.island_mask(name, transform, shape)
    old, new = (np.where(land, read(p, transform, shape), 0) for p in (OLD, NEW))
    later = np.where(land, read(PLACES, transform, shape), 0) == 1
    fine = read(mosaic_path(PROCESSED, "buildings-dated"), transform, shape)
    fine = (fine > 0) & (fine <= 2015 - enc.YEAR_OFFSET)
    buildings = fine.reshape(shape[0], 2, shape[1], 2).any(axis=(1, 3)) & land

    def km2(where) -> float:
        return area_km2(where, transform)
    nothing = enc.UNDATED
    row = {"island": name, "settled_km2": km2(new > 0),
           "places_that_differ": int(((old > 0) != (new > 0)).sum() + ((new > 0) != later).sum()),
           "changed_km2": km2(old != new), "got_a_year_km2": km2((old == nothing) & (new != nothing)),
           "lost_its_year_km2": km2((old != nothing) & (new == nothing)),
           "another_year_km2": km2((old != new) & (old != nothing) & (new != nothing)),
           "no_year_before_km2": km2(old == nothing), "no_year_after_km2": km2(new == nothing)}

    # How much of the land without a year has no WSF Evolution square on it or touching it.
    # 30 m pixels are 3 x 3 of ours, so "touching" is any of the eight 30 m pixels around.
    coarse, cells = snap(ISLAND_BBOX[name], 3 * PIXEL_DEG)
    years = wsf.evolution_on_grid(coarse, cells)
    seen = np.pad((years > 0) & (years <= 2015), 1)
    near = np.any([seen[1 + r:cells[0] + 1 + r, 1 + c:cells[1] + 1 + c] for r in (-1, 0, 1) for c in (-1, 0, 1)], axis=0)
    dc, dr = (round(3 * v) for v in ~coarse * (transform.c, transform.f))
    rows, cols = (np.arange(shape[0]) + dr) // 3, (np.arange(shape[1]) + dc) // 3
    row["no_year_and_none_near_km2"] = km2((new == nothing) & ~near[np.ix_(rows, cols)])

    lon = transform.c + (np.arange(shape[1]) + .5) * transform.a
    lat = transform.f + (np.arange(shape[0]) + .5) * transform.e
    positions = []
    for part, tile, where in part_of(name, lon, lat):
        truth = np.pad(tile_years(tile, transform, shape), REACH)
        entry = {"island": name, "part": part, "tile": tile, "settled_km2": km2((new > 0) & where)}
        settled = np.nonzero((new > 0) & where)
        middle = math.cos(math.radians(lat[settled[0]].mean()))
        north, east = PIXEL_DEG * EARTH_MERIDIONAL_M_PER_DEG, PIXEL_DEG * EARTH_EQUATORIAL_M_PER_DEG * middle

        def under(at, dr, dc, truth=truth):
            return truth[at[0] + REACH + dr, at[1] + REACH + dc]

        for label, layer in (("before", old), ("after", new)):
            years = layer[settled].astype("int16")
            years = np.where(years == nothing, 0, years + enc.YEAR_OFFSET)

            def agreement(dr, dc, at=settled, years=years):
                return float((under(at, dr, dc) == years).mean())
            r, c, best, at_zero = best_shift(agreement)
            # The layer shows at a square what the tile has r rows further south: drawn too far north.
            entry |= {f"{label}_north_m": round(r) * north, f"{label}_east_m": -round(c) * east,
                      f"{label}_match_pct": 100 * at_zero, f"{label}_best_match_pct": 100 * best}
        # The same ground is asked at every shift, so both counts below are of one population.
        ground = where & land
        seen = {(dr, dc): int((truth[REACH + dr:REACH + dr + shape[0], REACH + dc:REACH + dc + shape[1]] > 0)[ground].sum())
                for dr in range(-REACH, REACH + 1) for dc in range(-REACH, REACH + 1)}
        for label, other in (("tracker", later), ("buildings", buildings)):
            at = np.nonzero(other & where)

            def overlap(dr, dc, at=at, seen=seen):
                both = int((under(at, dr, dc) > 0).sum())
                return both / (seen[dr, dc] + at[0].size - both)
            r, c, best, at_zero = best_shift(overlap)
            if entry["settled_km2"] < LEAST_SETTLED_KM2:
                r = c = math.nan
            # WSF Evolution fits best when read r rows further south: it lies that far south itself.
            entry |= {f"own_north_m_{label}": -r * north, f"own_east_m_{label}": c * east,
                      f"overlap_{label}": at_zero, f"best_overlap_{label}": best}
        positions.append(entry)
    return row, positions


def main() -> None:
    if missing := [str(path) for path in (OLD, NEW, PLACES) if not path.exists()]:
        raise SystemExit(f"{', '.join(missing)} missing: see the end of this script's description")
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(island, ISLAND_BBOX))
    moved = pd.DataFrame([row for row, _ in results])
    total = moved.drop(columns="island").sum()
    moved = pd.concat([moved, pd.DataFrame([{"island": "all islands", **total}])], ignore_index=True)
    moved["changed_pct"] = 100 * moved["changed_km2"] / moved["settled_km2"]
    for when in ("before", "after"):
        moved[f"no_year_{when}_pct"] = 100 * moved[f"no_year_{when}_km2"] / moved["settled_km2"]
    moved["none_near_pct_of_no_year"] = 100 * moved["no_year_and_none_near_km2"] / moved["no_year_after_km2"]
    moved["places_that_differ"] = moved["places_that_differ"].astype(int)
    moved = moved.round({c: 1 if "_pct" in c else 2 for c in moved.columns if c != "island"})
    position = pd.DataFrame([p for _, ps in results for p in ps])
    position = position.round({c: 3 if "overlap" in c else 2 if "km2" in c else 1 for c in position.columns[3:]})
    pd.set_option("display.width", 250, "display.max_columns", 40)
    print(moved.to_string(index=False), "\n")
    print(position.to_string(index=False))
    moved.to_csv(OUT / "settlement_years_moved.csv", index=False)
    position.to_csv(OUT / "settlement_years_position.csv", index=False)


if __name__ == "__main__":
    main()
