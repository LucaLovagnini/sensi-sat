"""Analysis 26 — how much larger a layer looks if you count its zoomed-out copies.

A Cloud-Optimized GeoTIFF holds smaller copies of its own picture ("overviews"), so that
a zoomed-out map does not have to read every pixel. In ours a pixel of a small copy is
coloured if anything beneath it is, or a lone village would vanish from the map. Adding up
such a copy therefore finds far more built-up land than there is. This measures how much
more, on the published settlement layer from 2016, for the islands together and for the
most and the least densely built of the larger ones.

Written for the page on how SensiSat works (issue #85). The same was measured on the
building layer in September 2026 (docs/viewer.md §5); this uses a satellite layer, whose
squares keep their size when the building layer changes.

Output: docs/figures/data/zoomed_out_copies.csv

    python scripts/analysis_26_zoomed_out_copies.py
"""

from __future__ import annotations

import pandas as pd
import rasterio
from rasterio.windows import Window, from_bounds
from rasterio.windows import transform as window_transform

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat.catalog import mosaic_path
from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED
from sensisat.raster import area_km2

LAYER = "settlement-era-b"
OUT = FIGURES / "data" / "zoomed_out_copies.csv"
PLACES = {"all islands": None, "Gran Canaria": ISLAND_BBOX["Gran Canaria"],
          "El Hierro": ISLAND_BBOX["El Hierro"]}


#: Rows read at a time. The whole layer in full detail would need more than 9 GB.
STRIP = 512


def coloured_km2(src: rasterio.DatasetReader, window: Window) -> float:
    """Area of the pixels holding anything inside a window, added up strip by strip."""
    total = 0.0
    for top in range(0, window.height, STRIP):
        strip = Window(window.col_off, window.row_off + top, window.width, min(STRIP, window.height - top))
        total += area_km2(src.read(1, window=strip) > 0, window_transform(strip, src.transform))
    return total


def measure() -> pd.DataFrame:
    """One row per place and copy: how many times smaller the copy is (1 = full detail),
    and the km² its coloured pixels cover."""
    path = mosaic_path(PROCESSED, LAYER)
    with rasterio.open(path) as src:
        factors = src.overviews(1)
    rows = []
    for level, factor in enumerate([1, *factors]):
        with rasterio.open(path, **({"OVERVIEW_LEVEL": level - 1} if level else {})) as src:
            for place, bbox in PLACES.items():
                if bbox is None:
                    window = Window(0, 0, src.width, src.height)
                else:
                    w = from_bounds(*bbox, src.transform)
                    window = Window(round(w.col_off), round(w.row_off), round(w.width), round(w.height))
                rows.append({"place": place, "times_smaller": factor, "km2": coloured_km2(src, window)})
    table = pd.DataFrame(rows)
    full = table[table.times_smaller == 1].set_index("place").km2
    table["times_the_real_area"] = (table.km2 / table.place.map(full)).round(1)
    table["km2"] = table.km2.round(3)       # facts.zoomed_out compares the first row with the build
    return table.sort_values(["place", "times_smaller"], ignore_index=True)


if __name__ == "__main__":
    table = measure()
    table.to_csv(OUT, index=False)
    print(table.to_string(index=False))
