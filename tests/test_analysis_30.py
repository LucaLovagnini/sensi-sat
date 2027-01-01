"""Analysis 30, the lines that stay beside a greenhouse when it is cut out of the settlement layers.

On the toy's Gran Canaria WSF Tracker sees the greenhouses, rows 150 to 167 and columns 42 to 71, one
square too far north. So the row above them stays in the layers: thirty squares. One of them has a
registered building, at the eastern end, which leaves 27 with none within 15 m. Six more squares
appear later on the western side.
"""

from __future__ import annotations

import hashlib

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from affine import Affine
from shapely.geometry import box
from toy import make as plan
from toy import more

from sensisat import encoding as enc
from sensisat.catalog import mosaic_path
from sensisat.datasets import wsf_tracker
from sensisat.raster import area_km2

SCRIPT = "analysis_30_greenhouse_edges.py"
GC = "Gran Canaria"
G = plan.GREENHOUSES
NO_YEAR, WITH_YEAR = plan.Patch(G.r0 - 1, G.r0, 42, 57), plan.Patch(G.r0 - 1, G.r0, 57, 72)       # 15 and 15
LATER = plan.Patch(155, 161, 41, 42)                                                              # 6
#: In the corner that the boxes of Lanzarote and La Graciosa share: 36 squares, to be counted once.
SHARED = plan.Patch(70, 76, 20, 26)
SQUARE = plan.km2(GC, plan.Patch(G.r0 - 1, G.r0, 0, 1))


def squares(n: float):
    return pytest.approx(n * SQUARE, abs=SQUARE / 4)


@pytest.fixture
def ran(toy, monkeypatch):
    path = toy.raw / "wsf_tracker" / wsf_tracker.RELEASE / "gran-canaria.tif"
    more.paint(path, GC, {G: 0, plan.Patch(G.r0 - 1, G.r1 - 1, G.c0, G.c1): 1, LATER: 5})
    with rasterio.open(path) as file:
        monkeypatch.setitem(wsf_tracker.VALUES_SHA256, GC, hashlib.sha256(file.read(1).tobytes()).hexdigest())
    year = int(enc.encode_year(np.array([1990]))[0])
    more.published(mosaic_path(toy.processed, "settlement-era-a"),
                   {GC: {plan.TOWN: year, NO_YEAR: enc.UNDATED, WITH_YEAR: year}, "La Graciosa": {SHARED: year}})
    more.published(mosaic_path(toy.processed, "settlement-era-b"),
                   {GC: {plan.TOWN: 1, NO_YEAR: 1, WITH_YEAR: 1, LATER: 5}, "La Graciosa": {SHARED: 1}})
    more.published(mosaic_path(toy.processed, "buildings-dated"),
                   {GC: {plan.Patch(2 * (G.r0 - 1), 2 * G.r0, 2 * 71, 2 * 72): 70}}, parts=2)
    return toy.run(SCRIPT)


def test_the_edges_of_each_layer(ran):
    table = ran.table("greenhouse_edges.csv").set_index(["island", "layer"])
    first, violet, since, both = (table.loc[("all islands", name)] for name in (
        "to 2015", "to 2015, without a year", "added since 2016", "both"))
    assert first["km2"] == pytest.approx((324 + 30 + 36) * SQUARE, rel=.01)
    assert (first["edge_km2"], violet["edge_km2"], since["edge_km2"], both["edge_km2"]) == (
        squares(27), squares(15), squares(6), squares(33))
    assert violet["edge_pct"] == 100 and since["edge_pct"] == 100
    assert [both[f"edge_{side}_km2"] for side in ("north", "south", "west", "east")] == [squares(n) for n in (27, 0, 6, 0)]
    # One square more, cut out all around: the row and the six, and with them the one building.
    assert (both["wider_cut_km2"], both["wider_cut_building_km2"], both["wider_cut_near_building_km2"]) == (
        squares(36), squares(1), squares(3))
    assert table.loc[("Lanzarote", "both"), "km2"] == 0


def test_by_distance(ran):
    """The first ring is 100 squares, five of them near the building: 69 to 72 in its own row, and 72 in the next."""
    table = ran.table("greenhouse_edges_by_distance.csv").set_index("squares_from_a_greenhouse")
    assert table.loc[1, "ground_km2"] == squares(95)
    assert (table.loc[1, "to 2015"], table.loc[1, "added since 2016"]) == (squares(27), squares(6))
    assert table.loc[1, "to 2015, pct"] == pytest.approx(100 * 27 / 95, abs=.05)
    assert table.loc[2:, "both"].max() == 0
    assert more.after(ran.said, "without a year: the first ring has ") == [pytest.approx(0, abs=.01)]


def test_the_cut_made_again_where_the_satellite_sees_the_greenhouses(ran):
    shift = ran.table("greenhouse_edges_shift.csv").set_index(["map", "against", "island"]).loc[
        ("WSF Tracker", "greenhouses", "all islands")]
    assert shift["north_m"] == pytest.approx(10, abs=.7) and shift["east_m"] == pytest.approx(0, abs=1.5)
    assert shift["outlines_km2"] == pytest.approx(G.pixels * SQUARE, rel=.01)
    again = ran.table("greenhouse_edges_if_moved.csv").set_index("greenhouses")
    assert again["edge_km2"].tolist() == [squares(33), squares(6)]
    assert again.loc["where they are", "stays_km2"] - again.loc["moved", "stays_km2"] == squares(30)


@pytest.mark.parametrize("down, right", [(0, 0), (2, -3), (-1.3, .6)])
def test_the_best_place_between_two_steps(toy, down, right):
    """Two fields and the same two in the satellite's map, moved by so many quarters of a square. Their
    sides run along the squares, so here the answer is good to half a quarter, 1.25 m, and no better."""
    analysis = more.load(SCRIPT)
    grid, shape = Affine(.01, 0, 10, 0, -.01, 50), (60, 60)
    marked = np.zeros(shape, bool)
    marked[10:22, 10:30] = marked[30:50, 35:45] = True
    fields = [box(10 + .01 * (c0 - right / 4), 50 - .01 * (r1 - down / 4), 10 + .01 * (c1 - right / 4), 50 - .01 * (r0 - down / 4))
              for r0, r1, c0, c1 in ((10, 22, 10, 30), (30, 50, 35, 45))]
    points = analysis.points_in(gpd.GeoDataFrame(geometry=fields, crs="EPSG:4326"), grid, shape)
    assert analysis.best(analysis.overlaps(points, marked)) == pytest.approx((down, right), abs=.51)


def test_a_building_where_two_boxes_overlap_counts_on_its_own_island(toy):
    """Both are in the boxes of Lanzarote and La Graciosa, and in the register of one town hall."""
    here = [more.building("La Graciosa", 73, 23, 20, 1985), more.building("La Graciosa", 77, 30, 20, 1990)]
    lanzarote = more.building("Lanzarote", 66, 66, 20, 1999)
    more.replace_register(toy, {"35001": plan.register(GC), "35024": [*here, lanzarote], "38048": plan.register(GC)})
    analysis = more.load(SCRIPT)
    assert [len(analysis.registered(island)) for island in ("La Graciosa", "Lanzarote")] == [2, 1]


def test_the_ground_of_the_outlines_is_measured_row_by_row(toy):
    """From 50 to 40 degrees north a square grows by a fifth (19 %), and nothing stands in the middle."""
    grid, shape = Affine(.01, 0, 10, 0, -.01, 50), (1000, 20)
    mask = np.zeros(shape, bool)
    mask[:50] = mask[900:920] = True
    fields = gpd.GeoDataFrame(geometry=[box(10, 49.5, 10.2, 50), box(10, 40.8, 10.2, 41)], crs="EPSG:4326")
    analysis = more.load(SCRIPT)
    assert analysis.ground_of(analysis.points_in(fields, grid, shape), grid, shape) == pytest.approx(area_km2(mask, grid), rel=1e-4)


def test_a_best_place_between_two_steps_is_not_rounded_to_one(toy):
    analysis = more.load(SCRIPT)
    down, right = np.mgrid[-analysis.REACH:analysis.REACH + 1, -analysis.REACH:analysis.REACH + 1]
    assert analysis.best(1000 - (down - 1.4) ** 2 - 2 * (right + 1.3) ** 2) == pytest.approx((1.4, -1.3))


def test_another_release_is_refused(toy, monkeypatch):
    monkeypatch.setattr(wsf_tracker, "RELEASE", "World_WSF_2701")
    with pytest.raises(SystemExit, match="release 2607"):
        toy.run(SCRIPT)
