"""Counting registered buildings per island, where one municipality holds two islands."""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import box

from sensisat import zones
from sensisat.datasets import cadastre


@pytest.fixture
def two_islands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Teguise's case: one municipality, Lanzarote and La Graciosa."""
    land = gpd.GeoDataFrame({"name": ["La Graciosa", "Lanzarote"]}, crs="EPSG:4326",
                            geometry=[box(-13.54, 29.22, -13.46, 29.28), box(-13.80, 28.85, -13.42, 29.20)])
    monkeypatch.setattr(zones, "islands", lambda names=None: land)
    monkeypatch.setattr(cadastre, "codes_for", lambda name: {
        "Lanzarote": ["35024", "35004"], "La Graciosa": ["35024"]}.get(name, []))


def outlines(*centres: tuple[float, float]) -> gpd.GeoSeries:
    return gpd.GeoSeries([box(x - 5e-5, y - 5e-5, x + 5e-5, y + 5e-5) for x, y in centres], crs="EPSG:4326")


def test_a_building_counts_for_the_island_it_stands_on(two_islands) -> None:
    on_each = outlines((-13.50, 29.25), (-13.55, 29.05))
    assert cadastre.island_of_each("35024", on_each).tolist() == ["La Graciosa", "Lanzarote"]


def test_a_building_just_off_the_drawn_coast_goes_to_the_nearest_island(two_islands) -> None:
    pier = outlines((-13.50, 29.2195))                # 55 m south of La Graciosa, 2 km from Lanzarote
    assert cadastre.island_of_each("35024", pier).tolist() == ["La Graciosa"]


def test_a_municipality_on_one_island_needs_no_coastline(two_islands, monkeypatch) -> None:
    monkeypatch.setattr(zones, "islands", lambda names=None: pytest.fail("not needed"))
    assert cadastre.island_of_each("35004", outlines((-13.55, 29.05))).tolist() == ["Lanzarote"]


def test_a_missing_coastline_stops_the_count(two_islands, monkeypatch) -> None:
    """A failed lookup returns fewer islands, and every building would go to the one left."""
    one = zones.islands().iloc[:1]
    monkeypatch.setattr(zones, "islands", lambda names=None: one)
    with pytest.raises(RuntimeError, match="Lanzarote"):
        cadastre.island_of_each("35024", outlines((-13.55, 29.05)))
