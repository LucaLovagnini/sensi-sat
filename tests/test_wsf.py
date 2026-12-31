"""Which map tiles are asked for, and what an answer that is not a file means (issue #58)."""

from __future__ import annotations

from functools import partial
from types import SimpleNamespace

import pytest
from toy import make as plan

from sensisat.datasets import wsf
from sensisat.grid import for_island
from sensisat.raster import area_km2

TILES = [(-16, 28), (-16, 26)]


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The producer's server: {tile corner: HTTP status}, and 0 for no answer at all."""
    status = dict.fromkeys(TILES, 200)
    by_url = {wsf.tile_url("wsf2019", *corner): corner for corner in TILES}
    monkeypatch.setattr(wsf, "RAW", tmp_path)
    monkeypatch.setattr(wsf, "head", lambda url: (status[by_url[url]], None))
    monkeypatch.setattr(wsf, "fetch", lambda url, dest, quiet: SimpleNamespace(path=dest))
    return status


def names() -> list[str]:
    return [p.name for p in wsf.fetch_tiles("wsf2019", tiles=TILES, quiet=True)]


def test_a_tile_the_producer_does_not_have_is_left_out(server):
    server[-16, 26] = 404
    assert names() == ["WSF2019_v1_-16_28.tif"]


@pytest.mark.parametrize("status, said", [(0, "no answer"), (503, "HTTP 503"), (403, "HTTP 403")])
def test_a_server_that_does_not_say_is_an_error_and_not_a_hole_in_the_map(server, status, said):
    server[-16, 26] = status
    with pytest.raises(ConnectionError, match=said):
        names()
    with pytest.raises(ConnectionError, match=said):
        wsf.available_tiles("wsf2019", bbox=(-15.9, 26.5, -14.5, 28.5))


def test_a_tile_on_disk_needs_no_server(server, tmp_path):
    server.update(dict.fromkeys(TILES, 0))
    (tmp_path / "wsf2019").mkdir()
    for lon, lat in TILES:
        (tmp_path / "wsf2019" / f"WSF2019_v1_{lon}_{lat}.tif").touch()
    assert len(names()) == 2


# ---------------------------------------------------------------------------
# On the toy archipelago: Gran Canaria is on 28 N, where two tiles meet
# ---------------------------------------------------------------------------

def test_the_years_of_two_tiles_meet_without_a_gap(toy):
    """ACROSS stands on both sides of 28 N. Each 30 m pixel becomes 3 x 3 of ours."""
    transform, shape = for_island("Gran Canaria")
    years = wsf.evolution_on_grid(transform, shape)
    for patch, year in plan.EVOLUTION["Gran Canaria"].items():
        assert (years[patch.cells] == year).all()
    assert (years > 0).sum() == sum(p.pixels for p in plan.EVOLUTION["Gran Canaria"])
    assert len(toy.server.downloads()) == 2

    toy.server.down = True                            # and the second time nobody is asked
    assert (wsf.evolution_on_grid(transform, shape) == years).all()


def test_a_tile_the_producer_lost_stops_the_layer(toy):
    """Skipped, it would read as settlement without a year. The other tile is there."""
    toy.server.files = {url: f for url, f in toy.server.files.items() if "evolution_v1_-16_26" not in url}
    with pytest.raises(FileNotFoundError, match="tile -16,26 is not in .* did not give it"):
        wsf.evolution_on_grid(*for_island("Gran Canaria"))


def test_a_year_is_asked_of_the_dated_product_and_the_others_have_one_answer(toy):
    box = plan.BOXES["Gran Canaria"]

    def area(product, **asked):
        mask, transform, crs = wsf.built_mask(product, box, **asked)
        assert mask.dtype == bool and crs == "EPSG:4326"
        return area_km2(mask, transform)

    km2 = partial(plan.km2, "Gran Canaria")
    assert area("wsf_evolution", year=1985) == pytest.approx(km2(plan.ACROSS), rel=1e-3)
    assert area("wsf_evolution", year=2004) == pytest.approx(km2(plan.ACROSS, plan.TOWN), rel=1e-3)
    everything = km2(plan.ACROSS, plan.TOWN, plan.SUBURB)
    assert area("wsf_evolution") == pytest.approx(everything, rel=1e-3)
    assert area("wsf2015") == pytest.approx(everything, rel=1e-3)
    assert area("wsf2019") == pytest.approx(everything + km2(plan.NEW_TOWN), rel=1e-3)


def test_the_binary_maps_hold_ones_and_not_the_producers_255(toy):
    values, _, _ = wsf.load("wsf2015", plan.BOXES["Gran Canaria"])
    assert sorted(set(values.flat)) == [0, 1]


def test_what_cannot_be_read_is_named(toy, capsys):
    with pytest.raises(ValueError, match="unknown product 'wsf2030'"):
        wsf.fetch_tiles("wsf2030")
    with pytest.raises(FileNotFoundError, match="no wsf2015 tiles for bbox"):
        wsf.load("wsf2015", (-20.5, 24.5, -20.1, 24.9))                    # open sea
    assert wsf.fetch_tiles("wsf2015", tiles=[(-22, 24)]) == []
    assert "skip wsf2015 tile -22,24: the producer has none" in capsys.readouterr().out
