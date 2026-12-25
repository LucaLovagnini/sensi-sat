"""Analysis 23 — explanations on the public page, tested instead of repeated.

After analysis 22 found that a likely story on the page was wrong, every other "because"
was put to the same question: is there a measurement behind it? These are the ones that
needed a new one.

1. Round years by island, among the buildings dated up to 1980 only. The page compared
   islands on the share among ALL dated buildings, which is lowest on Fuerteventura and
   Lanzarote because their buildings are newer, not because their old years are better.
2. How much building the register adds per year before and after the 2008 crash. The page
   said that a flat end "does not mean building slowed down"; it did slow down.
3. The two settlement datasets counted on the SAME 30 m squares. On its own 10 m squares
   the newer one covers 26-52 % less ground; that is mostly its smaller squares.
4. What the building layer still draws inside the Tajogaite lava.

Outputs
  docs/figures/data/m0_round_years_to_1980.csv
  docs/figures/data/m0_seam_same_squares.csv

    python scripts/analysis_23_testing_the_page.py
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window, from_bounds

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import encoding as enc
from sensisat import zones
from sensisat.catalog import mosaic_path
from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED
from sensisat.datasets import cadastre, wsf
from sensisat.grid import PIXEL_DEG, snap, split
from sensisat.raster import area_km2
from sensisat.stats import zone_masks

OUT = FIGURES / "data"
ROUND_YEARS = {1900, 1910, 1920, 1930, 1940, 1950, 1960, 1970, 1975, 1980}


def read_layer(name: str, bounds):
    with rasterio.open(mosaic_path(PROCESSED, name)) as src:
        window = from_bounds(*bounds, src.transform).round_offsets().round_lengths()
        return src.read(1, window=window, boundless=True, fill_value=0), src.window_transform(window), src.crs


def years_of(code: str) -> dict[str, Counter]:
    """How many buildings carry each year, by island."""
    g = cadastre.buildings(code)
    g = g[g["year"] > 0]
    years = g["year"].groupby(cadastre.island_of_each(code, g.geometry))
    return {island: Counter(y.tolist()) for island, y in years}


def seam(name: str) -> dict:
    """Both datasets on WSF Evolution's own 30 m squares, in their true position. Each holds
    exactly nine 10 m squares of ours (3 x 3), so nothing is resampled: they are counted.

    Until 2026-12-25 this read WSF Evolution through `wsf.load`, whose squares are up to 30 m
    out of place (issue #69). There a 10 m square could touch a 30 m one without having its
    centre in it, which gave a second rule and a second set of figures. Here they are the same.
    """
    isl = zones.islands()
    transform, shape = snap(ISLAND_BBOX[name], 3 * PIXEL_DEG)
    evo = wsf.evolution_on_grid(transform, shape)
    land = zone_masks(isl[isl["name"] == name], transform, shape, "EPSG:4326")[name]
    at, fine = split(transform, shape, 3)
    with rasterio.open(mosaic_path(PROCESSED, "settlement-era-b")) as src:
        col, row_ = (round(v) for v in ~src.transform * (at.c, at.f))
        codes = src.read(1, window=Window(col, row_, fine[1], fine[0]), boundless=True, fill_value=0)
    # Everything standing by 2016-07, on this island only: Lanzarote's box holds La Graciosa too.
    first = (codes == 1) & zone_masks(isl[isl["name"] == name], at, fine, "EPSG:4326")[name]
    inside = first.reshape(shape[0], 3, shape[1], 3).sum(axis=(1, 3))
    older = area_km2((evo > 0) & (evo <= 2015) & land, transform)
    row = {"island": name, "older_30m_km2": older, "newer_10m_km2": area_km2(first, at),
           "newer_on_30m_km2": area_km2((inside > 0) & land, transform)}

    def against_older(km2: float) -> float:
        return round(100 * (km2 / older - 1), 1)
    # The answer depends on when a 30 m square counts: as soon as one 10 m square in it is
    # settled, or when at least half of it is (five of the nine).
    row |= {"own_squares_pct": against_older(row["newer_10m_km2"]),
            "same_squares_pct": against_older(row["newer_on_30m_km2"]),
            "same_squares_half_pct": against_older(area_km2((inside >= 5) & land, transform))}
    return {k: round(v, 2) if k.endswith("km2") else v for k, v in row.items()}


def main() -> None:
    codes = sorted(cadastre.build_index())
    with ProcessPoolExecutor(max_workers=4) as pool:
        per_code = list(pool.map(years_of, codes))
        seams = pd.DataFrame(pool.map(seam, [n for n in ISLAND_BBOX if n != "La Graciosa"]))

    islands: dict[str, Counter] = {}
    for by_name in per_code:
        for name, years in by_name.items():
            islands.setdefault(name, Counter()).update(years)
    rows = []
    for name, years in islands.items():
        old = {y: n for y, n in years.items() if y <= 1980}
        rows.append({"island": name, "dated_to_1980": sum(old.values()),
                     "round_pct": round(100 * sum(n for y, n in old.items() if y in ROUND_YEARS) / sum(old.values()), 1)})
    by_island = pd.DataFrame(rows).sort_values("round_pct", ascending=False)
    print("1. round years among buildings dated up to 1980\n", by_island.to_string(index=False))

    every = sum(islands.values(), Counter())
    boom, after = (sum(every[y] for y in range(a, b + 1)) / (b + 1 - a) for a, b in ((2004, 2007), (2013, 2022)))
    print(f"\n2. buildings a year: {boom:,.0f} in 2004-2007, {after:,.0f} in 2013-2022")

    print("\n3. the newer settlement dataset against the older one\n", seams.to_string(index=False))

    lava = zones.nominatim_polygon("Tajogaite", key="tajogaite_lava_2021", want="bare_rock").to_crs(4326)
    codes, at, _ = read_layer("buildings-dated", lava.total_bounds)
    inside = ~geometry_mask(list(lava.geometry), codes.shape, at)
    print(f"\n4. buildings still drawn inside the lava: "
          f"{area_km2(inside & (codes != enc.NOT_BUILT), at):.3f} km2")

    by_island.to_csv(OUT / "m0_round_years_to_1980.csv", index=False)
    seams.to_csv(OUT / "m0_seam_same_squares.csv", index=False)


if __name__ == "__main__":
    main()
