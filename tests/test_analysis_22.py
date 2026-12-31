"""Analysis 22, how extent and surface grew, both from the property register.

Extent is the area of the 30 m squares that hold any building, surface the area of the buildings.
A square of 30 m is 3 x 3 squares of our 10 m grid, and 6 x 6 pixels of the building layer.
"""

from __future__ import annotations

import numpy as np
import pytest
import rasterio
from affine import Affine
from toy import make as plan
from toy import more

from sensisat import encoding as enc
from sensisat.catalog import mosaic_path

SCRIPT = "analysis_22_extent_and_surface_one_source.py"
GC = "Gran Canaria"


def block(row: int, column: int, rows: int, columns: int) -> plan.Patch:
    """So many squares of 30 m, in pixels of the building layer."""
    return plan.Patch(6 * row, 6 * (row + rows), 6 * column, 6 * (column + columns))


def one_pixel_in_each(row: int, column: int, rows: int, columns: int, year: int, corner: tuple[int, int]) -> dict:
    """In each of so many squares of 30 m one pixel of 5 m, at the same corner of the square."""
    r, c = corner
    return {plan.Patch(6 * i + r, 6 * i + r + 1, 6 * j + c, 6 * j + c + 1): int(enc.encode_year(year))
            for i in range(row, row + rows) for j in range(column, column + columns)}


@pytest.fixture
def layer(toy, monkeypatch):
    """The building layer. On Gran Canaria, in squares of 30 m counted from the corner:

    - rows 10 to 19, columns 10 to 19: a pixel in each of the 100, of 1980, in the last row and
      column of its square: a square that is out of place by a little has two of them, or none;
    - rows 30 to 33, columns 10 to 19: 40 squares full of buildings of 1990;
    - rows 40 to 44, columns 10 to 19: 50 squares half full of buildings of 1991;
    - row 67, columns 10 to 19: a pixel of 1980 in each of 10 squares on the southern coast. The land
      ends a third of the way into them, so their centre is at sea: surface, and no extent;
    - and four that count for nothing: of 2016, without a year, and at sea."""
    more.one_process(monkeypatch)
    monkeypatch.setitem(plan.LAND, GC, plan.Patch(21, 202, 21, 201))     # one row of 10 m more than the toy's
    more.add_islands(toy)
    year = {y: int(enc.encode_year(y)) for y in (1950, 1980, 1990, 1991, 2000, 2016)}
    half = {plan.Patch(6 * r, 6 * r + 3, 60, 120): year[1991] for r in range(40, 45)}
    cells = {GC: {**one_pixel_in_each(10, 10, 10, 10, 1980, (5, 5)),
                  **one_pixel_in_each(67, 10, 1, 10, 1980, (1, 5)), block(30, 10, 4, 10): year[1990], **half,
                  block(50, 10, 1, 1): year[2016], block(50, 20, 2, 2): enc.UNDATED, block(2, 20, 1, 5): year[1950]},
             # In the box of Lanzarote and on La Graciosa: it must not count twice.
             "Lanzarote": {block(20, 20, 2, 2): year[1980], block(24, 20, 2, 1): year[2000]},
             "La Graciosa": {block(15, 20, 3, 3): year[1980]}}
    more.published(mosaic_path(toy.processed, "buildings-dated"), cells, parts=2)
    return toy


@pytest.fixture
def satellite(layer):
    """What WSF Evolution saw first, and when, on the 100 squares of 1980 and the 40 of 1990: 70 by
    1990, 28 in 1994, 14 in 2000, 14 in another year, and 14 never."""
    more.see_evolution(layer, {
        GC: {plan.Patch(30, 51, 30, 60): 1990,                      # 7 rows of 10 squares
             plan.Patch(51, 60, 30, 60): 1994,                      # 3 rows; 2 squares are taken back below
             plan.Patch(57, 60, 54, 60): 0,
             plan.Patch(90, 93, 30, 60): 2000, plan.Patch(93, 96, 30, 42): 2000,
             plan.Patch(96, 99, 30, 60): 2010, plan.Patch(99, 102, 30, 42): 1991,
             plan.Patch(120, 135, 30, 60): 1985,                    # where the register has 1991
             plan.Patch(165, 171, 30, 60): 1994},                   # and where it has nothing
        "Lanzarote": {plan.Patch(60, 66, 60, 66): 1985}, "La Graciosa": {plan.Patch(45, 54, 60, 69): 1985}})
    return layer


def squares(count: float) -> float:
    """km2 of so many squares of 30 m, at the middle of Gran Canaria."""
    return count * plan.km2(GC, plan.Patch(111, 114, 0, 3))


def test_extent_and_surface_from_one_source(satellite):
    """In 1990, 140 squares, and 110 pixels + 40 squares of buildings: 1550 pixels. By 2015, 190
    squares, and 50 x 18 pixels more: 2450."""
    run = satellite.run(SCRIPT, "--growth-only")
    table = run.table("m0_extent_surface_cadastre_5m.csv").set_index("island")
    row = table.loc[GC]
    assert row[["extent_1990", "extent_2015"]].tolist() == pytest.approx([squares(140), squares(190)], abs=.0051)
    assert row[["surface_1990", "surface_2015"]].tolist() == pytest.approx([squares(1550 / 36), squares(2450 / 36)], abs=.0051)
    # A percentage does not round the area away, so a single square too many would show: 0.7 %.
    assert row["extent_growth_pct"] == pytest.approx(100 * (190 / 140 - 1), abs=.11)
    assert row["surface_growth_pct"] == pytest.approx(100 * (2450 / 1550 - 1), abs=.11)
    # Lanzarote: 4 squares, and 2 more, of its own. With the 9 of La Graciosa it would be 15 %.
    assert table.loc["Lanzarote", ["extent_growth_pct", "surface_growth_pct"]].tolist() == [50, 50]
    assert table.loc["La Graciosa", ["extent_growth_pct", "surface_growth_pct"]].tolist() == [0, 0]


def test_when_the_satellite_first_saw_what_was_there_by_1990(satellite):
    """Of the 126 squares that it ever saw: 70 by 1990, 28 in 1994, 14 in 2000, 14 in other years."""
    seen = satellite.run(SCRIPT, "--growth-only").table("m0_wsf_first_seen_5m.csv").set_index("island")
    assert seen.loc[GC, "km2"] == pytest.approx(squares(126), abs=.0051)
    assert seen.loc[GC].tolist()[1:] == pytest.approx([55.6, 22.2, 11.1, 11.1], abs=.11)
    assert seen.loc["Lanzarote"].tolist()[1:] == [100, 0, 0, 0]


def test_a_part_of_the_islands_leaves_the_recorded_tables_alone(satellite):
    run = satellite.run(SCRIPT, "--growth-only", "--islands", "Lanzarote, Gran Canaria")
    assert "Lanzarote" in run.said and "La Graciosa" not in run.said
    assert list((satellite.figures / "data").iterdir()) == []


@pytest.mark.parametrize("names", ["Lanzarote,Lanzarote,Gran Canaria", "Lanzarote,Madeira"])
def test_a_name_twice_or_unknown_is_refused(satellite, names, capsys):
    """Three names would pass for all three islands, and replace the recorded tables."""
    with pytest.raises(SystemExit):
        satellite.run(SCRIPT, "--islands", names)
    assert "--islands takes each name once" in capsys.readouterr().err


def scores(toy, island: str, tile: str, bands: dict[int, dict[plan.Patch, int]]) -> None:
    """The producer's file of image quality for one tile, cut to the island and 30 pixels or more around."""
    r0, c0, height, width = plan.corner(island)
    transform = Affine(3 * plan.PIXEL, 0, plan.WEST + (c0 - 90) * plan.PIXEL,
                       0, -3 * plan.PIXEL, plan.NORTH - (r0 - 90) * plan.PIXEL)
    data = np.zeros((len(bands), height // 3 + 60, width // 3 + 90), "uint8")
    for band, patches in zip(data, bands.values(), strict=True):
        for patch, value in patches.items():
            band[patch.r0 // 3 + 30:patch.r1 // 3 + 30, patch.c0 // 3 + 30:patch.c1 // 3 + 30] = value
    with rasterio.MemoryFile() as memory:
        with memory.open(driver="GTiff", height=data.shape[1], width=data.shape[2], count=len(data), dtype="uint8",
                         crs="EPSG:4326", transform=transform) as file:
            file.write(data)
            for n, year in enumerate(bands, 1):
                file.set_band_description(n, f"IDC_Score_{year}")
        toy.server.files[f"https://download.geoservice.dlr.de/WSF_EVO/files/idcscore/IDC_Score_{tile}.tif"] = memory.read()


ALL = plan.Patch(-90, 300, -90, 400)


@pytest.fixture
def quality(satellite):
    """Gran Canaria's land is rows and columns 21 to 201. In 1985 its northern third was not seen
    well enough for a score, the middle one has 6, the best, and the southern one 2."""
    scores(satellite, GC, "-16_28", {1985: {plan.Patch(81, 141, -90, 400): 6, plan.Patch(141, 300, -90, 400): 2},
                                     1986: {ALL: 3}})
    scores(satellite, "Lanzarote", "-14_28", {1985: {}, 1986: {ALL: 5}})
    return satellite


def test_how_good_the_satellites_pictures_were(quality):
    run = quality.run(SCRIPT)
    table = run.table("m0_wsf_image_quality.csv").set_index(["island", "year"])
    assert table.loc[(GC, 1985)].tolist() == pytest.approx([4, 50, 33.3], abs=.051)
    assert table.loc[(GC, 1986)].tolist() == [3, 0, 0]
    assert table.loc[("Lanzarote", 1985)].fillna(-1).tolist() == [-1, -1, 100]       # no score at all: no mean
    # Gran Canaria begins 1 km south of 28 N. The next tile reaches 0.01 degrees further, over all of it,
    # so the 140 MB of the southern one are not downloaded.
    assert not [url for url in quality.server.downloads() if "IDC_Score_-16_26" in url]


def test_land_that_never_has_a_score_means_a_missing_tile(quality):
    scores(quality, "Lanzarote", "-14_28", {1985: {}, 1986: {plan.Patch(-90, 150, -90, 400): 5}})
    with pytest.raises(AssertionError, match="Lanzarote: land that never has a score, a tile is missing"):
        quality.run(SCRIPT)
