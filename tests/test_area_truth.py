"""Are the square kilometres right? Checked against geometry that is not ours.

The other tests check that the area functions agree with each other. With every area made
8 % too small they all still passed (issue #73). Here the expected area comes from the
closed formula for a piece of the Earth, written in this file, and never from `raster.py`.

**The formula.** The Earth is close to an *ellipsoid*, a sphere a little flat at the poles;
WGS84 is the ellipsoid GPS and our coordinates use, given by its radius at the equator and
its flattening. The ground between two parallels and two meridians has an exact area there.

**The tolerance.** `raster.row_areas_m2` takes one length for a degree of latitude and one
for a degree of longitude at the equator, for the whole Earth. In the Canaries that gives
0.2 % more ground than the ellipsoid. So the tests accept 0.5 %, and say when it is more.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys

import geopandas as gpd
import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import box

from sensisat.config import ROOT
from sensisat.grid import PIXEL_DEG
from sensisat.raster import area_km2, row_areas_m2, weighted_km2
from sensisat.stats import zonal

EQUATOR_M = 6_378_137.0                     # WGS84, by definition
FLATTENING = 1 / 298.257223563              # WGS84, by definition
TOLERANCE = 0.005

NORTH, WEST = 28.4, -16.9                   # Tenerife's latitude
SIDE = 1200                                 # pixels in the grid, each way: about 12 km
#: The built block, in pixels: rows 100 to 1099, columns 200 to 799.
TOP, BOTTOM, LEFT, RIGHT = 100, 1100, 200, 800


def ground_km2(south: float, north: float, degrees_wide: float) -> float:
    """The exact area on WGS84 between two parallels, `degrees_wide` of longitude across."""
    e = math.sqrt(FLATTENING * (2 - FLATTENING))
    polar = EQUATOR_M * (1 - FLATTENING)

    def from_equator(lat: float) -> float:
        s = math.sin(math.radians(lat))
        return s / (1 - (e * s) ** 2) + math.atanh(e * s) / e
    return math.radians(degrees_wide) * polar**2 / 2 * (from_equator(north) - from_equator(south)) / 1e6


def block_km2(px: float, left: int = LEFT, right: int = RIGHT) -> float:
    """The exact area of the block, or of some of its columns, for pixels `px` degrees wide."""
    return ground_km2(NORTH - BOTTOM * px, NORTH - TOP * px, (right - left) * px)


def grid(px: float = PIXEL_DEG):
    return from_origin(WEST, NORTH, px, px)


@pytest.fixture(scope="module")
def block() -> np.ndarray:
    mask = np.zeros((SIDE, SIDE), dtype=bool)
    mask[TOP:BOTTOM, LEFT:RIGHT] = True
    return mask


def near(km2: float):
    return pytest.approx(km2, rel=TOLERANCE)


def test_the_formula_gives_the_known_surface_of_the_earth():
    """510,065,622 km2, from any reference on WGS84. The formula must not be trusted unchecked."""
    assert ground_km2(-90, 90, 360) == pytest.approx(510_065_622, abs=1)


def test_one_pixel_of_each_row_covers_the_ground_it_should():
    areas = row_areas_m2((SIDE, SIDE), grid())[:, 0]
    for row in (0, 600, SIDE - 1):
        north = NORTH - row * PIXEL_DEG
        assert areas[row] == near(ground_km2(north - PIXEL_DEG, north, PIXEL_DEG) * 1e6)


@pytest.mark.parametrize("px", [PIXEL_DEG, PIXEL_DEG / 2], ids=["10 m", "5 m"])
def test_a_block_of_buildings_has_its_real_area(block, px):
    assert area_km2(block, grid(px)) == near(block_km2(px))


def test_a_half_sealed_block_has_half_its_real_area(block):
    assert weighted_km2(block * 0.5, grid()) == near(block_km2(PIXEL_DEG) / 2)


def _zones() -> gpd.GeoDataFrame:
    """The grid cut in two at column 500, which cuts the block in two as well."""
    edges = [WEST + column * PIXEL_DEG for column in (0, 500, SIDE)]
    south = NORTH - SIDE * PIXEL_DEG
    return gpd.GeoDataFrame({"name": ["east", "west"]}, crs="EPSG:4326",
                            geometry=[box(edges[1], south, edges[2], NORTH), box(edges[0], south, edges[1], NORTH)])


@pytest.mark.parametrize("kind, value, scale, share", [("binary", 1, 1.0, 1.0), ("fraction", 50, 0.01, 0.5)])
def test_each_zone_gets_the_real_area_of_its_part(block, kind, value, scale, share):
    found = zonal(block * value, grid(), "EPSG:4326", _zones(), kind=kind, scale=scale).set_index("zone")
    south = NORTH - SIDE * PIXEL_DEG
    for zone, left, right, wide in (("west", LEFT, 500, 500), ("east", 500, RIGHT, SIDE - 500)):
        built, ground = share * block_km2(PIXEL_DEG, left, right), ground_km2(south, NORTH, wide * PIXEL_DEG)
        assert found.loc[zone, "value_km2"] == near(built)
        assert found.loc[zone, "zone_km2"] == near(ground)
        assert found.loc[zone, "share_pct"] == near(100 * built / ground)


def test_each_zone_gets_the_amount_that_stands_in_it(block):
    """Cells that already hold m2 of building: 25 m2 in each. No pixel area enters."""
    found = zonal(block * 25.0, grid(), "EPSG:4326", _zones(), kind="amount").set_index("zone")
    assert found.loc["west", "value_km2"] == pytest.approx(1000 * 300 * 25 / 1e6)
    assert found.loc["east", "value_km2"] == pytest.approx(1000 * 300 * 25 / 1e6)


@pytest.mark.parametrize("px", [PIXEL_DEG, PIXEL_DEG / 2], ids=["10 m", "5 m"])
def test_the_map_counts_the_real_area_of_a_view(px):
    """The browser's own code (`viewer/count.js`), with the table of pixel areas it is given.
    It is compared with `raster.py` elsewhere, so an error in both would pass there."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from publish import pixel_area_table

    script = f"""
        import {{rowAreas, areaHistogram, statsFromHistogram}} from './count.js';
        const width = {SIDE}, height = {SIDE}, values = new Uint8Array(width * height);
        for (let r = {TOP}; r < {BOTTOM}; r++) values.fill(100, r * width + {LEFT}, r * width + {RIGHT});
        const areas = rowAreas({json.dumps(pixel_area_table())}, {{north: {NORTH}, pixelDeg: {px}, height}});
        const histogram = areaHistogram(values, {{width, height, areas}});
        const year = statsFromHistogram(histogram, {{kind: 'year', years: [1998, 1999]}});
        const sealed = statsFromHistogram(histogram, {{kind: 'percent'}});
        console.log(JSON.stringify([year.extent_by_year, year.footprint_km2, sealed.sealed_km2]));"""
    run = subprocess.run([shutil.which("node") or "node", "--input-type=module", "-e", script],
                         cwd=ROOT / "viewer", capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    by_year, footprint, sealed = json.loads(run.stdout)
    assert by_year["1998"] == 0
    for km2 in (by_year["1999"], footprint, sealed):
        assert km2 == near(block_km2(px))
