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
   the newer one covers 26-52 % less ground; that is its smaller squares, not a smaller
   settlement.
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
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds

from sensisat import encoding as enc
from sensisat import zones
from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED
from sensisat.datasets import cadastre, wsf
from sensisat.raster import row_areas_m2
from sensisat.stats import zone_masks

OUT = FIGURES / "data"
ROUND_YEARS = {1900, 1910, 1920, 1930, 1940, 1950, 1960, 1970, 1975, 1980}


def km2_grid(shape, transform) -> np.ndarray:
    return np.broadcast_to(np.asarray(row_areas_m2(shape, transform)), shape) / 1e6


def read_layer(name: str, bounds):
    with rasterio.open(PROCESSED / name / "archipelago.tif") as src:
        window = from_bounds(*bounds, src.transform).round_offsets().round_lengths()
        return src.read(1, window=window, boundless=True, fill_value=0), src.window_transform(window), src.crs


def years_of(code: str) -> Counter:
    g = cadastre.buildings(code)
    return Counter(g.loc[g["year"] > 0, "year"].tolist())


def seam(name: str) -> dict:
    isl = zones.islands()
    evo, transform, crs = wsf.load("wsf_evolution", ISLAND_BBOX[name])
    land = zone_masks(isl[isl["name"] == name], transform, evo.shape, crs)[name]
    codes, at, code_crs = read_layer("settlement-era-b", rasterio.transform.array_bounds(*evo.shape, transform))
    # Everything standing by 2016-07, on this island only: Lanzarote's box holds La Graciosa too.
    first = (codes == 1) & zone_masks(isl[isl["name"] == name], at, codes.shape, code_crs)[name]
    coarse = np.zeros(evo.shape, np.float32)
    reproject(first.astype(np.float32), coarse, src_transform=at, src_crs=code_crs,
              dst_transform=transform, dst_crs=crs, resampling=Resampling.max)
    area = km2_grid(evo.shape, transform)
    older = float(area[(evo > 0) & land].sum())
    row = {"island": name, "older_30m_km2": older, "newer_10m_km2": float(km2_grid(codes.shape, at)[first].sum()),
           "newer_on_30m_km2": float(area[(coarse > 0) & land].sum())}
    row = {k: round(v, 2) if k != "island" else v for k, v in row.items()}
    row["own_squares_pct"] = round(100 * (row["newer_10m_km2"] / older - 1), 1)
    row["same_squares_pct"] = round(100 * (row["newer_on_30m_km2"] / older - 1), 1)
    return row


def main() -> None:
    index = cadastre.build_index()
    with ProcessPoolExecutor(max_workers=4) as pool:
        per_code = dict(zip(sorted(index), pool.map(years_of, sorted(index)), strict=True))
        seams = pd.DataFrame(pool.map(seam, [n for n in ISLAND_BBOX if n != "La Graciosa"]))

    islands: dict[str, Counter] = {}
    for code, years in per_code.items():
        islands.setdefault(index[code]["island"], Counter()).update(years)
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
          f"{float(km2_grid(codes.shape, at)[inside & (codes != enc.NOT_BUILT)].sum()):.3f} km2")

    by_island.to_csv(OUT / "m0_round_years_to_1980.csv", index=False)
    seams.to_csv(OUT / "m0_seam_same_squares.csv", index=False)


if __name__ == "__main__":
    main()
