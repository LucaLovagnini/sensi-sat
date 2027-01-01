"""Analysis 29 — what each original dataset counts as built: greenhouses, roads, and three claims
of the public page about them (issue #123).

The page has a table that compares the original datasets. Most of its cells come from the
producers' documents (docs/data-evaluation.md §13). Two columns also need a measurement, because
what a producer says it maps and what its map holds are not always the same:

1. **Greenhouses.** Of the ground of the greenhouses in the Canary Islands' own crop survey, how
   much each dataset counts as built. For the two datasets that give an amount and not a yes or
   no (Imperviousness and GHSL) it is the mean share that they call covered.
2. **Roads.** Points every 10 m along the middle of every paved road on OpenStreetMap, a free map
   of the world made by volunteers: the share of them that each dataset marks as built. Counted
   apart near a registered building (up to 50 m) and away from all of them, because a square of
   10 or 30 m holds the street and the house beside it together. Points in tunnels and near
   greenhouses are left out. The same points moved 100 m to the side say how much of the land
   beside the roads, away from every road, track and path, is marked too: a dataset that marks no more on the road than beside it does
   not see the road.
   Two choices could change the answer, so each is measured the other way too, away from
   buildings: a point counts if the square under it OR one of the eight around it is marked
   ("nearby"), and the small roads whose surface OpenStreetMap does not give count as paved
   ("with_unknown"). Without that second choice they are left out.
3. **Narrow roads.** The same for Copernicus Imperviousness alone, by the width that OpenStreetMap
   gives. Only a part of the roads has one. Points up to 50 m from a motorway are left out,
   because the squares of the motorway would count for the small road beside it.
4. **The picture of the building layer** on the page: how many outlines without a construction
   year are in it, and how large they are.
5. **Violet places.** How much of the land without a year is within 15 m of a registered building,
   and how much is near a greenhouse and no building, on all the islands and in the picture of the
   layer on the page. Of the second, how much touches a square of WSF Tracker's first map that we
   took out as a greenhouse: that is probably the edge of the greenhouse. And of the land without a year in "Settlement extent to 2015", how much is more
   than one square of WSF Evolution (30 m) away from everything that WSF Evolution ever marks.
6. **Between the houses.** Of the 10 m squares beside a registered building that hold neither a
   building nor any road, track or path, how much WSF Tracker marks, and how much the published layer
   does, which has no greenhouses: yards, gardens and the like.
   The page says that our settlement layers include a part of it, and few streets.

7. **CORINE's roads.** What CORINE calls the ground of the paved road away from buildings: a town
   (its classes 11x), an industrial or commercial area (121), its own class for roads (122), or
   another artificial area. In points out of a hundred of that road.

Each dataset is read in its own squares and at its own dates, so a greenhouse or a road newer
than the dataset counts as one that it misses. WSF Evolution ends in 2015 and CORINE in 2018.

Needs a build, and the roads: the extract "Canary Islands" of
https://download.geofabrik.de/africa/canary-islands.html (© OpenStreetMap contributors, ODbL)
saved as data/raw/osm/canary-islands-2026-12-31.osm.pbf. Only the file measured is accepted
(ROADS_SHA256): Geofabrik replaces it every day, so ours is kept with the other source data.

    python scripts/analysis_29_compare_datasets.py

Outputs: docs/figures/data/datasets_compared.csv, datasets_roads_by_width.csv,
datasets_page_claims.csv
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import rasterio.warp
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.windows import Window
from scipy.ndimage import distance_transform_edt, maximum_filter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import layer_pictures  # noqa: E402
from sensisat import archives, encoding as enc  # noqa: E402
from sensisat import grid, zones  # noqa: E402
from sensisat.catalog import mosaic_path  # noqa: E402
from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED, RAW, pixel_area_m2  # noqa: E402
from sensisat.datasets import cadastre, copernicus, crops, ghsl, wsf  # noqa: E402
from sensisat.datasets import wsf_tracker as wt  # noqa: E402
from sensisat.raster import area_km2, resample_to, row_areas_m2, weighted_km2  # noqa: E402
from sensisat.stats import zone_masks  # noqa: E402

OUT = FIGURES / "data"
ROADS = RAW / "osm" / "canary-islands-2026-12-31.osm.pbf"
ROADS_SHA256 = "c4f2300333ecc2c4b4fa2441ba6444ea2bac223b90ef2fd65b12a6ab073220a9"
CORINE = RAW / "corine" / "CLC2018" / "CLC2018_ES.gpkg"
METRES = "EPSG:32628"                            # UTM zone 28 north: metres, right for these islands
DEGREES = "EPSG:4326"
WIDE = ["motorway", "trunk"]
MAIN = [*WIDE, "primary", "secondary", "tertiary"]
SMALL = ["unclassified", "residential", "service", "living_street"]
HARD = ["asphalt", "concrete", "paved", "concrete:plates", "paving_stones", "sett", "chipseal"]
NEAR_M = 50
STEP_M = 10
BESIDE_M = 100
WIDTHS = [0, 4, 6, 40]


def roads() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """The roads outside tunnels, in metres, with `known` where they are paved, and every way
    outside tunnels.

    A main road without a surface on OpenStreetMap counts as paved; a small one is `known` only
    if the map says that it is, and one that it says is not paved is left out. So the first set leaves out many streets, and says where a road is,
    not where there is none. For that there is the second: streets without a surface, tracks and
    footpaths too, but not what is only planned."""
    if not ROADS.exists():
        raise SystemExit(f"{ROADS} is missing: see the top of this file")
    with ROADS.open("rb") as fh:
        if hashlib.file_digest(fh, "sha256").hexdigest() != ROADS_SHA256:
            raise SystemExit(f"{ROADS} is not the file that was measured, so its figures would be others")
    lines = gpd.read_file(ROADS, layer="lines", where="highway IS NOT NULL")
    tags = lines["other_tags"].fillna("")
    for key in ("surface", "width", "tunnel"):
        lines[key] = tags.str.extract(rf'"{key}"=>"([^"]*)"')[0]
    hard = lines["surface"].isin(HARD)
    paved = (lines["highway"].isin(MAIN) & (hard | lines["surface"].isna())) | (lines["highway"].isin(SMALL) & hard)
    open_air = lines["tunnel"].fillna("no").eq("no")
    lines["width"] = pd.to_numeric(lines["width"].str.replace(" m", ""), errors="coerce")
    lines["known"] = paved
    unknown = lines["highway"].isin(SMALL) & lines["surface"].isna()
    lines = lines[["highway", "width", "known", "geometry"]].to_crs(METRES)
    return lines[(paved | unknown) & open_air].copy(), lines[open_air & ~lines["highway"].isin(["proposed", "planned"])].copy()


def published(layer: str, transform, shape, parts: int = 1) -> np.ndarray:
    """A published layer on an island's 10 m grid; with `parts` 2, its four small pixels to each."""
    with rasterio.open(mosaic_path(PROCESSED, layer)) as src:
        col, row = ~src.transform * (transform.c, transform.f)
        window = Window(round(col), round(row), shape[1] * parts, shape[0] * parts)
        return src.read(1, window=window, boundless=True, fill_value=0)


def distance_m(mask: np.ndarray, transform) -> np.ndarray:
    """Metres from each pixel to the nearest True one."""
    if not mask.any():
        return np.full(mask.shape, np.inf)
    lat = transform.f + mask.shape[0] / 2 * transform.e
    tall = transform.a * 111_000
    return distance_transform_edt(~mask, sampling=(tall, pixel_area_m2(transform.a, lat) / tall))


def value_at(data: np.ndarray, transform, x, y) -> np.ndarray:
    """The value of the square that holds each point."""
    col, row = ~transform * (np.asarray(x), np.asarray(y))
    col, row = np.floor(col).astype(int), np.floor(row).astype(int)
    inside = (col >= 0) & (row >= 0) & (col < data.shape[1]) & (row < data.shape[0])
    out = np.zeros(len(col), data.dtype)
    out[inside] = data[row[inside], col[inside]]
    return out


def datasets(island: str, corine: gpd.GeoDataFrame) -> dict[str, tuple[np.ndarray, object, str]]:
    """Each dataset around an island in its own squares: the share built, 0 to 1, of every one."""
    box = ISLAND_BBOX[island]
    fine, shape = grid.split(*grid.for_island(island), 2)
    artificial = corine[corine["code"].between(100, 199)].geometry
    out = {"CORINE 2018": (rasterize(((g, 1) for g in artificial), shape, transform=fine, dtype="float32"), fine, DEGREES)}
    data, t, crs = wsf.load("wsf_evolution", box)
    out["WSF Evolution"] = ((data > 0).astype("float32"), t, crs)
    data, t, crs = copernicus.load("imd_2024", box)
    out["Copernicus Imperviousness 2024"] = (np.where(data <= 100, data, 0).astype("float32") / 100, t, crs)
    with rasterio.open(wt.island_path(island)) as src:
        out["WSF Tracker"] = ((src.read(1) > 0).astype("float32"), src.transform, DEGREES)
    data, t, crs = copernicus.load("ibu_2024", box)
    out["Copernicus Impervious Built-Up 2024"] = ((data == 1).astype("float32"), t, crs)
    data, t, crs = ghsl.load(2020, box)
    areas = np.asarray(row_areas_m2(data.shape, t)).reshape(data.shape[0], -1)
    # A cell without a value holds 65535, far above the square metres of a whole cell.
    out["GHSL 2020"] = ((np.where(data <= areas, data, 0) / areas).astype("float32"), t, crs)
    built = published("buildings-dated", fine, shape) > 0
    out["Cadastre"] = (built.astype("float32"), fine, DEGREES)
    return out


def points_along(lines: gpd.GeoDataFrame) -> pd.DataFrame:
    """A point every STEP_M along each road, and the same point BESIDE_M to its side."""
    found = []
    for number, line in enumerate(lines.geometry):
        n = int(line.length // STEP_M)
        if not n:
            continue
        along = np.arange(n) * STEP_M + STEP_M / 2
        here = shapely.get_coordinates(shapely.line_interpolate_point(line, along))
        ahead = shapely.get_coordinates(shapely.line_interpolate_point(line, along + 3)) - here
        length = np.hypot(*ahead.T)
        length[length == 0] = 1
        found.append(pd.DataFrame({
            "road": number, "x": here[:, 0], "y": here[:, 1],
            "beside_x": here[:, 0] - ahead[:, 1] / length * BESIDE_M,
            "beside_y": here[:, 1] + ahead[:, 0] / length * BESIDE_M}))
    return pd.concat(found, ignore_index=True)


def picture_square(transform, shape) -> np.ndarray:
    """The pixels inside the ground that the pictures of the layers on the page show."""
    centre = gpd.GeoSeries.from_xy(*[[v] for v in layer_pictures.CENTRE], crs=DEGREES).to_crs(METRES)
    square = centre.buffer(layer_pictures.SIDE_M / 2, cap_style="square").to_crs(DEGREES)
    return rasterize(square, shape, transform=transform, dtype="uint8") > 0


def main() -> None:
    if wt.RELEASE != "World_WSF_2607":
        raise SystemExit("the figures of this analysis are of WSF Tracker's release 2607")
    archives.check(CORINE.parents[1] / "CLC2018_GPKG.zip", CORINE.parent)
    corine = gpd.read_file(CORINE, layer="CLC18_ES_Canarias").to_crs(DEGREES)
    corine["code"] = corine["CODE_18"].astype(int)
    (paved_roads, every_way), outlines = roads(), zones.islands()
    to_degrees = Transformer.from_crs(METRES, DEGREES, always_xy=True)
    greenhouses, farmland, marked, widths = 0.0, 0.0, [], []
    on_greenhouses: dict[str, float] = {}
    violet_near = np.zeros((2, 4))   # all the islands, the picture: km², near a building, near a greenhouse only, of it edges
    no_year = far_from_evolution = gaps = gaps_marked = gaps_in_layer = 0.0

    for island in ISLAND_BBOX:
        t, shape = grid.for_island(island)
        land = zone_masks(outlines[outlines["name"] == island], t, shape, DEGREES)[island]
        under_plastic = crops.greenhouse_mask(island, transform=t, shape=shape)[0].astype(bool) & land
        greenhouses += area_km2(under_plastic, t)
        farm = rasterize(((g, 1) for g in corine[corine["code"].between(200, 299)].geometry), shape, transform=t, dtype="uint8") > 0
        farmland += area_km2(under_plastic & farm, t)
        sources = datasets(island, corine)
        for name, (share, at, crs) in sources.items():
            here = resample_to(share, at, crs, t, shape, DEGREES) if name != "Cadastre" else \
                share.reshape(shape[0], 2, shape[1], 2).mean(axis=(1, 3))
            on_greenhouses[name] = on_greenhouses.get(name, 0) + weighted_km2(np.where(under_plastic, here, 0), t)

        # Of this island only: the box of Lanzarote has La Graciosa in it, and the other way round.
        violet = (published("settlement-era-a", t, shape) == enc.UNDATED) & land
        no_year += area_km2(violet, t)
        far_from_evolution += area_km2(violet & (distance_m(wsf.evolution_on_grid(t, shape) > 0, t) > 30), t)

        near_house = distance_m(published("buildings-dated", *grid.split(t, shape, 2)) > 0, grid.split(t, shape, 2)[0]) <= 15
        near_house = near_house.reshape(shape[0], 2, shape[1], 2).any(axis=(1, 3))
        near_plastic = distance_m(under_plastic, t) <= 15
        # The violet comes from the first map of WSF Tracker, so its raw codes are read again:
        # `sources` only says whether a square is marked at any date.
        with rasterio.open(wt.island_path(island)) as src:
            first_map = resample_to((src.read(1) == 1).astype("uint8"), src.transform, DEGREES, t, shape, DEGREES)
        beside_removed = maximum_filter((first_map > 0) & under_plastic, 3)
        for i, part in enumerate((violet, violet & picture_square(t, shape))):
            plastic_only = part & near_plastic & ~near_house
            violet_near[i] += [area_km2(m, t) for m in (part, part & near_house, plastic_only, plastic_only & beside_removed)]

        whole = outlines[outlines["name"] == island].to_crs(METRES).geometry.iloc[0]
        lines = paved_roads[paved_roads.intersects(whole)].reset_index(drop=True)
        if lines.empty:
            continue
        p = points_along(lines)
        built, fine, _ = sources["Cadastre"]
        to_building = distance_m(built > 0, fine)
        to_greenhouse = distance_m(under_plastic, t)
        wide = lines[lines["highway"].isin(WIDE)].to_crs(DEGREES).geometry
        to_motorway = distance_m(rasterize(((g, 1) for g in wide), shape, transform=t, dtype="uint8", all_touched=True) > 0
                                 if len(wide) else np.zeros(shape, bool), t)
        ways = every_way[every_way.intersects(whole)].to_crs(DEGREES).geometry
        to_way = distance_m(rasterize(((g, 1) for g in ways), shape, transform=t, dtype="uint8", all_touched=True) > 0, t)
        drawn = (built > 0).reshape(shape[0], 2, shape[1], 2).any(axis=(1, 3))       # not GDAL's max: CLAUDE.md, the traps
        gap = land & ~drawn & (distance_m(drawn, t) < 15) & (to_way > 15)
        gaps += area_km2(gap, t)
        gaps_marked += area_km2(gap & (resample_to(*sources["WSF Tracker"], t, shape, DEGREES) > 0), t)
        # The published layer has no greenhouses in it, so it marks a little less than its source.
        gaps_in_layer += area_km2(gap & (published("settlement-era-b", t, shape) > 0), t)
        for where, x, y in (("road", "x", "y"), ("beside", "beside_x", "beside_y")):
            lon, lat = to_degrees.transform(p[x], p[y])
            d = pd.DataFrame({"where": where, "width": lines["width"].to_numpy()[p["road"]],
                              "known": lines["known"].to_numpy()[p["road"]],
                              "near": value_at(to_building, fine, lon, lat) <= NEAR_M})
            for name, (share, at, crs) in sources.items():
                px, py = (lon, lat) if str(crs) == DEGREES else \
                    Transformer.from_crs(DEGREES, crs, always_xy=True).transform(lon, lat)
                d[name] = value_at(share, at, px, py) > 0
                if where == "road":
                    d[f"{name} nearby"] = value_at(maximum_filter(share, 3), at, px, py) > 0
            if where == "road":
                codes = rasterize(zip(corine.geometry, corine["code"], strict=True), shape, transform=t, dtype="uint16")
                d["corine"] = value_at(codes, t, lon, lat)
            keep = value_at(to_greenhouse, t, lon, lat) > NEAR_M
            if where == "beside":
                keep &= value_at(to_way, t, lon, lat) > NEAR_M
            else:
                narrow = keep & d["known"] & ~d["near"] & (value_at(to_motorway, t, lon, lat) > NEAR_M)
                widths.append(d.loc[narrow, ["width", "Copernicus Imperviousness 2024"]])
            marked.append(d[keep])
        print(f"{island}: {len(p) * STEP_M / 1000:,.0f} km of road", flush=True)

    d = pd.concat(marked)
    names = list(on_greenhouses)
    road, known, near = d["where"] == "road", d["known"], d["near"]
    groups = {"roads_near_buildings": road & known & near, "roads_away_from_buildings": road & known & ~near,
              "roads_away_with_unknown": road & ~near, "land_beside_roads_away": ~road & known & ~near}
    table = pd.DataFrame({"greenhouses_pct": {n: 100 * v / greenhouses for n, v in on_greenhouses.items()},
                          **{f"{g}_pct": 100 * d.loc[rows, names].mean() for g, rows in groups.items()}}).round(1)
    away = d.loc[groups["roads_away_from_buildings"], [f"{n} nearby" for n in names]].astype(float).mean()
    table.insert(3, "roads_away_nearby_pct", (100 * away).round(1).to_numpy())
    # Any built square metre in a cell 92 m wide says nothing about the road that crosses it.
    table.loc["GHSL 2020", table.columns[1:]] = np.nan
    table.rename_axis("dataset").to_csv(OUT / "datasets_compared.csv")
    print("\n" + table.to_string())

    corine_says = d.loc[groups["roads_away_from_buildings"], "corine"].value_counts(normalize=True) * 100
    town, other = corine_says[corine_says.index // 10 == 11].sum(), corine_says[corine_says.index // 100 == 1].sum()
    industry, own = corine_says.get(121, 0), corine_says.get(122, 0)

    w = pd.concat(widths).dropna(subset="width")
    w["width_m"] = pd.cut(w["width"], WIDTHS, labels=[f"over {a} to {b}" for a, b in zip(WIDTHS, WIDTHS[1:], strict=False)])
    by_width = w.groupby("width_m", observed=True)["Copernicus Imperviousness 2024"].agg(["size", "mean"])
    by_width = pd.DataFrame({"km": by_width["size"] * STEP_M / 1000, "marked_pct": 100 * by_width["mean"]}).round(1)
    by_width.to_csv(OUT / "datasets_roads_by_width.csv")
    print("\n" + by_width.to_string())

    lon, lat = layer_pictures.CENTRE
    centre = gpd.GeoSeries.from_xy([lon], [lat], crs=DEGREES).to_crs(METRES).iloc[0]
    half = layer_pictures.SIDE_M / 2
    square = shapely.box(centre.x - half, centre.y - half, centre.x + half, centre.y + half)
    in_picture = pd.concat(cadastre.buildings(code)[["year", "geometry"]].to_crs(METRES) for code in cadastre.codes_for("Gran Canaria"))
    in_picture = in_picture[in_picture.intersects(square)]
    # The page shows the picture at half its size. Outlines closer to each other than one pixel
    # of what a reader sees look like one spot.
    no_date = in_picture[in_picture["year"] == 0].union_all()
    pixel = 2 * layer_pictures.SIDE_M / layer_pictures.SIZE
    sizes = sorted((round(no_date.intersection(spot).area) for spot in shapely.get_parts(no_date.buffer(pixel / 2))), reverse=True)
    claims = {
        "greenhouse_km2": greenhouses, "greenhouse_km2_that_corine_calls_farmland_pct": 100 * farmland / greenhouses,
        "paved_road_km_near_buildings": groups["roads_near_buildings"].sum() * STEP_M / 1000,
        "paved_road_km_away_from_buildings": groups["roads_away_from_buildings"].sum() * STEP_M / 1000,
        "small_road_km_of_unknown_surface_away_from_buildings": (road & ~known & ~near).sum() * STEP_M / 1000,
        "corine_road_away_in_a_town_pct": town, "corine_road_away_in_industry_pct": industry,
        "corine_road_away_in_its_class_for_roads_pct": own,
        "corine_road_away_in_other_artificial_land_pct": other - town - industry - own,
        "picture_buildings": len(in_picture), "picture_buildings_without_a_year": int((in_picture["year"] == 0).sum()),
        "picture_spots_without_a_year": len(sizes), "picture_largest_spot_m2": sizes[0],
        "picture_second_spot_m2": sizes[1], "picture_third_spot_m2": sizes[2],
        "no_year_km2": no_year, "no_year_over_30m_from_wsf_evolution_pct": 100 * far_from_evolution / no_year,
        "no_year_near_a_building_pct": 100 * violet_near[0, 1] / violet_near[0, 0],
        "no_year_near_a_greenhouse_only_pct": 100 * violet_near[0, 2] / violet_near[0, 0],
        "picture_no_year_near_a_building_pct": 100 * violet_near[1, 1] / violet_near[1, 0],
        "picture_no_year_near_a_greenhouse_only_pct": 100 * violet_near[1, 2] / violet_near[1, 0],
        "picture_no_year_near_a_greenhouse_only_touching_a_removed_square_pct": 100 * violet_near[1, 3] / violet_near[1, 2],
        "land_beside_buildings_without_a_road_km2": gaps, "land_beside_buildings_marked_by_wsf_tracker_pct": 100 * gaps_marked / gaps,
        "land_beside_buildings_marked_by_settlement_layer_pct": 100 * gaps_in_layer / gaps}
    c = pd.Series(claims, name="value").rename_axis("what").round(1)
    c.to_csv(OUT / "datasets_page_claims.csv")
    print("\n" + c.to_string())


if __name__ == "__main__":
    main()
