"""Area maths and file writing — the two places a silent error would be invisible."""

from __future__ import annotations

import math
import subprocess

import numpy as np
import rasterio

from sensisat.config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG, pixel_area_m2
from sensisat.grid import PIXEL_DEG
from sensisat.raster import (
    area_km2,
    describe,
    fraction_grid,
    iou,
    is_geographic,
    place_tiles,
    read_window,
    resample_to,
    row_areas_m2,
    to_web_mercator,
    write_cog,
)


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


def _tile(path, west, north, step, values):
    """A tile on a grid of its own: no declared nodata, like WSF Evolution's."""
    from rasterio.transform import from_origin
    with rasterio.open(path, "w", driver="GTiff", height=values.shape[0], width=values.shape[1], count=1,
                       dtype="int32", crs="EPSG:4326", transform=from_origin(west, north, step, step)) as dst:
        dst.write(values.astype("int32"), 1)
    return path


def test_each_tile_is_placed_from_its_own_corner(tmp_path, tiny_transform):
    """Issue #69. Two tiles whose grids do not line up, one above the other. On the joined
    way every tile was moved by a whole number of its pixels to fit one common grid, so
    each landed in a wrong place of its own. Checked against the plain definition, one
    pixel at a time: the value of the tile's pixel under the centre of ours."""
    step = 3 * PIXEL_DEG
    west, top = tiny_transform.c, tiny_transform.f
    rng = np.random.default_rng(69)
    upper, lower = rng.integers(1985, 2016, (2, 8, 14))
    lower[2:4, 3:5] = 0                                     # never settled
    corners = [(west - 1.4 * step, top + 1.8 * step), (west - 0.7 * step, top - 5.45 * step)]
    paths = [_tile(tmp_path / f"{i}.tif", *corner, step, values)
             for i, (corner, values) in enumerate(zip(corners, (upper, lower), strict=True))]

    shape = (33, 30)
    placed = place_tiles(paths, tiny_transform, shape)
    from_upper = from_lower = 0
    for row in range(shape[0]):
        for col in range(shape[1]):
            lon, lat = tiny_transform * (col + .5, row + .5)
            want = 0
            for (w, n), values in zip(corners, (upper, lower), strict=True):
                r, c = math.floor((n - lat) / step), math.floor((lon - w) / step)
                if want == 0 and 0 <= r < 8 and 0 <= c < 14:
                    want = values[r, c]
                    from_upper, from_lower = from_upper + (values is upper), from_lower + (values is lower)
            assert placed[row, col] == want, (row, col)
    assert min(from_upper, from_lower) > 300, "one of the two tiles was hardly used"


def _value_at(arr, transform, lon, lat):
    col, row = ~transform * (lon, lat)
    return arr[math.floor(row), math.floor(col)]


def test_a_window_keeps_every_pixel_in_its_own_place(tmp_path):
    """Issue #69. The box asked for starts inside a pixel, as an island's box always does.
    rasterio's merge then calls the corner of the box the corner of its first pixel, and
    the whole picture moves: GHSL was drawn half a cell out, 46 m north and 41 m east."""
    step = 1 / 1200
    west, north = -16.0, 28.5
    values = np.arange(1, 1201).reshape(30, 40)              # every pixel can be told apart
    left = _tile(tmp_path / "l.tif", west, north, step, values)
    right = _tile(tmp_path / "r.tif", west + 40 * step, north, step, values + 5000)
    for part in (.25, .5, .9):
        box = (west + (10 + part) * step, north - (20 + part) * step,
               west + (60 + part) * step, north - (5 + part) * step)
        arr, transform, _ = read_window([left, right], box)
        for col in range(11, 60):
            for row in range(6, 20):
                lon, lat = west + (col + .5) * step, north - (row + .5) * step
                want = values[row, col] if col < 40 else values[row, col - 40] + 5000
                assert _value_at(arr, transform, lon, lat) == want, (part, row, col)
        # It covers the box, with less than one pixel to spare on each side.
        w, n = transform.c, transform.f
        e, s = w + arr.shape[1] * step, n - arr.shape[0] * step
        assert all(-1e-9 <= gap < step for gap in (box[0] - w, n - box[3], e - box[2], box[1] - s))


def test_a_box_on_whole_pixels_is_read_as_it_is(tmp_path):
    step = 1 / 1200
    tile = _tile(tmp_path / "t.tif", -16.0, 28.5, step, np.arange(1, 1201).reshape(30, 40))
    arr, _, _ = read_window([tile], (-16.0 + 3 * step, 28.5 - 9 * step, -16.0 + 7 * step, 28.5 - 4 * step))
    assert arr.shape == (5, 4) and arr[0, 0] == 4 * 40 + 3 + 1


def test_tiles_that_do_not_line_up_are_refused(tmp_path):
    import pytest
    step = 1 / 1200
    a = _tile(tmp_path / "a.tif", -16.0, 28.5, step, np.ones((10, 10)))
    shifted = _tile(tmp_path / "b.tif", -16.0 + 10.4 * step, 28.5, step, np.ones((10, 10)))
    finer = _tile(tmp_path / "c.tif", -16.0 + 10 * step, 28.5, step / 2, np.ones((10, 10)))
    for other in (shifted, finer):
        with pytest.raises(ValueError, match="use place_tiles"):
            read_window([a, other], (-16.0, 28.5 - 5 * step, -16.0 + 15 * step, 28.5))


def test_a_reprojection_picks_the_pixel_that_is_really_there():
    """Copernicus is in EPSG:3035, a projection in metres for all of Europe, and the islands
    are at its far corner, where its straight lines are most bent on our grid. Compared with
    the position of each pixel worked out one by one."""
    from rasterio.transform import from_origin
    from rasterio.warp import transform as reproject_points

    from sensisat.grid import snap
    ours, shape = snap((-18.1, 27.62, -17.9, 27.70), PIXEL_DEG * 2)
    cols, rows = np.meshgrid(np.arange(shape[1]) + .5, np.arange(shape[0]) + .5)
    x, y = map(np.array, reproject_points("EPSG:4326", "EPSG:3035", (ours.c + cols * ours.a).ravel(),
                                          (ours.f + rows * ours.e).ravel()))
    source = from_origin(x.min() - 100, y.max() + 100, 20, 20)
    size = (int((y.max() - y.min()) / 20) + 12, int((x.max() - x.min()) / 20) + 12)
    values = np.random.default_rng(69).integers(1, 250, size).astype("uint8")
    got = resample_to(values, source, "EPSG:3035", ours, shape, "EPSG:4326", nodata=255)
    c, r = np.floor((x - source.c) / 20).astype(int), np.floor((source.f - y) / 20).astype(int)
    assert (got.ravel() != values[r, c]).mean() < 1e-4


def test_a_tile_outside_the_grid_or_in_another_projection_is_not_drawn(tmp_path, tiny_transform):
    import pytest
    far = _tile(tmp_path / "far.tif", 0.0, 0.0, PIXEL_DEG, np.full((4, 4), 1990))
    assert not place_tiles([far], tiny_transform, (5, 5)).any()
    with pytest.raises(ValueError, match="the grid in EPSG:3857"):
        place_tiles([far], tiny_transform, (5, 5), crs="EPSG:3857")
    with pytest.raises(ValueError, match="no tiles"):
        place_tiles([], tiny_transform, (5, 5))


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


def test_only_coordinates_in_degrees_are_geographic():
    from rasterio.crs import CRS

    assert is_geographic(CRS.from_epsg(4326))
    assert not is_geographic(CRS.from_epsg(3035)) and not is_geographic(None) and not is_geographic("EPSG:4326")


def test_a_raster_put_on_the_webs_map_keeps_its_values_and_its_place(tiny_transform):
    """Four quarters, each a year. Over 400 m the web's map is as good as even, so the middle
    stays in the middle, and between 1994 and 2006 there is no 2000."""
    from pyproj import Transformer

    years = np.full((40, 40), 1994, "int32")
    years[:, 20:] = 2006
    years[20:] += 1                                        # the southern half: 1995 and 2007
    to_web = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    west, north = to_web.transform(tiny_transform.c, tiny_transform.f)
    east, south = to_web.transform(tiny_transform.c + 40 * PIXEL_DEG, tiny_transform.f - 40 * PIXEL_DEG)
    out = to_web_mercator(years, tiny_transform, "EPSG:4326", (west, south, east, north), 80, 80)
    assert out.shape == (80, 80)
    assert [set(out[rows, columns].flat) for rows in (slice(1, 39), slice(41, 79))
            for columns in (slice(1, 39), slice(41, 79))] == [{1994}, {2006}, {1995}, {2007}]
    # Where the years meet, a method that blends them would make up others.
    assert set(out[1:79, 1:79].flat) == {1994, 2006, 1995, 2007}


def test_the_summary_of_a_file_gives_its_pixel_in_metres(tmp_path, tiny_transform):
    """9.98 m by 8.81 m at 28.1 N: a square of the same area has a side of 9.38 m."""
    told = describe(write_cog(tmp_path / "a.tif", np.ones((64, 64), "uint8"), tiny_transform, "EPSG:4326"))
    assert (told["pixel_m_approx"], told["crs"], told["width"], told["nodata"]) == (9.4, "EPSG:4326", 64, 0)
    assert told["bounds"][0] == -15.5 and told["bounds"][3] == 28.1
