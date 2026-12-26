"""Which map tiles are asked for, and what an answer that is not a file means (issue #58)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sensisat.datasets import wsf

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
