"""The toy archipelago itself: the package works on it alone, and its areas are right."""

from __future__ import annotations

import importlib
import pkgutil
import sys
from pathlib import Path

import pytest
import requests
from toy import make as plan
from toy.run_script import forget_scripts

import sensisat
from sensisat import config, grid


def test_nothing_in_the_package_still_points_at_the_real_data(toy, tmp_path):
    """One folder left behind would have a test read the real downloads, or write over them."""
    paths = [(module.name, name, value) for module in pkgutil.walk_packages(sensisat.__path__, "sensisat.")
             for name, value in vars(importlib.import_module(module.name)).items() if isinstance(value, Path)]
    real = [config.ROOT / "data", config.ROOT / "docs" / "figures"]
    assert [p for p in paths if any(p[2].is_relative_to(folder) for folder in real)] == []
    assert len([p for p in paths if p[2].is_relative_to(tmp_path)]) >= 15
    assert list(config.ISLAND_BBOX) == ["Gran Canaria", "Lanzarote", "La Graciosa"]


def test_a_script_imported_on_the_toy_is_not_kept_for_the_next_test(toy, monkeypatch):
    """m3_old_map keeps the maps it has drawn. The next test would have been given this one's."""
    monkeypatch.syspath_prepend(config.ROOT / "scripts")
    known = set(sys.modules) - {"m3_old_map"}
    importlib.import_module("m3_old_map")
    forget_scripts(known)
    assert "m3_old_map" not in sys.modules and "sensisat.config" in sys.modules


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
