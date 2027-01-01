"""Analysis 17 — CORINE 2018's artificial surfaces, per island.

The number at the top of the page's table of datasets. It was a one-off measurement whose
script was not kept; this one, written on 2026-12-24, repeats it from the same file and
says how close it comes. It does not overwrite the recorded table: the difference, if any,
is what a reader of `docs/figures/data/m0_corine_2018.csv` should know.

CORINE is a map of polygons, so nothing is counted in pixels: the artificial classes (codes
1xx) are cut to the island outlines and measured in an equal-area projection (EPSG:3035).

Needs data/raw/corine/CLC2018/CLC2018_ES.gpkg (CNIG, behind a login; see fetch_m0.py).

    python scripts/analysis_17_corine.py
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

from sensisat import archives, zones
from sensisat.config import FIGURES, ISLAND_BBOX, RAW

SOURCE = RAW / "corine" / "CLC2018" / "CLC2018_ES.gpkg"
EQUAL_AREA = "EPSG:3035"


def main() -> None:
    archives.check(SOURCE.parents[1] / "CLC2018_GPKG.zip", SOURCE.parent)
    corine = gpd.read_file(SOURCE, layer="CLC18_ES_Canarias").to_crs(EQUAL_AREA)
    artificial = corine[corine["CODE_18"].astype(str).str.startswith("1")].copy()
    artificial["geometry"] = artificial.geometry.make_valid()
    islands = zones.islands().to_crs(EQUAL_AREA).set_index("name")
    recorded = pd.read_csv(FIGURES / "data" / "m0_corine_2018.csv").set_index("island")["artificial_km2"]

    rows = [{"island": name, "km2": artificial.clip(islands.loc[[name]]).area.sum() / 1e6} for name in ISLAND_BBOX]
    d = pd.DataFrame(rows).set_index("island")
    d["recorded"] = recorded
    d.loc["archipelago"] = d.sum()
    d["difference"] = d["km2"] - d["recorded"]
    print(d.round(2).to_string())


if __name__ == "__main__":
    main()
