"""Analysis 26, how much larger a layer looks when its zoomed-out copies are counted.

The layer planted here has two copies, 2 and 4 times smaller in each direction. A pixel of a copy
is coloured when anything beneath it is, so a pixel alone covers 4 and 16 times its ground there,
and a full block of 8 x 8 no more than its own.
"""

from __future__ import annotations

import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from toy import make as plan

from sensisat import config
from sensisat.catalog import mosaic_path

SCRIPT = "analysis_26_zoomed_out_copies.py"
WEST, NORTH = -15.65, 28.06                                 # the corner of the file


def km2(pixels: int, row: int) -> float:
    """Ground of so many pixels of 10 m around one row of the file."""
    return pixels * plan.PIXEL * 111.132 * plan.PIXEL * 111.320 * np.cos(np.radians(NORTH - row * plan.PIXEL))


@pytest.fixture
def layer(toy, monkeypatch):
    """1200 rows, which the script reads in three strips. Gran Canaria has 100 pixels, each alone, El
    Hierro one block of 40 x 40, and the third strip, on neither, 16 x 100 more."""
    def box(rows, columns):
        return (WEST + columns[0] * plan.PIXEL, NORTH - rows[1] * plan.PIXEL,
                WEST + columns[1] * plan.PIXEL, NORTH - rows[0] * plan.PIXEL)
    monkeypatch.setitem(config.ISLAND_BBOX, "El Hierro", box((400, 600), (0, 200)))
    monkeypatch.setitem(config.ISLAND_BBOX, "Gran Canaria", box((400, 600), (200, 400)))
    data = np.zeros((1200, 400), "uint8")
    data[480:560:8, 240:320:8] = 7                          # any half-year counts, not only the first map
    data[480:520, 40:80] = 1
    data[1100:1116, 80:180] = 1
    path = mosaic_path(toy.processed, "settlement-era-b")
    path.parent.mkdir()
    with rasterio.open(path, "w", driver="GTiff", height=1200, width=400, count=1, dtype="uint8", nodata=0, crs="EPSG:4326",
                       tiled=True, transform=Affine(plan.PIXEL, 0, WEST, 0, -plan.PIXEL, NORTH)) as file:
        file.write(data, 1)
        file.build_overviews([2, 4], Resampling.mode)           # as the published files have them
    return toy


def test_a_pixel_alone_grows_in_each_copy_and_a_block_does_not(layer):
    run = layer.run(SCRIPT)
    table = run.table("zoomed_out_copies.csv")
    assert table[["place", "times_smaller"]].to_numpy().tolist() == [
        [place, times] for place in ("El Hierro", "Gran Canaria", "all islands") for times in (1, 2, 4)]
    table = table.set_index(["place", "times_smaller"])
    assert table.loc["Gran Canaria", "times_the_real_area"].tolist() == [1, 4, 16]
    assert table.loc["El Hierro", "times_the_real_area"].tolist() == [1, 1, 1]
    # 3300 pixels in all, 3600 on the first copy and 4800 on the second.
    assert table.loc["all islands", "times_the_real_area"].tolist() == [1, 1.1, 1.5]
    assert table.loc["Gran Canaria", "km2"].tolist() == pytest.approx([km2(n, 520) for n in (100, 400, 1600)], abs=6e-4)
    assert table.loc[("El Hierro", 1), "km2"] == pytest.approx(km2(1600, 500), abs=6e-4)
    assert table.loc[("all islands", 1), "km2"] == pytest.approx(km2(1700, 510) + km2(1600, 1108), abs=6e-4)
    assert "zoomed" not in run.said and "Gran Canaria" in run.said


def test_each_row_has_the_area_of_its_own_latitude(layer):
    """With every pixel built, 1200 rows of 400. The southern ones are 0.1 % larger than the northern,
    0.02 km2 in all, and the strips do not all begin at the northern edge."""
    with rasterio.open(mosaic_path(layer.processed, "settlement-era-b"), "r+") as file:
        file.write(np.ones((1200, 400), "uint8"), 1)
    table = layer.run(SCRIPT).table("zoomed_out_copies.csv").set_index(["place", "times_smaller"])
    assert table.loc[("all islands", 1), "km2"] == pytest.approx(sum(km2(400, row + .5) for row in range(1200)), abs=6e-4)
