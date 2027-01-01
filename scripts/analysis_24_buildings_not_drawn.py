"""Analysis 24 — how many registered buildings the building layer does not draw.

The layer colours a pixel only if a building covers the pixel's CENTRE. The total
area comes out right, because what is lost on small buildings is gained at the edges of
large ones, but a small building may cover no centre and then it is not on the map at all.
This counts those, per island, against the published grid: a building is drawn if its
outline covers at least one pixel centre.

This is the count that moved the layer from 10 m pixels to 5 m (issue #86): 71,382 of
474,292 buildings were not drawn at 10 m (15.1 %), 4,776 are not at 5 m (1.0 %).

Output, with the pixel size of the layer it read in the name. m0_buildings_not_drawn.csv,
without a size, is the measurement on the 10 m layer, kept as it was.
  docs/figures/data/m0_buildings_not_drawn_5m.csv

    python scripts/analysis_24_buildings_not_drawn.py
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import rasterio
import shapely
from rasterio.features import rasterize
from rasterio.windows import Window, from_bounds
from rasterio.windows import transform as window_transform

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat.catalog import mosaic_path
from sensisat.config import FIGURES, PROCESSED
from sensisat.datasets import cadastre
from sensisat.facts import stats
from sensisat.layers import LAYERS


def count(code: str) -> tuple[pd.DataFrame, np.ndarray]:
    """(one row per building with an outline: its island, and whether it covers no pixel
    centre; every outline's m²)."""
    with rasterio.open(mosaic_path(PROCESSED, "buildings-dated")) as src:
        grid = src.transform
    outlines = cadastre.buildings(code).geometry
    outlines = outlines[~(outlines.isna() | outlines.is_empty)]
    m2 = outlines.to_crs("EPSG:3035").area.to_numpy()       # after that line: one without an outline has no area
    if outlines.empty:
        return pd.DataFrame({"island": [], "not_drawn": []}), m2
    islands = cadastre.island_of_each(code, outlines)
    shapes = outlines.to_crs("EPSG:4326").to_numpy()
    w = from_bounds(*shapely.total_bounds(shapes), grid)
    window = Window(int(w.col_off) - 1, int(w.row_off) - 1, int(w.width) + 4, int(w.height) + 4)
    at = window_transform(window, grid)
    ids = rasterize(zip(shapes, range(1, len(shapes) + 1), strict=True),
                    out_shape=(window.height, window.width), transform=at, fill=0, dtype="int32")
    seen = np.zeros(len(shapes) + 1, bool)
    seen[np.unique(ids)] = True
    # Two outlines can share a pixel and only one keeps it, so each one that kept none is
    # tested by itself.
    missing = np.zeros(len(shapes), bool)
    for i in np.flatnonzero(~seen[1:]):
        x0, y0, x1, y1 = shapes[i].bounds
        cols = np.arange(int((x0 - at.c) / at.a) - 1, int((x1 - at.c) / at.a) + 2)
        rows = np.arange(int((y1 - at.f) / at.e) - 1, int((y0 - at.f) / at.e) + 2)
        x, y = np.meshgrid(at.c + (cols + .5) * at.a, at.f + (rows + .5) * at.e)
        missing[i] = not shapely.contains_xy(shapes[i], x.ravel(), y.ravel()).any()
    return pd.DataFrame({"island": islands, "not_drawn": missing}), m2


def main() -> None:
    codes = sorted(cadastre.build_index())
    with ProcessPoolExecutor(max_workers=4) as pool:
        counts = list(pool.map(count, codes))
    each = pd.concat([d for d, _ in counts if len(d)])
    d = each.groupby("island", as_index=False).agg(buildings=("not_drawn", "size"), not_drawn=("not_drawn", "sum"))
    d.loc[len(d)] = ["archipelago", d["buildings"].sum(), d["not_drawn"].sum()]
    d["not_drawn_pct"] = (100 * d["not_drawn"] / d["buildings"]).round(1)
    print(d.to_string(index=False))
    m2 = np.concatenate([a for _, a in counts])
    drawn = sum(p["headline_km2"] for p in stats()["buildings-dated"].values())
    print(f"median outline {np.median(m2):.0f} m2; outlines {m2.sum() / 1e6:.2f} km2, drawn {drawn:.2f} km2")
    d.to_csv(FIGURES / "data" / f"m0_buildings_not_drawn_{LAYERS['buildings-dated'].resolution_m}m.csv", index=False)


if __name__ == "__main__":
    main()
