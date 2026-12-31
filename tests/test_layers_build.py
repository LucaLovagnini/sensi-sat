"""Every published layer, built from the toy archipelago, against areas worked out from its plan."""

from __future__ import annotations

import numpy as np
import pytest
from toy import make as plan

from sensisat import encoding as enc
from sensisat import layers, qa
from sensisat.catalog import _slug
from sensisat.datasets import cadastre
from sensisat.grid import for_island, same_grid
from sensisat.raster import write_cog

GC = "Gran Canaria"


def km2(*patches: plan.Patch, island: str = GC) -> float:
    return plan.km2(island, *patches)


def write(layer: str, island: str = GC) -> layers.Built:
    """Build one layer and put its file where the next one looks for it."""
    built = layers.build(layer, island)
    write_cog(layers.PROCESSED / layer / f"{_slug(island)}.tif", built.data, built.transform, built.crs,
              nodata=built.nodata, tags=layers.file_labels(layer, island, built.properties))
    return built


def test_the_settlement_of_today_has_no_greenhouses_and_nothing_at_sea(toy):
    """WSF Tracker's first map shows the town, the suburb, ACROSS and the hamlet, 765 pixels;
    the greenhouses, 540, and a raft at sea, 54, are taken out. The new town is of July 2018,
    the fifth half-year."""
    built = layers.build("settlement-era-b", GC)
    first = (plan.TOWN, plan.SUBURB, plan.ACROSS, plan.HAMLET)
    p = built.properties
    assert (built.data == 1).sum() == 765 and (built.data == 5).sum() == plan.NEW_TOWN.pixels
    assert set(np.unique(built.data)) == {0, 1, 5} and built.data.dtype == "uint8"
    assert p["baseline_km2"] == round(km2(*first), 3) and p["footprint_km2"] == round(km2(*first, plan.NEW_TOWN), 3)
    assert p["greenhouse_removed_km2"] == round(km2(plan.GREENHOUSES), 3)
    assert (p["greenhouse_survey_year"], p["source_release"], p["epoch_labels"][5]) == (2024, "World_WSF_2607", "2018-07")
    series = p["extent_by_epoch"]
    assert [series[e] for e in (1, 4, 5, 21)] == [round(km2(*first), 3)] * 2 + [round(km2(*first, plan.NEW_TOWN), 3)] * 2


def test_the_settlement_until_2015_has_years_where_they_are_known(toy):
    """Of the 765 pixels, 684 have a year in WSF Evolution and the hamlet's 81 have none."""
    write("settlement-era-b")
    built = layers.build("settlement-era-a", GC)
    years, known = built.data
    for patch, year in plan.EVOLUTION[GC].items():
        assert (enc.decode_year(years[patch.cells]) == year).all() and (known[patch.cells] == enc.P_DATED).all()
    assert (years[plan.HAMLET.cells] == enc.UNDATED).all() and (known[plan.HAMLET.cells] == enc.P_UNDATED).all()
    p = built.properties
    assert (years > 0).sum() == 765
    assert (p["dated by the source"], p["pre-2016, undated"]) == (
        round(km2(plan.TOWN, plan.SUBURB, plan.ACROSS), 3), round(km2(plan.HAMLET), 3))
    # From the areas as they are stored, with three decimals: 0.060 of 0.067. The pixels say 89.4 %.
    assert p["dated_share_pct"] == round(100 * 0.060 / 0.067, 1) == 89.6
    assert p["extent_by_year"][1985] == round(km2(plan.ACROSS), 3)
    assert p["extent_by_year"][1989] == p["extent_by_year"][1985] and max(p["extent_by_year"]) == 2005
    assert p["greenhouse_survey_year"] == 2024


def test_the_later_layer_on_another_grid_is_refused(toy):
    built = layers.build("settlement-era-b", GC)
    write_cog(layers.PROCESSED / "settlement-era-b" / "gran-canaria.tif", built.data[:-1], built.transform, built.crs)
    with pytest.raises(ValueError, match="is not on the island's published grid"):
        layers.build("settlement-era-a", GC)


def test_the_registered_buildings_are_drawn_inside_the_coast(toy):
    """Five places of 60 x 60 m with a building, two of them without a year."""
    built = layers.build("buildings-dated", GC)
    p = built.properties
    assert p["municipalities"] == 2
    assert p["footprint_km2"] == pytest.approx(5 * 0.0036, abs=0.001)
    assert p["undated_km2"] == pytest.approx(2 * 0.0036, abs=0.0004)
    assert min(p["extent_by_year"]) == 1900 and max(p["extent_by_year"]) == 1960
    # The register's pixels are cut to the island: the same ground without its western part.
    whole = cadastre.year_first_built(GC, transform=built.transform, shape=built.data.shape, progress=False)[0]
    assert ((built.data > 0) <= (whole > 0)).all()


def test_the_greenhouses_are_a_layer_of_their_own(toy):
    built = layers.build("covered-agriculture", GC)
    assert (built.data[plan.GREENHOUSES.cells] == 1).all() and built.data.sum() == plan.GREENHOUSES.pixels
    assert built.properties["area_km2"] == round(km2(plan.GREENHOUSES), 3)
    assert built.properties["survey_year"] == 2024


def test_the_sealed_ground_is_a_percentage_without_the_greenhouses(toy, monkeypatch):
    """Two squares of 300 m, sealed 80 % and 37 %: 0.09 x 0.80 + 0.09 x 0.37 = 0.1053 km2. The
    second touches the greenhouses' rows and not their columns. Moved onto them, it is cut."""
    built = layers.build("density-current", GC)
    p = built.properties
    assert p["sealed_km2"] == p["sealed_km2_including_greenhouses"] == pytest.approx(0.1053, rel=0.01)
    assert (built.data[51, 51], built.data[183, 150], built.nodata) == (80, 37, None)
    # The producer is 90 % sure of the first square and 60 % of the second, which is under 80.
    assert p["mean_confidence_pct"] == pytest.approx(75, abs=0.5)
    assert p["low_confidence_share_pct"] == pytest.approx(100 * 0.09 / km2(plan.LAND[GC]), rel=0.02)

    from sensisat.datasets import crops
    over_all = np.ones(built.data.shape, "uint8")
    monkeypatch.setattr(crops, "greenhouse_mask", lambda island, **k: (over_all, None, None))
    covered = layers.build("density-current", GC)
    assert not covered.data.any() and covered.properties["sealed_km2"] == 0
    assert covered.properties["sealed_km2_including_greenhouses"] == p["sealed_km2"]


def test_the_built_surface_keeps_the_producers_square_metres(toy):
    """Four cells: 4 x 100 m2 in 1975 and 4 x 900 m2 in 2020, on both sides of a tile's edge."""
    for island in (GC, "Lanzarote"):
        built = layers.build("density-trend", island)
        assert built.data.shape[0] == 10 and built.data.dtype == "uint16" and built.nodata is None
        assert built.data[0].sum() == 400 and built.data[-1].sum() == 3600
        assert (built.properties["surface_km2"][1975], built.properties["surface_km2"][2020]) == (0.0, 0.004)
    assert built.properties["observed"][1980] == "interpolated"
    assert not same_grid((built.transform, built.data.shape[1:]), for_island("Lanzarote"))


def test_what_was_lost_and_gained_is_counted_for_each_period(toy):
    """Two squares of 300 m, 0.09 km2 each: one new and one lost by 2021, and nothing after."""
    built = layers.build("loss-events", GC)
    first, second = (built.properties["change_km2"][p] for p in ("2018-2021", "2021-2024"))
    assert (first["new_cover_km2"], first["loss_of_cover_km2"]) == pytest.approx((0.09, 0.09), rel=0.015)
    assert set(second.values()) == {0} and built.data.shape[0] == 2
    assert built.transform.a == pytest.approx(2 * plan.PIXEL)


def test_the_first_map_and_the_layer_before_it_stand_on_the_same_places(toy):
    write("settlement-era-b")
    write("settlement-era-a")
    a, b = (layers.PROCESSED / name / "gran-canaria.tif" for name in ("settlement-era-a", "settlement-era-b"))
    assert qa.same_places(a, b).passed


def test_nothing_is_built_in_the_reserve_but_what_somebody_puts_there(toy):
    """The gate with its real control: 3843 pixels of the reserve, without the road and the hut
    (tests/test_zones.py). One pixel is 0.026 % of them and passes; four are 0.104 % and fail."""
    built = layers.build("settlement-era-b", GC)
    clean = qa.negative_control("settlement-era-b", GC, built.data, built.transform)
    assert clean.passed and not clean.skipped and clean.value == 0
    invented = built.data.copy()
    invented[50, 150] = 1
    one = qa.negative_control("settlement-era-b", GC, invented, built.transform)
    assert one.passed and one.value == pytest.approx(100 / 3843, rel=1e-3)
    invented[50, 150:154] = 1
    assert not qa.negative_control("settlement-era-b", GC, invented, built.transform).passed


def test_an_empty_year_layer_has_no_series(tiny_transform):
    nothing = np.zeros((4, 4), "uint8")
    assert layers.extent_by_year(nothing, tiny_transform) == {} == layers.extent_by_epoch(nothing, tiny_transform, 21)
