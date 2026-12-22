"""Area maths and file writing — the two places a silent error would be invisible."""

from __future__ import annotations

import math
import subprocess

import numpy as np
import rasterio

from sensisat.config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG, pixel_area_m2
from sensisat.grid import PIXEL_DEG
from sensisat.raster import area_km2, fraction_grid, iou, row_areas_m2, write_cog


def test_pixel_area_shrinks_with_latitude():
    """A '10 m' pixel is 10 m north-south everywhere but narrower as you go north.

    This is the error that would inflate every area by ~12 % at Canary latitudes if
    pixels were counted and multiplied by a nominal 100 m2.
    """
    equator = pixel_area_m2(PIXEL_DEG, 0.0)
    canaries = pixel_area_m2(PIXEL_DEG, 28.0)
    assert canaries < equator
    assert math.isclose(canaries / equator, math.cos(math.radians(28.0)), rel_tol=1e-9)

    expected = (PIXEL_DEG * EARTH_MERIDIONAL_M_PER_DEG) * \
               (PIXEL_DEG * EARTH_EQUATORIAL_M_PER_DEG * math.cos(math.radians(28.0)))
    assert math.isclose(canaries, expected, rel_tol=1e-12)
    assert canaries < 100.0          # ~88 m2, not the nominal 100


def test_nominal_pixel_count_would_overstate_area(tiny_transform, square_mask):
    nominal_km2 = square_mask.sum() * 100 / 1e6
    assert area_km2(square_mask, tiny_transform) < nominal_km2


def test_row_areas_decrease_going_north(tiny_transform):
    areas = row_areas_m2((10, 10), tiny_transform)
    assert areas.shape == (10, 1)
    assert (np.diff(areas.ravel()) > 0).all()   # rows run north to south, so area grows


def test_fraction_grid_preserves_total_area(tiny_transform, square_mask):
    """Averaging a mask to coarser cells does NOT remove resolution inflation.

    The plan once claimed it did; it does not, and this test pins the real property
    so the claim cannot quietly come back.
    """
    frac, coarse = fraction_grid(square_mask, tiny_transform, None, cell_deg=PIXEL_DEG * 2)
    fine = (square_mask * row_areas_m2(square_mask.shape, tiny_transform)).sum()
    # row_areas_m2 already reflects the coarse cell size, so no extra factor here.
    coarse_total = (frac * row_areas_m2(frac.shape, coarse)).sum()
    assert math.isclose(fine, coarse_total, rel_tol=1e-3)


def test_iou_ignores_the_empty_background():
    a = np.zeros((10, 10), bool)
    a[0:4, 0:4] = True
    b = np.zeros((10, 10), bool)
    b[2:6, 2:6] = True
    assert math.isclose(iou(a, a), 1.0)
    assert math.isclose(iou(a, b), 4 / 28)          # 2x2 overlap, 28 in the union
    assert np.isnan(iou(np.zeros((4, 4), bool), np.zeros((4, 4), bool)))


def test_written_file_is_a_valid_cog(tmp_path, tiny_transform):
    arr = np.zeros((2, 512, 512), "uint8")
    arr[0, 100:300, 100:300] = 116
    arr[1, 100:300, 100:300] = 1
    path = write_cog(tmp_path / "x.tif", arr, tiny_transform, "EPSG:4326",
                     band_descriptions=["year", "provenance"], tags={"layer": "test"})
    with rasterio.open(path) as src:
        assert src.count == 2
        assert src.descriptions == ("year", "provenance")
        assert src.tags()["layer"] == "test"
        assert src.overviews(1)
    proc = subprocess.run(["rio", "cogeo", "validate", "--strict", str(path)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_two_dimensional_input_writes_one_band(tmp_path, tiny_transform):
    path = write_cog(tmp_path / "one.tif", np.zeros((256, 256), "uint8"),
                     tiny_transform, "EPSG:4326")
    with rasterio.open(path) as src:
        assert src.count == 1


def test_a_zero_beside_a_non_zero_band_is_written_as_zero(tmp_path, tiny_transform):
    """Issue #32. Band 1 holds a class only in a small square; band 2 is non-zero in
    a larger one, so most of the larger square has a 0 in band 1 beside a non-zero
    band 2. With nodata=0 on the source, GDAL's warper counted those pixels as
    measured and bumped the 0 to 1: on `loss-events`, class 1 is "new built-up
    cover", and the published map painted 48 times the new cover in its statistics.

    Every earlier test wrote bands that are non-zero in the same places, which is
    the one arrangement where the bump cannot happen, so none of them could see it.
    """
    from rasterio.enums import Resampling

    arr = np.zeros((2, 512, 512), "uint8")
    arr[0, 100:200, 100:200] = 2
    arr[1, 100:300, 100:300] = 1
    path = write_cog(tmp_path / "mixed.tif", arr, tiny_transform, "EPSG:4326",
                     nodata=0, resampling=Resampling.mode)
    with rasterio.open(path) as src:
        got = src.read()
        assert src.nodata == 0, "the file must still declare 0 as nodata"
        # The first overview never invents a 1. (Whether mode still leaves the 0s
        # out is the next test's question: this square is too solid to show it.)
        overview = src.read(1, out_shape=(256, 256))
    assert int(((arr[0] == 0) & (got[0] == 1)).sum()) == 0, "a 0 was bumped to 1"
    assert np.array_equal(got, arr)
    assert set(np.unique(overview)) == {0, 2}


def test_mode_overviews_keep_a_lone_pixel_beside_a_non_zero_band(tmp_path, tiny_transform):
    """Moving nodata to the output file (issue #32) must not change how the zoomed-out
    views are built. MODE keeps a lone building visible only because it leaves the
    0s out as nodata (CLAUDE.md #13): one pixel of 2 among three 0s is the mode of
    {2}, not of {2, 0, 0, 0}. One pixel per 8x8 block, beside a band that is
    non-zero everywhere, so every 2x2 and 4x4 block of the overviews holds exactly
    one of them. If the overviews ever stop leaving 0 out, all of them vanish."""
    from rasterio.enums import Resampling

    arr = np.zeros((2, 1024, 1024), "uint8")
    arr[0, 1::8, 1::8] = 2
    arr[1] = 1
    lone = int((arr[0] == 2).sum())
    path = write_cog(tmp_path / "sparse.tif", arr, tiny_transform, "EPSG:4326",
                     nodata=0, resampling=Resampling.mode)
    with rasterio.open(path) as src:
        assert src.overviews(1) == [2, 4]
        for size in (512, 256):
            overview = src.read(1, out_shape=(size, size))
            assert int((overview == 2).sum()) == lone, f"lone pixels lost at {size} px"


def test_no_nodata_is_written_as_none(tmp_path, tiny_transform):
    """The density layers (issue #18): 0 % sealed is a measurement, so the file must
    not declare any value as "not measured", or the averaged overviews skip it."""
    arr = np.zeros((256, 256), "uint8")
    arr[:10, :10] = 40
    path = write_cog(tmp_path / "none.tif", arr, tiny_transform, "EPSG:4326", nodata=None)
    with rasterio.open(path) as src:
        assert src.nodata is None
        assert np.array_equal(src.read(1), arr)
