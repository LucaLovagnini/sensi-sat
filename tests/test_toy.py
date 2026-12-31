"""The toy archipelago itself: the package works on it alone, and its areas are right."""

from __future__ import annotations

import contextlib
import importlib
import os
import pkgutil
import shutil
import sys
from pathlib import Path

import pytest
import requests
from toy import make as plan
from toy.install import installed, islands_as_they_were
from toy.run_script import forget_scripts

import sensisat
from sensisat import config, grid


def test_nothing_in_the_package_still_points_at_the_real_data(toy, tmp_path):
    """One folder left behind would have a test read the real downloads, or write over them."""
    paths = [(module.name, name, value) for module in pkgutil.walk_packages(sensisat.__path__, "sensisat.")
             for name, value in vars(importlib.import_module(module.name)).items() if isinstance(value, Path)]
    real = [config.ROOT / "data", config.ROOT / "docs" / "figures"]
    assert [p for p in paths if any(p[2].is_relative_to(folder) for folder in real)] == []
    # A default argument keeps the path it had when the function was made.
    from sensisat import data_version
    assert data_version.name() is None and data_version.read() == {}
    assert len([p for p in paths if p[2].is_relative_to(tmp_path)]) >= 15
    assert list(config.ISLAND_BBOX) == ["Gran Canaria", "Lanzarote", "La Graciosa"]


def test_a_script_imported_on_the_toy_is_not_kept_for_the_next_test(toy, monkeypatch):
    """m3_old_map keeps the maps it has drawn. The next test would have been given this one's."""
    monkeypatch.syspath_prepend(config.ROOT / "scripts")
    known = set(sys.modules) - {"m3_old_map"}
    importlib.import_module("m3_old_map")
    forget_scripts(known)
    assert "m3_old_map" not in sys.modules and "sensisat.config" in sys.modules


def test_the_islands_come_back_after_a_test_that_changed_them_too(_toy_files, tmp_path):
    """Loops and first matches depend on their order. A test that puts an island back into the
    toy's table does it with `monkeypatch`, whose repair comes last and took it away for good."""
    before = list(config.ISLAND_BBOX.items()), list(config.ISLAND_AREA_KM2.items())
    assert [name for name, _ in before[0]][:2] == ["El Hierro", "La Palma"]
    with islands_as_they_were(), pytest.MonkeyPatch.context() as patch, installed(_toy_files, tmp_path, patch):
        assert len(config.ISLAND_BBOX) == len(config.ISLAND_AREA_KM2) == 3
        patch.setitem(config.ISLAND_BBOX, "El Hierro", (0, 0, 1, 1))
        patch.delitem(config.ISLAND_BBOX, "Lanzarote")
    assert (list(config.ISLAND_BBOX.items()), list(config.ISLAND_AREA_KM2.items())) == before


def test_nothing_in_the_repository_can_be_written_from_the_toy(toy, tmp_path):
    """layer_pictures.py draws the pictures of the public page into viewer/pictures."""
    picture = config.ROOT / "viewer" / "pictures" / "place.jpg"
    real = picture.read_bytes()
    for change in (lambda: picture.write_bytes(b"x"), picture.unlink, lambda: picture.open("a"),
                   lambda: (tmp_path / "x").rename(picture), lambda: (config.ROOT / "new").mkdir(),
                   lambda: shutil.copy(__file__, picture)):
        (tmp_path / "x").write_bytes(b"x")
        with pytest.raises(PermissionError, match="would have changed"):
            change()
    assert picture.read_bytes() == real and len(toy.refused) == 6
    toy.refused.clear()


def test_a_refusal_that_a_script_swallowed_fails_the_test(_toy_files, tmp_path):
    """"! drawing failed: PermissionError", and on it goes, as if nothing had been tried."""
    with pytest.raises(AssertionError, match="not noticed by the test: .*zz_new"):
        with pytest.MonkeyPatch.context() as patch, installed(_toy_files, tmp_path, patch):
            with contextlib.suppress(Exception):
                (config.ROOT / "zz_new").write_text("x")
    assert not (config.ROOT / "zz_new").exists()


@pytest.fixture
def folder_of_ours():
    """A folder in the repository with a file in it, made for the test and gone after it. Asked for
    before `toy`, so that both can be done."""
    folder = config.ROOT / "tests" / "toy" / "zz_made_by_a_test"
    folder.mkdir()
    (folder / "x").write_text("x")
    yield folder
    shutil.rmtree(folder)


@pytest.mark.parametrize("here", ["the repository", "elsewhere"])
def test_a_whole_folder_is_judged_by_its_own_place(folder_of_ours, toy, tmp_path, monkeypatch, here):
    """rmtree deletes "x" inside an open folder, and "x" alone was taken for a file of the current
    one: a folder of the toy was refused, and one of the repository was emptied."""
    monkeypatch.chdir(config.ROOT if here == "the repository" else tmp_path)
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "x").write_text("x")
    shutil.rmtree(mine)
    assert not mine.exists()
    with pytest.raises(PermissionError, match="would have changed"):
        shutil.rmtree(folder_of_ours)
    assert (folder_of_ours / "x").read_text() == "x"
    toy.refused.clear()


def test_a_link_to_a_file_of_the_repository_changes_nothing_there(toy, tmp_path):
    (tmp_path / "link").symlink_to(__file__)
    assert (tmp_path / "link").samefile(__file__)
    for link in (os.symlink, os.link):
        with pytest.raises(PermissionError, match="would have changed"):
            link(tmp_path / "link", config.ROOT / "zz_link")
    toy.refused.clear()


def test_what_a_failed_script_said_is_not_lost(toy, monkeypatch, capsys):
    monkeypatch.setattr("toy.run_script.ROOT", toy.raw)
    (toy.raw / "scripts").mkdir()
    (toy.raw / "scripts" / "bad.py").write_text("print('the reason')\nraise SystemExit(1)\n")
    with pytest.raises(SystemExit):
        toy.run("bad.py")
    assert "the reason" in capsys.readouterr().err


def test_a_server_that_was_not_planted_answers_404_and_reaches_nobody(toy):
    assert requests.get("https://sensisat.org/").status_code == 404


@pytest.mark.parametrize("island", plan.BOXES)
def test_the_plan_and_the_package_mean_the_same_pixels(toy, island):
    """The grid is written out twice on purpose, here and in sensisat/grid.py."""
    _, _, height, width = plan.corner(island)
    transform, shape = grid.for_island(island)
    assert shape == (height, width)
    west, _, _, north = plan.bounds(island, plan.Patch(0, 1, 0, 1))
    assert (transform.c, transform.f) == pytest.approx((west, north), abs=1e-10)


def test_the_area_of_a_patch_is_what_a_map_says():
    """324 pixels of 9.983 m from south to north. From west to east a pixel is 10.0000 m at
    the equator, and at 28.005 N the cosine of the latitude, 0.88291, makes it 8.829 m."""
    assert plan.km2("Gran Canaria", plan.TOWN) == pytest.approx(324 * 9.98316 * 8.8291 / 1e6, rel=1e-4)
