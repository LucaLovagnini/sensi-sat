"""Analysis 30 — the thin lines beside greenhouses in the two settlement layers (issue #129).

WSF Tracker, the satellite map that gives the places of both layers, takes most greenhouses for
buildings, so we cut the greenhouses of the Canary Islands' crop survey out of it. Its squares are
10 m wide and do not follow the plot, so a rim of a greenhouse can stay: on the map, a thin line with
no building near. This measures how much of the layers that is, and if it is worth a change.

1. **Edges.** Squares of a layer that touch a square taken out as a greenhouse, and have no
   registered building within 15 m (as in analysis 29). A shed, a tank or a yard beside a greenhouse
   looks the same, so this is the most that can be an edge among the squares that touch.
2. **By distance.** The same land without a building near, in rings one square wide around the
   greenhouses. If nothing but sheds and yards were there, the first ring would look like the second.
   What the first has more is the edge.
3. **A wider cut.** What would go if one more square were taken out all around the greenhouses, and
   how much of it holds a registered building.
4. **Is one map displaced?** The outlines are laid over WSF Tracker and moved in steps of a quarter
   of a square until they cover the most marked ground. Where that is best says how far the two lie
   apart. The register's buildings are asked the same. If both outlines give the same answer, it is
   WSF Tracker that lies to one side, and not the crop survey. Copernicus Imperviousness, another
   satellite's map, is laid over the buildings as a control.
5. **What correcting it would change**: the cut made again with the greenhouses moved by that much.

Needs a build and the source files. Takes about eight minutes.

    python scripts/analysis_30_greenhouse_edges.py

Outputs: docs/figures/data/greenhouse_edges.csv, greenhouse_edges_by_distance.csv,
greenhouse_edges_shift.csv, greenhouse_edges_if_moved.csv
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from affine import Affine
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_cdt, maximum_filter
from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis_29_compare_datasets import DEGREES, OUT, distance_m, published  # noqa: E402

from sensisat import derive, grid  # noqa: E402
from sensisat import encoding as enc  # noqa: E402
from sensisat.config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG, ISLAND_BBOX  # noqa: E402
from sensisat.datasets import cadastre, copernicus, crops  # noqa: E402
from sensisat.datasets import wsf_tracker as wt  # noqa: E402
from sensisat.raster import area_km2, resample_to, row_areas_m2  # noqa: E402

NEAR_M = 15
RINGS = 20
QUARTERS = 4                     # an outline is moved by this part of a square at a time
REACH = 6                        # so many steps to each side: 15 m
SEALED_FROM = 30                 # % of a square of Imperviousness that counts as marked
ALL = "all islands"


def metres_per_degree(transform, shape) -> tuple[float, float]:
    """To the east and to the north, in the middle of the island."""
    lat = transform.f + shape[0] / 2 * transform.e
    return EARTH_EQUATORIAL_M_PER_DEG * math.cos(math.radians(lat)), EARTH_MERIDIONAL_M_PER_DEG


def near_a_building(transform, shape) -> tuple[np.ndarray, np.ndarray]:
    """The squares with a registered building in them, and those within NEAR_M of one."""
    fine, small = grid.split(transform, shape, 2)
    drawn = published("buildings-dated", fine, small) > 0
    return tuple(m.reshape(shape[0], 2, shape[1], 2).any(axis=(1, 3)) for m in (drawn, distance_m(drawn, fine) <= NEAR_M))


def beside(mask: np.ndarray, rows: int, columns: int) -> np.ndarray:
    """The squares that lie `rows` down and `columns` to the right of one in `mask`."""
    return np.roll(mask, (rows, columns), (0, 1))


def sides(edge: np.ndarray, out: np.ndarray) -> dict[str, np.ndarray]:
    """The edges that lie directly north, south, west and east of a square taken out."""
    return {"edge_north_km2": edge & beside(out, -1, 0), "edge_south_km2": edge & beside(out, 1, 0),
            "edge_west_km2": edge & beside(out, 0, -1), "edge_east_km2": edge & beside(out, 0, 1)}


def points_in(outlines: gpd.GeoDataFrame, transform, shape) -> np.ndarray:
    """(row, column), in quarters of a square, of each quarter that has its centre in an outline."""
    found, strip = [np.zeros((2, 0), "int32")], 512
    for top in range(0, shape[0], strip):
        height = min(strip, shape[0] - top)
        at = transform * Affine.translation(0, top)
        ground = box(*grid.bounds_of(at, (height, shape[1])))
        here = outlines.geometry.iloc[outlines.sindex.query(ground)]
        if len(here):
            fine, small = grid.split(at, (height, shape[1]), QUARTERS)
            row, column = np.nonzero(rasterize(((g, 1) for g in here), small, transform=fine, dtype="uint8"))
            found.append(np.stack([row + top * QUARTERS, column]).astype("int32"))
    return np.concatenate(found, axis=1)


def registered(island: str) -> gpd.GeoDataFrame:
    """The registered buildings that stand on this island. The boxes of Lanzarote and La Graciosa overlap
    and one town hall registers both, so without this some would count on each."""
    found = []
    for code in cadastre.codes_for(island):
        houses = cadastre.buildings(code)[["geometry"]]
        houses = houses[houses.geometry.notna() & ~houses.geometry.is_empty]
        found.append(houses[cadastre.island_of_each(code, houses.geometry) == island])
    return pd.concat(found).to_crs(DEGREES)


def ground_of(points: np.ndarray, transform, shape) -> float:
    """km2 of the quarters of a square in `points`, each with the size that it has in its own row."""
    fine, small = grid.split(transform, shape, QUARTERS)
    return float(row_areas_m2(small, fine)[points[0], 0].sum() / 1e6)


def overlaps(points: np.ndarray, marked: np.ndarray) -> np.ndarray:
    """How many of the points fall on a marked square, with the points moved by each number of
    quarters down (rows) and to the right (columns)."""
    steps = range(-REACH, REACH + 1)
    out = np.zeros((len(steps), len(steps)))
    for i, down in enumerate(steps):
        row = np.clip((points[0] + down) // QUARTERS, 0, marked.shape[0] - 1)
        for j, right in enumerate(steps):
            out[i, j] = np.count_nonzero(marked[row, np.clip((points[1] + right) // QUARTERS, 0, marked.shape[1] - 1)])
    return out


def best(scores: np.ndarray) -> tuple[float, float]:
    """(down, right) in quarters of a square where the overlap is largest: the top of the curved
    surface that fits the scores around the highest one, so it can lie between two steps."""
    half = 2
    i, j = (int(np.clip(k, half, 2 * REACH - half)) for k in np.unravel_index(scores.argmax(), scores.shape))
    y, x = (k.ravel().astype(float) for k in np.mgrid[-half:half + 1, -half:half + 1])
    z = scores[i - half:i + half + 1, j - half:j + half + 1].ravel() / max(scores.max(), 1)
    _, px, py, xx, xy, yy = np.linalg.lstsq(np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], 1), z, rcond=None)[0]
    right, down = np.linalg.solve([[2 * xx, xy], [xy, 2 * yy]], [-px, -py])
    return i + down - REACH, j + right - REACH


def main() -> None:
    if wt.RELEASE != "World_WSF_2607":
        raise SystemExit("the figures of this analysis are of WSF Tracker's release 2607")
    edges, rings, moved, scores, shifts = [], [], [], {}, []
    for island in ISLAND_BBOX:
        t, shape = grid.for_island(island)
        land = derive.island_mask(island, t, shape)
        tracker, at, _ = wt.load(ISLAND_BBOX[island])
        if not grid.same_grid((at, tracker.shape), (t, shape)):
            raise SystemExit(f"{island}: WSF Tracker and the published layers are not on the same squares")
        outlines = crops.parcels(island)
        outlines = outlines[outlines.geometry.notna() & ~outlines.geometry.is_empty]
        plastic = crops.greenhouse_mask(island, transform=t, shape=shape)[0].astype(bool)
        out = (tracker > 0) & plastic & land
        # The box of Lanzarote has La Graciosa in it, and the other way round: this island only.
        first = np.where(land, published("settlement-era-a", t, shape), 0)
        since = np.where(land, published("settlement-era-b", t, shape), 0)
        house, near = near_a_building(t, shape)
        touches, rim = maximum_filter(out, 3) & ~out, maximum_filter(plastic, 3) & ~plastic
        layers = {"to 2015": first > 0, "to 2015, without a year": first == enc.UNDATED, "added since 2016": since > 1,
                  "both": since > 0}
        for name, built in layers.items():
            edge = built & touches & ~near
            parts = {"km2": built, "edge_km2": edge, "wider_cut_km2": built & rim, "wider_cut_building_km2": built & rim & house,
                     "wider_cut_near_building_km2": built & rim & near, **sides(edge, out)}
            edges.append({"island": island, "layer": name, **{k: area_km2(m, t) for k, m in parts.items()}})
        if plastic.any():
            away = distance_transform_cdt(~plastic, metric="chessboard")
            for ring in range(1, RINGS + 1):
                ground = (away == ring) & land & ~near
                rings.append({"squares_from_a_greenhouse": ring, "ground_km2": area_km2(ground, t),
                              **{name: area_km2(ground & built, t) for name, built in layers.items()}})

        east, north = metres_per_degree(t, shape)
        step_x, step_y = east * t.a / QUARTERS, -north * t.a / QUARTERS     # one step right, one step down
        imd, imd_at, imd_crs = copernicus.load("imd_2024", ISLAND_BBOX[island])
        sealed = resample_to(np.where(imd <= 100, imd, 0), imd_at, imd_crs, t, shape, DEGREES) >= SEALED_FROM
        points = {"greenhouses": points_in(outlines, t, shape), "registered buildings": points_in(registered(island), t, shape)}
        for what, marked, against in (("WSF Tracker", tracker > 0, "greenhouses"),
                                      ("WSF Tracker", tracker > 0, "registered buildings"),
                                      ("Copernicus Imperviousness 2024", sealed, "registered buildings")):
            s = overlaps(points[against], marked)
            if not s.any():
                continue
            # In metres before they are added up, a step is a little wider on a southern island: by 1 %.
            scores.setdefault((what, against), []).append((s, step_x, step_y))
            down, right = best(s)
            shifts.append({"map": what, "against": against, "island": island, "outlines_km2": ground_of(points[against], t, shape),
                           "east_m": right * step_x, "north_m": down * step_y})
        print(f"{island}: done", flush=True)
        moved.append((island, t, shape, land, tracker > 0, near, outlines))

    for (what, against), found in scores.items():
        down, right = best(sum(s for s, _, _ in found))
        step_x, step_y = (np.average([f[k] for f in found], weights=[f[0].max() for f in found]) for k in (1, 2))
        km2 = sum(r["outlines_km2"] for r in shifts if (r["map"], r["against"]) == (what, against))
        shifts.append({"map": what, "against": against, "island": ALL, "outlines_km2": km2,
                       "east_m": right * step_x, "north_m": down * step_y})
    s = pd.DataFrame(shifts).sort_values(["map", "against"], kind="stable").round({"outlines_km2": 5, "east_m": 1, "north_m": 1})
    s.to_csv(OUT / "greenhouse_edges_shift.csv", index=False)
    print("\nHow far each map lies from the outlines\n" + s.to_string(index=False))

    d = pd.DataFrame(edges)
    d = pd.concat([d, d.drop(columns="island").groupby("layer", sort=False).sum().reset_index().assign(island=ALL)])
    d.insert(4, "edge_pct", (100 * d["edge_km2"] / d["km2"]).round(1))
    d = d.round(5)
    d.to_csv(OUT / "greenhouse_edges.csv", index=False)
    print("\n" + d[d["island"] == ALL].drop(columns="island").to_string(index=False))

    r = pd.DataFrame(rings).groupby("squares_from_a_greenhouse").sum()
    for name in list(layers):
        r[f"{name}, pct"] = (100 * r[name] / r["ground_km2"]).round(2)
    r = r.round(5)
    r.to_csv(OUT / "greenhouse_edges_by_distance.csv")
    print("\n" + r.to_string())
    for name in layers:
        like_second = r.loc[1, name] - r.loc[1, "ground_km2"] * r.loc[2, f"{name}, pct"] / 100
        like_far = r.loc[1, name] - r.loc[1, "ground_km2"] * r.loc[RINGS // 2 + 1:, name].sum() / r.loc[RINGS // 2 + 1:, "ground_km2"].sum()
        print(f"  {name}: the first ring has {like_second:.2f} km2 more than if it were like the second, "
              f"and {like_far:.2f} more than if it were like the ones from {RINGS // 2 + 1} on")

    whole = s[(s["map"] == "WSF Tracker") & (s["against"] == "greenhouses") & (s["island"] == ALL)].iloc[0]
    again = []
    for island, t, shape, land, marked, near, outlines in moved:
        east, north = metres_per_degree(t, shape)
        for label, x, y in (("where they are", 0, 0), ("moved", whole["east_m"] / east, whole["north_m"] / north)):
            placed = outlines.geometry.translate(x, y)
            plastic = rasterize(((g, 1) for g in placed), shape, transform=t, dtype="uint8") > 0 if len(placed) else np.zeros(shape, bool)
            out, left = marked & plastic & land, marked & land & ~plastic
            edge = left & maximum_filter(out, 3) & ~near
            again.append({"greenhouses": label, "island": island, "stays_km2": area_km2(left, t), "edge_km2": area_km2(edge, t),
                          **{k: area_km2(m, t) for k, m in sides(edge, out).items()}})
    again = pd.DataFrame(again).drop(columns="island").groupby("greenhouses", sort=False).sum().round(5)
    again.to_csv(OUT / "greenhouse_edges_if_moved.csv")
    print(f"\nThe cut made again with the greenhouses moved by {whole['east_m']} m east and {whole['north_m']} m north:\n{again.to_string()}")


if __name__ == "__main__":
    main()
