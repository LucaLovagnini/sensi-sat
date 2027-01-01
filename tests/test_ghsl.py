"""GHSL, square metres of built surface: the right tiles, the right cells, and no hole in between."""

from __future__ import annotations

import io
import shutil
import zipfile

import pytest
from toy import make as plan
from toy import more

from sensisat.datasets import ghsl


def test_an_island_on_the_edge_of_two_tiles_is_read_from_both(toy):
    """The tiles of GHSL do not begin at whole degrees: these two meet at 29.0996 N, across
    Lanzarote. Two of its four built cells are in each, and a cell holds 100 m2 in 1975."""
    cells, transform, crs = ghsl.load(1975, plan.BOXES["Lanzarote"])
    assert ghsl.tiles_for_bbox(plan.BOXES["Lanzarote"]) == [(6, 17), (7, 17)]
    assert cells.sum() == 4 * 100 and crs == "EPSG:4326"

    rows, columns = plan.ghsl_cells("Lanzarote")
    row = round((transform.f - (plan.GHSL_NORTH - rows.start * plan.GHSL_CELL)) / plan.GHSL_CELL)
    column = round((plan.GHSL_WEST + columns.start * plan.GHSL_CELL - transform.c) / plan.GHSL_CELL)
    assert (cells[row:row + 2, column:column + 2] == 100).all()


def test_every_epoch_has_its_own_file(toy):
    box = plan.BOXES["Gran Canaria"]
    assert ghsl.tiles_for_bbox(box) == [(7, 17)]
    for epoch in (1975, 2000, 2020):
        assert ghsl.load(epoch, box)[0].sum() == 4 * plan.GHSL_VALUE[epoch]
    with pytest.raises(ValueError, match="epoch 1977 not published"):
        ghsl.fetch_tiles(1977, box)


def test_the_bounds_of_a_tile_are_the_ones_read_from_the_real_one():
    """Read from the file of R7_C17 on 2026-09-19."""
    assert ghsl.tile_bounds(7, 17) == pytest.approx((-20.00792, 19.09958, -10.00792, 29.09958), abs=1e-5)
    west, south, east, north = ghsl.tile_bounds(7, 17)
    assert ghsl.tile_for(west + 1e-6, north - 1e-6) == ghsl.tile_for(east - 1e-6, south + 1e-6) == (7, 17)


def test_an_epoch_says_how_much_of_it_was_seen():
    """Pictures exist of 1975, 1990 and 2000, of 2014 and 2018, and of no other year."""
    told = {epoch: ghsl.is_observed(epoch) for epoch in ghsl.EPOCHS}
    assert [e for e, how in told.items() if how == "observed"] == [1975, 1990, 2000]
    assert [e for e, how in told.items() if how == "near-observed"] == [2015, 2020]
    assert [e for e, how in told.items() if how == "projected"] == [2025, 2030]
    assert told[2005] == "interpolated"


def test_an_unzipped_tile_is_not_downloaded_again(toy):
    ghsl.load(1990, plan.BOXES["Gran Canaria"])
    toy.server.down = True
    assert ghsl.load(1990, plan.BOXES["Gran Canaria"])[0].sum() == 4 * 300


def test_an_archive_without_a_map_is_an_error_and_not_a_hole(toy):
    """Half of Lanzarote would have been drawn as never built on."""
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as zf:
        zf.writestr("readme.txt", "-")
    [north] = [url for url in toy.server.files if "E1975" in url and "R6_C17" in url]
    toy.server.files[north] = empty.getvalue()
    with pytest.raises(ValueError, match="R6_C17.zip holds no map"):
        ghsl.load(1975, plan.BOXES["Lanzarote"])


def test_an_interrupted_unpacking_leaves_no_half_file_behind(toy, monkeypatch):
    """The next run took the half file for the whole one."""
    def stopped(src, dst):
        dst.write(src.read(100))
        raise KeyboardInterrupt
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(shutil, "copyfileobj", stopped)
        ghsl.load(1975, plan.BOXES["Gran Canaria"])
    assert ghsl.load(1975, plan.BOXES["Gran Canaria"])[0].sum() == 400


def test_a_newer_archive_put_in_the_place_of_the_old_one_is_used(toy):
    box = plan.BOXES["Gran Canaria"]
    assert ghsl.load(1975, box)[0].sum() == 400
    [old] = (toy.raw / "ghsl").glob("*E1975*R7_C17.zip")
    [newer] = [body for url, body in toy.server.files.items() if "E1990" in url and "R7_C17" in url]
    old.write_bytes(more.renamed(newer, "E1990", "E1975"))
    assert ghsl.load(1975, box)[0].sum() == 4 * plan.GHSL_VALUE[1990]


def test_without_the_archive_the_map_on_disk_is_used_and_kept(toy):
    box = plan.BOXES["Gran Canaria"]
    ghsl.load(1975, box)
    for archive in (toy.raw / "ghsl").glob("*.zip"):
        archive.unlink()
    toy.server.down = True
    assert ghsl.load(1975, box)[0].sum() == 400
