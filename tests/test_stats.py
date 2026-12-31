"""Areas per zone: which zones count, and what an unknown kind of raster does."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Polygon, box

from sensisat import stats
from sensisat.grid import PIXEL_DEG
from sensisat.raster import write_cog


def test_a_zone_without_an_outline_is_left_out(tiny_transform, zones_gdf):
    zones = gpd.GeoDataFrame({"name": ["left half", "none", "empty"]}, crs="EPSG:4326",
                             geometry=[zones_gdf.geometry.iloc[0], None, Polygon()])
    masks = stats.zone_masks(zones, tiny_transform, (10, 10), "EPSG:4326")
    assert list(masks) == ["left half"] and masks["left half"].sum() == 50


def test_an_unknown_kind_is_refused_and_not_taken_for_another(tiny_transform, zones_gdf):
    with pytest.raises(ValueError, match="unknown kind 'percent'"):
        stats.zonal(np.ones((10, 10)), tiny_transform, "EPSG:4326", zones_gdf, kind="percent")


def test_a_file_gives_what_its_array_gives(tmp_path, tiny_transform):
    """100 m2 of built surface in each of 100 cells, half of them in the zone: 0.005 km2."""
    cells = np.full((10, 10), 100, "uint16")
    path = write_cog(tmp_path / "surface.tif", cells, tiny_transform, "EPSG:4326")
    edge = -15.5 + 5 * PIXEL_DEG
    half = gpd.GeoDataFrame({"name": ["west"]}, geometry=[box(-15.6, 28.0, edge, 28.2)], crs="EPSG:4326")
    [row] = stats.zonal_from_file(path, half, kind="amount").to_dict("records")
    assert (row["zone"], row["value_km2"], row["measure"]) == ("west", 0.005, "surface")
