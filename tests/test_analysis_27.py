"""Analysis 27, where the years of the settlement layer to 2015 were drawn, and where they belong.

Gran Canaria is moved here to where two tiles of WSF Evolution really meet, at 28.0102 N, and has
a settlement scattered by chance, so that it fits itself at one shift and at no other.
"""

from __future__ import annotations

import numpy as np
import pytest
from toy import make as plan
from toy import more

from sensisat import config
from sensisat import encoding as enc
from sensisat.catalog import mosaic_path
from sensisat.datasets import wsf

SCRIPT = "analysis_27_where_the_years_were.py"
GC = "Gran Canaria"
CORNER = (556500, 1829982)                          # row and column of the shared grid, both whole 30 m squares
EDGE = 185532                                       # the row of 30 m squares where the southern tile begins
CUT = 3 * EDGE - CORNER[0]                          # the same, in our rows from the corner: 96
ROW_M = plan.PIXEL * 111_132
COLUMN_M = plan.PIXEL * 111_320 * np.cos(np.radians(28.01))


def moved(array: np.ndarray, rows: int, columns: int) -> np.ndarray:
    """The picture, so many rows to the south and columns to the east."""
    return np.roll(array, (rows, columns), axis=(0, 1))


@pytest.fixture
def analysis(toy, monkeypatch):
    more.one_process(monkeypatch)
    north, west = plan.NORTH - (CORNER[0] + .5) * plan.PIXEL, plan.WEST + (CORNER[1] + .5) * plan.PIXEL
    box = (west, north - 224 * plan.PIXEL, west + 224 * plan.PIXEL, north)
    monkeypatch.setitem(config.ISLAND_BBOX, GC, box)
    monkeypatch.setitem(plan.BOXES, GC, box)
    assert plan.corner(GC) == (*CORNER, 225, 225)
    more.add_islands(toy)

    # Years for a third of the 30 m squares, in blocks of 2 x 2.
    chance = np.random.default_rng(27)
    years = chance.integers(1985, 2016, (38, 38)) * (chance.random((38, 38)) < .35)
    years = years.repeat(2, axis=0).repeat(2, axis=1)[:75, :75]
    satellite = years.repeat(3, axis=0).repeat(3, axis=1)
    more.evolution_in_place(toy, {GC: years, "Lanzarote": LANZAROTE}, edge=EDGE)

    # The satellite's map lies 3 rows north and 2 columns west of the places, and 2 rows north of the buildings.
    places, buildings = moved(satellite, 3, 2) > 0, moved(satellite, 2, 0) > 0
    right = np.where(places, np.where(satellite, enc.encode_year(satellite), enc.UNDATED), 0)
    # What was published: south of the edge drawn 3 rows too far north and 1 column too far west.
    south = np.arange(225)[:, None] >= CUT
    shown = np.where(south, moved(satellite, -3, -1), satellite)
    wrong = np.where(places, np.where(shown, enc.encode_year(shown), enc.UNDATED), 0)
    fine = np.zeros((450, 450), "uint8")
    fine[1::2, 1::2] = np.where(buildings, 60, 0)                       # one of the four small pixels is enough
    fine[::2, ::2] = np.where(moved(buildings, 20, 0), 117, 0)          # of 2016: they did not stand yet
    fine[::2, 1::2] = np.where(moved(buildings, 0, 20), enc.UNDATED, 0)
    a, b = toy.processed / "settlement-era-a", toy.processed / "settlement-era-b"
    more.published(a / "archipelago-aligned.tif", {GC: right, "Lanzarote": NEW, "La Graciosa": {HARBOUR: enc.UNDATED}})
    more.published(a / "archipelago.tif", {GC: wrong, "Lanzarote": OLD, "La Graciosa": {HARBOUR: enc.UNDATED}})
    more.published(b / "archipelago.tif", {GC: np.where(places, 1, 0) + np.where(moved(places, 9, 9) & ~places, 5, 0),
                                           "Lanzarote": dict.fromkeys((*NEW, SEA), 1) | {LONE: 5}, "La Graciosa": {HARBOUR: 1}})
    more.published(mosaic_path(toy.processed, "buildings-dated"), {
        GC: fine, "Lanzarote": {plan.Patch(140, 150, 140, 150): 60}, "La Graciosa": {plan.Patch(90, 94, 120, 124): 60}}, parts=2)
    script = more.load(SCRIPT)
    monkeypatch.setattr(script, "LEAST_SETTLED_KM2", .05)               # the toy's parts are far under 2 km2
    script.main()
    return lambda name: more.pd.read_csv(toy.figures / "data" / name)


# Lanzarote, by hand. TOWN has a year in the satellite's map, FARMS none within reach, and of the
# four 30 m squares of MILL one touches a square with a year, at its corner.
TOWN, FARMS, MILL = plan.Patch(61, 121, 61, 121), plan.Patch(130, 160, 61, 121), plan.Patch(175, 181, 61, 67)
LONE = plan.Patch(190, 191, 61, 62)                 # settled in both files, and not in the first map
SEA = plan.Patch(6, 12, 61, 121)
HARBOUR = plan.Patch(45, 47, 60, 62)                # on La Graciosa
LANZAROTE = {TOWN: 1995, plan.Patch(172, 175, 58, 61): 2000}
YEAR = {y: int(enc.encode_year(y)) for y in (1990, 1995)}
NEW = {TOWN: YEAR[1995], FARMS: enc.UNDATED, MILL: enc.UNDATED, LONE: enc.UNDATED}
OLD = {TOWN: YEAR[1995], plan.Patch(61, 76, 61, 121): enc.UNDATED, plan.Patch(76, 106, 61, 121): YEAR[1990],
       FARMS: enc.UNDATED, plan.Patch(130, 136, 61, 121): YEAR[1995], MILL: enc.UNDATED, LONE: enc.UNDATED,
       SEA: YEAR[1990]}


def test_the_land_whose_year_changed(analysis):
    """Lanzarote, in squares of 10 m. Settled: 3600 + 1800 + 36 + 1. Of TOWN 15 rows of 60 got a year and
    30 another one; of FARMS 6 rows lost theirs. Without a year before: 900 + 1440 + 36 + 1, and
    after: 1800 + 36 + 1. Of those, 9 touch a square of the satellite's map: 1828 have none near."""
    table = analysis("settlement_years_moved.csv").set_index("island")
    row = table.loc["Lanzarote"]

    def km2(squares: int) -> float:
        return pytest.approx(squares * plan.km2("Lanzarote", plan.Patch(111, 112, 0, 1)), abs=.0055)
    assert row["settled_km2"] == km2(5437) and row["changed_km2"] == km2(3060)
    assert row["got_a_year_km2"] == km2(900) and row["another_year_km2"] == km2(1800) and row["lost_its_year_km2"] == km2(360)
    assert row["no_year_before_km2"] == km2(2377) and row["no_year_after_km2"] == km2(1837)
    assert row[["changed_pct", "no_year_before_pct", "no_year_after_pct", "none_near_pct_of_no_year"]].tolist() == \
        pytest.approx([100 * 3060 / 5437, 100 * 2377 / 5437, 100 * 1837 / 5437, 100 * 1828 / 1837], abs=.06)
    assert table["places_that_differ"].to_dict() == {GC: 0, "Lanzarote": 1, "La Graciosa": 0, "all islands": 1}
    everywhere = table.loc["all islands"]
    assert everywhere["settled_km2"] == pytest.approx(table["settled_km2"][:3].sum(), abs=.011)
    assert everywhere["changed_pct"] == pytest.approx(100 * everywhere["changed_km2"] / everywhere["settled_km2"], abs=1)


def test_where_the_years_were_drawn_and_are_now(analysis):
    """South of the edge the old file has them 30 m north and 9 m west of their place, and north of it
    where they belong. In the new one every square carries the year of the tile above it."""
    table = analysis("settlement_years_position.csv").set_index(["island", "part"])
    assert table["tile"].to_dict() == {(GC, "south"): "-16_26", (GC, "north"): "-16_28",
                                       ("Lanzarote", "all"): "-14_28", ("La Graciosa", "all"): "-14_28"}
    before = table[["before_north_m", "before_east_m"]]
    assert before.loc[(GC, "south")].tolist() == pytest.approx([3 * ROW_M, -COLUMN_M], abs=.06)
    assert before.loc[(GC, "north")].tolist() == [0, 0]
    assert table.loc[(GC, "south"), "before_match_pct"] < 60 and table.loc[(GC, "south"), "before_best_match_pct"] > 98
    for part in ("south", "north"):
        assert table.loc[(GC, part), ["after_north_m", "after_east_m", "after_match_pct", "after_best_match_pct"]].tolist() \
            == [0, 0, 100, 100]


def test_where_the_satellites_map_lies_itself(analysis):
    """3 rows north and 2 columns west of the places, and 2 rows north of the buildings. Between two
    shifts the best one is read off a curve, so it can be some metres off."""
    table = analysis("settlement_years_position.csv").set_index(["island", "part"])
    for part in ("south", "north"):
        row = table.loc[(GC, part)]
        assert row[["own_north_m_tracker", "own_east_m_tracker"]].tolist() == pytest.approx([3 * ROW_M, -2 * COLUMN_M], abs=2)
        assert row[["own_north_m_buildings", "own_east_m_buildings"]].tolist() == pytest.approx([2 * ROW_M, 0], abs=2)
        assert row["best_overlap_tracker"] > .97 and row["best_overlap_buildings"] > .97
        assert row["overlap_tracker"] < .6 and row["overlap_tracker"] < row["overlap_buildings"] < .8
    # Lanzarote: both have the 3600 of TOWN, the satellite 9 more and the places 1836.
    assert table.loc[("Lanzarote", "all"), "overlap_tracker"] == round(3600 / (3600 + 9 + 1836), 3)
    # Four squares of 10 m are too little land for a clear best fit.
    assert table.loc[("La Graciosa", "all"), ["own_north_m_tracker", "own_east_m_buildings"]].isna().all()


def test_the_best_shift_lies_between_two_squares():
    best_shift = more.load(SCRIPT).best_shift
    r, c, best, at_zero = best_shift(lambda dr, dc: 10 - (dr - 1.25) ** 2 - (dc + 2.75) ** 2)
    assert (r, c) == pytest.approx((1.25, -2.75))
    assert (best, at_zero) == pytest.approx((10 - 2 * .25 ** 2, 10 - 1.25 ** 2 - 2.75 ** 2))
    # At the end of what is tried there is nothing on the other side to read a curve from.
    assert best_shift(lambda dr, dc: dr - dc)[:2] == (6, -6)


def test_without_the_files_of_december_2026_it_says_which(toy):
    with pytest.raises(SystemExit, match="archipelago.tif, .*archipelago-aligned.tif.* missing: see the end"):
        toy.run(SCRIPT)


@pytest.mark.parametrize("island", config.ISLAND_BBOX)
def test_every_square_of_an_island_has_a_tile_that_covers_it(island):
    """On the real islands. A tile is called after its south-west corner and is 2 degrees wide; it
    reaches about 0.0102 degrees further on each side, where the join passed from one to the next.
    The boxes are wider than the islands by some 0.05 degrees of sea, which no tile has to cover."""
    west, south, east, north = config.ISLAND_BBOX[island]
    lon, lat = np.linspace(west, east, 400), np.linspace(south, north, 300)
    parts = more.load(SCRIPT).part_of(island, lon, lat)
    assert (sum(where.astype(int) for _, _, where in parts) == 1).all()
    for _, tile, where in parts:
        left, bottom = (int(edge) for edge in tile.split("_"))
        rows, columns = np.nonzero(where)
        assert left <= lon[columns].min() + .0603 and lon[columns].max() <= left + 2 + .0103
        assert bottom <= lat[rows].min() + .0603 and lat[rows].max() <= bottom + 2 + .0103
        assert (left, bottom) in wsf.tiles_for_bbox((west, south, east, north))
