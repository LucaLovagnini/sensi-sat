"""Copernicus: its own flat map in metres, its class codes, and what must not be read as data."""

from __future__ import annotations

import numpy as np
import pytest
from toy import make as plan

from sensisat.datasets import copernicus as cop
from sensisat.grid import for_island
from sensisat.raster import area_km2

#: A square of 300 m a side.
SQUARE = (plan.SQUARE_M / 1000) ** 2


def test_a_square_in_metres_lands_around_its_place_on_our_grid(toy):
    """EPSG:3035, the producer's map, is turned by some 20 degrees against ours here, so the
    square is too: its middle and its area are known, and its edges are not worked out."""
    built, transform, crs = cop.on_grid("ibu_2021", "Gran Canaria")
    assert built.shape == for_island("Gran Canaria")[1] and crs == "EPSG:4326"
    assert area_km2(built == 1, transform) == pytest.approx(2 * SQUARE, rel=0.01)
    for row, column in plan.SEALED:
        rows, columns = np.nonzero(built[row - 30:row + 31, max(column - 30, 0):column + 31] == 1)
        assert (rows.mean(), columns.mean()) == pytest.approx((30, 30), abs=0.6)


def test_a_class_is_copied_and_never_blended(toy):
    """1 and 2 stand 300 m apart; between new cover and loss there is no class 1.5."""
    change, transform, _ = cop.on_grid("ibuc_2018_2021", "Gran Canaria")
    assert set(np.unique(change)) <= {0, 1, 2, 255}
    assert area_km2(change == cop.NEW_COVER, transform) == pytest.approx(SQUARE, rel=0.01)
    assert area_km2(change == cop.LOSS_OF_COVER, transform) == pytest.approx(SQUARE, rel=0.01)
    assert not cop.on_grid("ibuc_2021_2024", "Gran Canaria")[0].any()


def test_the_sealed_share_is_a_fraction_and_outside_the_map_is_not_sealed(toy):
    share, transform, _ = cop.sealed_fraction("Gran Canaria")
    assert share.max() == pytest.approx(0.80) and share.dtype == "float32"
    assert (share[51, 51], share[183, 150]) == pytest.approx((0.80, 0.37))
    sealed = float((share * area_km2(np.ones((1, 1)), transform)).sum())
    assert sealed == pytest.approx((0.80 + 0.37) * SQUARE, rel=0.01)


def test_a_hundred_and_one_percent_is_a_code_and_not_a_measurement(toy, monkeypatch):
    """255 is "outside the mapped area". As a number it would be the densest town in Europe."""
    grid = for_island("Gran Canaria")
    values = np.zeros(grid[1], dtype="float32")
    values[0, :3] = 255, 101, 100
    monkeypatch.setattr(cop, "on_grid", lambda *a, **k: (values, grid[0], "EPSG:4326"))
    assert cop.sealed_fraction("Gran Canaria")[0][0, :3].tolist() == [0, 0, 1]


def test_the_status_of_one_year_on_the_producers_own_grid(toy):
    mask, transform, crs = cop.built_mask("ibu_2024", island="Gran Canaria")
    assert crs.to_epsg() == 3035 and transform.a == 10
    assert mask.sum() == 2 * 30 * 30                         # squares of 300 m, pixels of 10 m
    with pytest.raises(ValueError, match="'ibuc_2018_2021' is a change layer, not a status layer"):
        cop.built_mask("ibuc_2018_2021", island="Gran Canaria")


def test_without_a_box_every_tile_is_joined(toy):
    everything, transform, crs = cop.load("ibu_2021")
    assert crs.to_epsg() == 3035 and (everything == 1).sum() == 2 * 30 * 30
    assert everything.shape[1] * transform.a > 200_000                        # to Lanzarote and beyond


@pytest.mark.parametrize("product", ["ibuc_2018_2021", "ibuc_2021_2024"])
def test_the_names_of_the_classes_are_read_in_both_ways_they_are_written(toy, product):
    """The 2021 style sheets put the number first and name every slot; the 2024 ones do neither."""
    assert cop.legend(product) == {
        0: "Unchanged non-built-up areas", 1: "New cover", 2: "Loss of cover", 10: "Unchanged built-up areas",
        11: "Increased built-up density", 12: "Decreased built-up density", 255: "Outside area"}
    assert {code: name.lower() for code, name in cop.CHANGE_CLASSES.items()}.keys() == cop.legend(product).keys() - {255}


def test_only_the_codes_above_a_hundred_are_not_measurements(toy):
    """0 is written "All non-impervious areas" and not "0%", and was listed among the codes that
    must never be read as data: a field would have been "not measured"."""
    assert cop.special_codes("imd_2024") == {255: "Outside area"}
    assert cop.special_codes("imdcl_2024") == {255: "Outside area"}
    assert len(cop.legend("imd_2024")) == 102


def test_a_map_without_a_style_sheet_has_no_names(toy):
    for sheet in (toy.raw / "hrl" / "110241").rglob("*.sld"):
        sheet.unlink()
    assert cop.legend("ibuc_2018_2021") == {}


def test_a_download_that_is_not_there_says_which_and_how_to_get_it(toy):
    with pytest.raises(FileNotFoundError, match="IBU_2018_010m.*land.copernicus.eu account.*order 110252"):
        cop.tiles("ibu_2018")
    with pytest.raises(ValueError, match="unknown product 'ibu_1999'"):
        cop.tiles("ibu_1999")


def zip_the_order(toy, order: str) -> None:
    """What a download leaves: an archive of the order, in it an archive per tile, all unpacked."""
    results = toy.raw / "hrl" / order / "Results"
    for tile in [p for p in results.iterdir() if p.is_dir()]:
        (results / f"{tile.name}.zip").write_bytes(plan._zip({p.name: p.read_bytes() for p in tile.iterdir()}))
    (toy.raw / "hrl" / f"{order}.zip").write_bytes(
        plan._zip({f"Results/{p.name}": p.read_bytes() for p in results.glob("*.zip")}))


@pytest.mark.parametrize("newer", ["the archive of a tile", "the archive of the order"])
def test_a_newer_order_that_nobody_unpacked_stops_the_build(toy, newer):
    zip_the_order(toy, "110281")
    assert len(cop.tiles("imd_2024")) == 2 and len(cop.legend("imd_2024")) == 102
    results = toy.raw / "hrl" / "110281" / "Results"
    tile = next(results.glob("*E16N10*.zip"))
    other = plan._zip({f"{tile.stem}.tif": b"another map"})
    if newer == "the archive of a tile":
        tile.write_bytes(other)
        (toy.raw / "hrl" / "110281.zip").unlink()
    else:
        (toy.raw / "hrl" / "110281.zip").write_bytes(plan._zip({f"Results/{tile.name}": other}))
    for read in (cop.tiles, cop.legend):
        with pytest.raises(ValueError, match="is not what is in .*Unpack the archive there again") as stopped:
            read("imd_2024")
        assert tile.stem in str(stopped.value)


@pytest.mark.parametrize("ending", [".tif", ".TIF"])
def test_two_revisions_of_one_map_are_not_both_read(toy, ending):
    """The older one is left when a newer order is unpacked over it, under another name."""
    tile = next((toy.raw / "hrl" / "110281").rglob("*E16N10*.tif"))
    newer = tile.parents[1] / tile.parent.name.replace("_R01", "_R02")
    newer.mkdir()
    (newer / f"{newer.name}{ending}").write_bytes(tile.read_bytes())
    with pytest.raises(ValueError, match=f"two revisions of one map, .*E16N10_03035_V01_R01.tif and .*_R02{ending}"):
        cop.tiles("imd_2024")


def test_names_in_capitals_are_found_and_checked_like_the_others(toy):
    """A tile that is not found leaves a hole in the map, and an archive that is not is not compared."""
    results = toy.raw / "hrl" / "110281" / "Results"
    for path in [*results.rglob("*E16N10*.tif"), *results.rglob("*E16N10*/*.sld")]:
        path.rename(path.with_suffix(path.suffix.upper()))
    assert len(cop.tiles("imd_2024")) == 2
    tile = next(path for path in results.iterdir() if "E16N10" in path.name)
    (results / f"{tile.name}.ZIP").write_bytes(plan._zip({"another.tif": b"-"}))
    with pytest.raises(ValueError, match="is not what is in .*E16N10.*ZIP"):
        cop.tiles("imd_2024")
