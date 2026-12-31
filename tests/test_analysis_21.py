"""Analysis 21, do GHSL and the property register agree about when the islands were built?

Eight small islands with one picture each of the two published layers. A pixel is 0.001 degrees,
at 28 N 111.132 m x 98.29 m = 0.010923 km2, or 1.0923 hectares.
"""

from __future__ import annotations

import numpy as np
import pytest
import rasterio
from affine import Affine
from shapely.geometry import box
from toy import more

from sensisat import encoding as enc

SCRIPT = "analysis_21_ghsl_vs_cadastre_timing.py"
ISLANDS = ["Gran Canaria", "Tenerife", "Fuerteventura", "Lanzarote", "La Palma", "La Gomera", "El Hierro", "La Graciosa"]
PIXEL_KM2 = .001 * 111.132 * .001 * 111.320 * np.cos(np.radians(28.0))
#: Pixels first built in each year, on some of the islands; and GHSL's km2 at each date.
BUILT = {"Gran Canaria": {1900: 60, 1975: 40, 1976: 26, 1980: 4, 1983: 30, 1990: 30, 1994: 30, 1999: 16,
                          **dict.fromkeys(range(2000, 2008), 8), 2009: 6, 2012: 1, 2019: 1, 2020: 1, 2023: 3},
         "Tenerife": {2003: 2}, "El Hierro": {2003: 2}, "La Graciosa": {2015: 1}}
GHSL = {"Gran Canaria": [50, 60, 70, 80, 90, 100, 110, 120, 130, 145], "Tenerife": [10] * 10}


@pytest.fixture
def layers(toy):
    land = {}
    for n, island in enumerate(ISLANDS):
        west = -18 + n / 2
        transform, slug = Affine(.001, 0, west, 0, -.001, 28.02), island.lower().replace(" ", "-")
        land[island.replace(" ", "_")] = box(west, 27.98, west + .03, 28.02)       # 40 rows, 30 of 40 columns
        years = np.zeros((40, 40), "uint8")
        at_sea, on_land = years[:, 30:], np.zeros(40 * 30, "uint8")
        at_sea[:] = enc.encode_year(1970)                                          # and not on the island
        dated = [enc.encode_year(y) for y, count in BUILT.get(island, {}).items() for _ in range(count)]
        on_land[:len(dated)] = dated
        on_land[-50:] = enc.UNDATED                                                # built, nobody knows when
        years[:, :30] = on_land.reshape(30, 40).T                                  # down each column: the
        surface = np.zeros((10, 2, 2), "uint32")                                   # years on all latitudes
        surface[:, 0, 0] = np.array(GHSL.get(island, [0] * 10)) * 1e6
        for layer, data in (("buildings-dated", years[None]), ("density-trend", surface)):
            (toy.processed / layer).mkdir(exist_ok=True)
            with rasterio.open(toy.processed / layer / f"{slug}.tif", "w", driver="GTiff", height=data.shape[1],
                               width=data.shape[2], count=len(data), dtype=data.dtype, crs="EPSG:4326",
                               transform=transform) as file:
                file.write(data)
    more.add_islands(toy, **land)
    return toy


def test_the_two_curves_and_how_they_grow(layers):
    """The register, in pixels: 100 by 1975, 130 by 1980, 160, 190, 220, 244 by 2000 (8 of that
    year), 288 by 2005 (5 x 8 and 4 on other islands), 310 by 2010, 312 by 2015, 314 by 2020. GHSL adds
    10 km2 every five years, and 15 at the end."""
    said = layers.run(SCRIPT).said
    pixels = [100, 130, 160, 190, 220, 244, 288, 310, 312, 314]
    ghsl = [60, 70, 80, 90, 100, 110, 120, 130, 140, 155]
    for n, year in enumerate(range(1975, 2025, 5)):
        ratio = [(ghsl[n] - ghsl[n - 1]) / ((pixels[n] - pixels[n - 1]) * PIXEL_KM2)] if n else []
        assert more.row(said, str(year)) == pytest.approx(
            [ghsl[n], round(100 * ghsl[n] / 60), pixels[n] * PIXEL_KM2, pixels[n], *ratio], abs=.0051, rel=1e-3), year
    # The steps that end by 2010: from 10 km2 against 44 pixels to 10 against 22.
    low, high = more.after(said, "the increment ratio stays within", "-")
    assert (low, high) == pytest.approx((10 / (44 * PIXEL_KM2), 10 / (22 * PIXEL_KM2)), rel=1e-3)
    assert more.after(said, "After 2010 it jumps to", "and") == pytest.approx(
        [10 / (2 * PIXEL_KM2), 15 / (2 * PIXEL_KM2)], rel=1e-3)
    assert more.after(said, "largest increment of the whole series is") == [15]


def test_the_crash_of_2008_in_hectares_a_year(layers):
    """2000 to 2007: 8 pixels a year, and 4 more in 2003, so 8.5. 2012 to 2019: 1 in 2012, 2015
    and 2019, so 0.375, which is 4 % of it."""
    said = layers.run(SCRIPT).said.split("2. THE 2008 CRASH")[1]
    hectare = 100 * PIXEL_KM2
    assert more.row(said, "1999") == pytest.approx([16 * hectare], abs=.051)
    assert more.row(said, "2003") == pytest.approx([12 * hectare], abs=.051)
    assert more.row(said, "2008") == [0] and more.row(said, "2024") == [0]
    assert more.row(said, "2023") == pytest.approx([3 * hectare], abs=.051)
    assert more.after(said, "2000-2007 mean", "2012-2019 mean", "(") == [
        round(8.5 * hectare, 1), round(.375 * hectare, 1), 4]
    bars = {line.split()[0]: line.count("#") for line in said.splitlines() if line.strip()[:4].isdigit()}
    assert bars["1999"] == 40 and bars["2003"] in (29, 30) and bars["2008"] == 0      # against the largest year
