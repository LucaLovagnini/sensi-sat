"""Analysis 22 — extent against surface from ONE source, and why WSF Evolution jumps.

The public page used to show extent and surface growth 1990-2015 from two products:
extent from WSF Evolution (Fuerteventura +400 %), surface from GHSL (+162 %), and read
the difference as "sprawl". Two products differ by method as well as by quantity, and
58 % of that +400 % arrives in two single years. So this measures both quantities from
the cadastre alone, and asks what the jumps are.

1. Extent and surface from the published `buildings-dated` layer. Surface is the ground
   covered by buildings dated by a year; extent is the area of the WSF Evolution 30 m
   pixels holding any of it. Undated buildings are left out of both. Limits: the register
   lists only what still stands, and a comprehensive renovation takes a new year.
2. Of the pixels where the register has a building by 1990, and which WSF Evolution
   detects at any time: the year it first detects them. A share in 1994 or 2000 is
   building the satellite record saw late, not building of those years.
3. The producer's own Input Data Consistency score: how good the Landsat images of each
   place and year are, 6 (very good) to 1 (very low). Mean over the island's land.

Outputs, 1 and 2 with the pixel size of the building layer in the name, because they
read it. m0_extent_surface_cadastre.csv and m0_wsf_first_seen.csv, without a size, are
the measurement on the 10 m layer, published until the layer went to 5 m (issue #86);
they are kept as they were.
  docs/figures/data/m0_extent_surface_cadastre_5m.csv
  docs/figures/data/m0_wsf_first_seen_5m.csv
  docs/figures/data/m0_wsf_image_quality.csv

    python scripts/analysis_22_extent_and_surface_one_source.py [--islands "Lanzarote"]
    python scripts/analysis_22_extent_and_surface_one_source.py --growth-only
        # 1 and 2 only: skips the image quality scores of 3 and their download. It still
        # needs the WSF Evolution tiles, and fetches those that are not on disk.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import rasterio
from rasterio.merge import merge
from rasterio.windows import from_bounds

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import grid, zones
from sensisat.catalog import mosaic_path
from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED, RAW
from sensisat.datasets import wsf
from sensisat.download import fetch
from sensisat.encoding import YEAR_OFFSET
from sensisat.layers import LAYERS
from sensisat.raster import area_km2
from sensisat.stats import zone_masks

OUT = FIGURES / "data"
FIRST, LAST = 1990, 2015
JUMPS = (1994, 2000)
UNDATED = 255
IDC = "https://download.geoservice.dlr.de/WSF_EVO/files/idcscore/IDC_Score_{lon}_{lat}.tif"
TILE_MARGIN = 0.01        # each tile reaches this far past its 2 degrees


def image_quality(name: str, polygon) -> list[dict]:
    bbox = ISLAND_BBOX[name]
    x0, y0, x1, y1 = polygon.total_bounds
    tiles = [(lon, lat) for lon, lat in wsf.tiles_for_bbox(tuple(polygon.total_bounds))
             if lon - TILE_MARGIN < x1 and lon + 2 + TILE_MARGIN > x0
             and lat - TILE_MARGIN < y1 and lat + 2 + TILE_MARGIN > y0]
    # A tile the margin of its neighbour already covers would be 140 MB for nothing.
    tiles = [(lon, lat) for lon, lat in tiles if not (lat + 2 - y0 < TILE_MARGIN and len(tiles) > 1)]
    paths = [fetch(IDC.format(lon=lon, lat=lat), RAW / "wsf_evolution_idc" / f"IDC_Score_{lon}_{lat}.tif",
                   quiet=True).path for lon, lat in tiles]
    rows, land, ever = [], None, None
    sources = [rasterio.open(p) for p in paths]
    for band, label in enumerate(sources[0].descriptions, 1):
        score, transform = merge(sources, bounds=bbox, indexes=[band], method="max")
        if land is None:
            land = zone_masks(polygon, transform, score[0].shape, sources[0].crs)[name]
        values = score[0][land]
        ever = values > 0 if ever is None else ever | (values > 0)
        scored = values[values > 0]              # 0 is "no score": El Hierro has none in 1985
        rows.append({"island": name, "year": int(label[-4:]),
                     "mean_score": round(float(scored.mean()), 2) if scored.size else None,
                     "low_or_very_low_pct": round(100 * float((scored <= 2).mean()), 1) if scored.size else None,
                     "no_score_pct": round(100 * float((values == 0).mean()), 1)})
    assert ever.mean() > 0.98, f"{name}: land that never has a score, a tile is missing"
    return rows


def quality_of(name: str) -> list[dict]:
    isl = zones.islands()
    return image_quality(name, isl[isl["name"] == name])


def squares_holding_any(built: np.ndarray, at, transform, shape: tuple[int, int]) -> np.ndarray:
    """The large pixels that hold any of the small ones in `built`.

    Every large pixel must be cut into whole small ones, and is then asked about its own and no
    others. GDAL's `max` is not used for it: it also asks the neighbours that touch the edge within
    its rounding error, which made the extents of the seven larger islands 6 to 10 % too large (issue #128).
    """
    parts = round(transform.a / at.a)
    if not grid.nests((at, built.shape), (transform, shape), parts):
        raise ValueError("the small pixels do not divide the large ones evenly")
    return built.reshape(shape[0], parts, shape[1], parts).any(axis=(1, 3))


def measure(name: str) -> tuple[dict, dict]:
    isl = zones.islands()
    polygon = isl[isl["name"] == name]
    evo, transform, crs = wsf.load("wsf_evolution", ISLAND_BBOX[name])
    land = zone_masks(polygon, transform, evo.shape, crs)[name]

    with rasterio.open(mosaic_path(PROCESSED, "buildings-dated")) as src:
        bounds = rasterio.transform.array_bounds(*evo.shape, transform)
        window = from_bounds(*bounds, src.transform).round_offsets().round_lengths()
        codes = src.read(1, window=window, boundless=True, fill_value=0)
        at, code_crs = src.window_transform(window), src.crs
    assert code_crs == crs, f"{name}: the two rasters are in different coordinates"
    year = np.where((codes > 0) & (codes < UNDATED), codes.astype(int) + YEAR_OFFSET, 0)
    on_land = zone_masks(polygon, at, codes.shape, code_crs)[name]

    def extent(y: int) -> np.ndarray:
        """The 30 m pixels holding any building dated up to `y`."""
        return squares_holding_any((year > 0) & (year <= y) & on_land, at, transform, evo.shape) & land

    grew = {}
    for y in (FIRST, LAST):
        grew[f"extent_{y}"] = area_km2(extent(y), transform)
        grew[f"surface_{y}"] = area_km2((year > 0) & (year <= y) & on_land, at)
    row = {"island": name, **{k: round(v, 2) for k, v in grew.items()}}
    for q in ("extent", "surface"):
        row[f"{q}_growth_pct"] = round(100 * (grew[f"{q}_{LAST}"] / grew[f"{q}_{FIRST}"] - 1), 1)

    known = extent(FIRST) & (evo > 0)
    total = area_km2(known, transform)
    seen = {"island": name, "km2": round(total, 2),
            f"by_{FIRST}_pct": round(100 * area_km2(known & (evo <= FIRST), transform) / total, 1),
            **{f"in_{j}_pct": round(100 * area_km2(known & (evo == j), transform) / total, 1) for j in JUMPS}}
    seen["other_years_pct"] = round(100 - seen[f"by_{FIRST}_pct"] - sum(seen[f"in_{j}_pct"] for j in JUMPS), 1)
    return row, seen


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--islands", help="comma-separated; the default is every island")
    ap.add_argument("--growth-only", action="store_true",
                    help="skip the image quality scores, which do not depend on our layers")
    args = ap.parse_args()
    names = [n.strip() for n in args.islands.split(",")] if args.islands else list(ISLAND_BBOX)
    # A name given twice would pass for a full run below, and replace the recorded tables.
    if len(set(names)) < len(names) or not set(names) <= set(ISLAND_BBOX):
        ap.error(f"--islands takes each name once, from: {', '.join(ISLAND_BBOX)}")
    every, size = len(names) == len(ISLAND_BBOX), f"{LAYERS['buildings-dated'].resolution_m}m"
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(measure, names))
        grew, seen = pd.DataFrame([r[0] for r in results]), pd.DataFrame([r[1] for r in results])
        print(grew.to_string(index=False), "\n\n", seen.to_string(index=False), "\n", sep="")
        if every:
            grew.to_csv(OUT / f"m0_extent_surface_cadastre_{size}.csv", index=False)
            seen.to_csv(OUT / f"m0_wsf_first_seen_{size}.csv", index=False)
        if args.growth_only:
            return
        quality = pd.DataFrame([q for rows in pool.map(quality_of, names) for q in rows])
    print(quality.pivot(index="year", columns="island", values="mean_score").to_string())
    if every:
        quality.to_csv(OUT / "m0_wsf_image_quality.csv", index=False)


if __name__ == "__main__":
    main()
