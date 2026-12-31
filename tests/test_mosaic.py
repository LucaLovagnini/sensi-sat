"""The mosaic must not lose a pixel, invent one, or quietly resample.

A mosaic is exactly the kind of step whose failures are silent: an island written
in the wrong place still produces a valid COG, and an island blanked by its
neighbour's ocean still produces a map that looks plausible. So these tests assert
the two properties that cannot be eyeballed — every non-nodata pixel survives with
its value, and nothing lands off the shared grid.
"""

from __future__ import annotations

import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.transform import from_origin

from sensisat.grid import PIXEL_DEG
from sensisat.mosaic import DRAWING_TAG, archipelago_grid, band_totals, differences, mosaic

PX = 0.001


def _write(path, data, col_off, row_off, *, nodata=0, px=PX):
    """A small island COG placed at an integer offset on a shared grid."""
    arr = data if data.ndim == 3 else data[np.newaxis, ...]
    transform = Affine(px, 0, 10.0 + col_off * px, 0, -px, 50.0 - row_off * px)
    with rasterio.open(path, "w", driver="GTiff", height=arr.shape[1],
                       width=arr.shape[2], count=arr.shape[0], dtype=arr.dtype.name,
                       crs="EPSG:4326", transform=transform, nodata=nodata,
                       tiled=True, blockxsize=16, blockysize=16) as dst:
        dst.write(arr)
    return path


def test_grid_offsets_are_whole_pixels():
    t = [Affine(PX, 0, 10.0, 0, -PX, 50.0), Affine(PX, 0, 10.0 + 5 * PX, 0, -PX, 50.0 - 3 * PX)]
    transform, (h, w), offsets = archipelago_grid(t, [(4, 4), (4, 4)])
    assert offsets == [(0, 0), (5, 3)]
    assert (h, w) == (7, 9)
    assert transform.c == pytest.approx(10.0)


def test_a_half_pixel_slip_is_refused():
    """The failure that no other check can see. Resampling a categorical layer
    invents years nothing was built in, so this must fail loudly."""
    t = [Affine(PX, 0, 10.0, 0, -PX, 50.0), Affine(PX, 0, 10.0 + 2.5 * PX, 0, -PX, 50.0)]
    with pytest.raises(ValueError, match="not on the shared grid"):
        archipelago_grid(t, [(4, 4), (4, 4)])


def test_no_pixel_is_gained_or_lost(tmp_path):
    rng = np.random.default_rng(0)
    a = rng.integers(0, 5, (8, 8), dtype=np.uint8)
    b = rng.integers(0, 5, (8, 8), dtype=np.uint8)
    _write(tmp_path / "a.tif", a, 0, 0)
    _write(tmp_path / "b.tif", b, 20, 12)

    out = mosaic([tmp_path / "a.tif", tmp_path / "b.tif"], tmp_path / "all.tif",
                 blocksize=16, resampling=Resampling.mode)

    with rasterio.open(out) as src:
        got = src.read(1)
    assert int((got > 0).sum()) == int((a > 0).sum()) + int((b > 0).sum())
    assert np.array_equal(got[0:8, 0:8], a)
    assert np.array_equal(got[12:20, 20:28], b)


def test_an_island_inside_another_s_bbox_is_not_blanked(tmp_path):
    """La Graciosa sits inside Lanzarote's bounding box. If the later file's ocean
    overwrote the earlier file's land, La Graciosa would vanish and every total
    would still look reasonable."""
    big = np.zeros((10, 10), dtype=np.uint8)
    big[0, 0] = 7                      # Lanzarote's only land, far from the overlap
    small = np.zeros((2, 2), dtype=np.uint8)
    small[1, 1] = 9                    # La Graciosa, inside the big box
    _write(tmp_path / "big.tif", big, 0, 0)
    _write(tmp_path / "small.tif", small, 4, 4)

    # written small-first, so the big file's nodata passes over it afterwards
    out = mosaic([tmp_path / "small.tif", tmp_path / "big.tif"], tmp_path / "all.tif",
                 blocksize=16, resampling=Resampling.mode)
    with rasterio.open(out) as src:
        got = src.read(1)
    assert got[5, 5] == 9, "the smaller island was overwritten by its neighbour's ocean"
    assert got[0, 0] == 7


def test_multiband_islands_keep_their_bands(tmp_path):
    """settlement-era-a carries a provenance band; density-trend
    carries ten epochs. Dropping one would be invisible in a single-band check."""
    a = np.stack([np.full((6, 6), 3, np.uint8), np.full((6, 6), 1, np.uint8)])
    _write(tmp_path / "a.tif", a, 0, 0)
    out = mosaic([tmp_path / "a.tif"], tmp_path / "all.tif",
                 blocksize=16, resampling=Resampling.mode)
    with rasterio.open(out) as src:
        assert src.count == 2
        assert np.array_equal(src.read(2)[0:6, 0:6], a[1])


def test_float_noise_is_tolerated_but_a_real_slip_is_not():
    """GHSL's 1/1200-degree grid is not exactly representable in binary, so a real
    1704-pixel offset measures 1704.000007. Refusing that would block a layer that
    is perfectly aligned; accepting a half-pixel slip would silently resample it."""
    base = Affine(PX, 0, 10.0, 0, -PX, 50.0)
    noise = Affine(PX, 0, 10.0 + (5 + 1e-5) * PX, 0, -PX, 50.0)
    _, _, offsets = archipelago_grid([base, noise], [(4, 4), (4, 4)])
    assert offsets[1] == (5, 0)

    slip = Affine(PX, 0, 10.0 + 5.5 * PX, 0, -PX, 50.0)
    with pytest.raises(ValueError, match="not on the shared grid"):
        archipelago_grid([base, slip], [(4, 4), (4, 4)])


def _mixed(fill_row: int) -> np.ndarray:
    """Two bands where band 1 is 0 beside a non-zero band 2: the arrangement that
    issue #32 turned into phantom 1s, and that no earlier fixture contained."""
    a = np.zeros((2, 8, 8), np.uint8)
    a[1, fill_row:, :] = 1
    a[0, fill_row:fill_row + 1, :2] = 2
    return a


def test_a_zero_beside_a_non_zero_band_survives_the_mosaic(tmp_path):
    a, b = _mixed(2), _mixed(5)
    _write(tmp_path / "a.tif", a, 0, 0)
    _write(tmp_path / "b.tif", b, 20, 12)
    paths = [tmp_path / "a.tif", tmp_path / "b.tif"]
    out = mosaic(paths, tmp_path / "all.tif", blocksize=16, resampling=Resampling.mode)
    with rasterio.open(out) as src:
        got = src.read()
        assert src.nodata == 0
    assert np.array_equal(got[:, 0:8, 0:8], a)
    assert np.array_equal(got[:, 12:20, 20:28], b)
    assert differences(out, paths, rows=5) == 0, "strips must tile the mosaic exactly"


def test_differences_counts_every_value_the_mosaic_does_not_hold(tmp_path):
    """The read-back gate is only worth having if it fails. A mosaic compared with
    island files it was not made from must report exactly the values that differ."""
    a = _mixed(2)
    _write(tmp_path / "a.tif", a, 0, 0)
    out = mosaic([tmp_path / "a.tif"], tmp_path / "all.tif", blocksize=16,
                 resampling=Resampling.mode)
    changed = a.copy()
    changed[0, 7, 7] = 9            # one value in band 1
    changed[1, 0, 0] = 1            # one in band 2
    _write(tmp_path / "a.tif", changed, 0, 0)
    assert differences(out, [tmp_path / "a.tif"]) == 2


def test_islands_without_nodata_give_a_mosaic_without_nodata(tmp_path):
    """The density layers declare no nodata, because their 0 is a measurement
    (issue #18). A mosaic that quietly declared 0 again would bring back the
    inflated zoomed-out view on the very file the viewer reads."""
    a = np.zeros((8, 8), np.uint16)
    a[2:4, 2:4] = 5000
    _write(tmp_path / "a.tif", a, 0, 0, nodata=None)
    out = mosaic([tmp_path / "a.tif"], tmp_path / "all.tif", blocksize=16,
                 resampling=Resampling.average)
    with rasterio.open(out) as src:
        assert src.nodata is None
        assert np.array_equal(src.read(1), a)


def test_islands_that_disagree_on_nodata_are_refused(tmp_path):
    _write(tmp_path / "a.tif", np.ones((4, 4), np.uint8), 0, 0, nodata=0)
    _write(tmp_path / "b.tif", np.ones((4, 4), np.uint8), 8, 0, nodata=None)
    with pytest.raises(ValueError, match="nodata"):
        mosaic([tmp_path / "a.tif", tmp_path / "b.tif"], tmp_path / "all.tif",
               blocksize=16, resampling=Resampling.mode)


def test_band_totals_match_the_in_memory_area_functions(tmp_path):
    """The statistics gate compares the mosaic with figures `raster.area_km2` and
    `raster.weighted_km2` computed in memory. Measured strip by strip on the file,
    with strips that do not divide the height, the same pixels must give the same
    km2, or the gate would compare two different rulers."""
    from sensisat.raster import area_km2, weighted_km2

    rng = np.random.default_rng(7)
    a = rng.integers(0, 4, (2, 23, 17)).astype(np.uint8)
    path = _write(tmp_path / "a.tif", a, 3, 5)
    with rasterio.open(path) as src:
        transform = src.transform

    totals = band_totals(path, classes=(1, 2), rows=4)
    for band, t in zip(a, totals, strict=True):
        assert t["nonzero_km2"] == pytest.approx(area_km2(band > 0, transform), rel=1e-12)
        assert t["percent_km2"] == pytest.approx(weighted_km2(band / 100.0, transform), rel=1e-12)
        assert t["sum"] == band.sum()
        for c in (1, 2):
            assert t["class_km2"][c] == pytest.approx(area_km2(band == c, transform), rel=1e-12)


def test_the_published_file_says_it_covers_every_island(tmp_path):
    """Issue #77. The labels of the first island file were copied, so all seven published
    files said "El Hierro", and a survey year of one island would have stood for all."""
    from sensisat import qa
    from sensisat.raster import write_cog

    common = {"sensisat_layer": "x", "sensisat_measure": "extent", "sensisat_encoding": "binary",
              "sensisat_source_release": "R1", DRAWING_TAG: "some way"}
    paths = []
    for i, (island, year) in enumerate((("Tenerife", 2021), ("El Hierro", 2022))):
        paths.append(write_cog(tmp_path / f"{i}.tif", np.full((16, 16), 1, "uint8"),
                               from_origin(-18 + i * 20 * PIXEL_DEG, 28, PIXEL_DEG, PIXEL_DEG), "EPSG:4326",
                               tags={**common, "sensisat_island": island, "sensisat_greenhouse_survey_year": year}))
    out = mosaic(paths, tmp_path / "all.tif", blocksize=256)
    with rasterio.open(out) as src:
        said = {k: v for k, v in src.tags().items() if k.startswith("sensisat_")}
    assert said == {"sensisat_layer": "x", "sensisat_measure": "extent", "sensisat_encoding": "binary",
                    "sensisat_source_release": "R1", "sensisat_islands": "El Hierro, Tenerife"}

    islands = ["Tenerife", "El Hierro"]
    assert qa.mosaic_labels(out, "x", "extent", "binary", islands).passed
    # The check reads the file itself, and refuses each thing that was wrong in the published ones.
    other_measure = qa.mosaic_labels(out, "x", "surface", "binary", islands)
    assert not other_measure.passed and "sensisat_measure" in other_measure.detail
    one_missing = qa.mosaic_labels(out, "x", "extent", "binary", [*islands, "La Palma"])
    assert not one_missing.passed and "sensisat_islands" in one_missing.detail
    one_island = qa.mosaic_labels(paths[0], "x", "extent", "binary", islands)
    assert not one_island.passed and "sensisat_island is 'Tenerife'" in one_island.detail


def test_a_partial_rebuild_that_mixes_nodata_fails_a_gate_instead_of_crashing(
        tmp_path, monkeypatch):
    """Rebuild one island of a density layer and the others still declare nodata 0
    from before issue #18. The mosaic refuses to join them, and must say so as a
    failed gate: by then the statistics are rewritten, and a traceback would skip
    the catalogue, the documents and the removal of the stale index (CLAUDE.md #20)."""
    import sys

    from sensisat.config import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    import build

    folder = tmp_path / "density-current"
    folder.mkdir()
    for name, col, nodata in (("el-hierro.tif", 0, None), ("la-gomera.tif", 8, 0)):
        path = _write(folder / name, np.full((4, 4), 7, np.uint8), col, 0, nodata=nodata, px=PIXEL_DEG)
        with rasterio.open(path, "r+") as dst:
            dst.update_tags(**{DRAWING_TAG: build.layers.LAYERS["density-current"].drawing})
    monkeypatch.setattr(build, "PROCESSED", tmp_path)

    written, gates = build.write_mosaics([{"layer": "density-current"}], {})
    assert written == []
    assert len(gates) == 1 and not gates[0].passed and not gates[0].skipped
    assert "rebuild every island" in gates[0].detail


# ---------------------------------------------------------------------------
# Files that do not belong together
# ---------------------------------------------------------------------------

def test_islands_with_other_pixels_or_bands_are_not_joined(tmp_path):
    ones = np.ones((4, 4), "uint8")
    a = _write(tmp_path / "a.tif", ones, 0, 0)
    for name, other, why in (
            ("finer", _write(tmp_path / "b.tif", ones, 8, 0, px=PX / 2), "differ in pixel size"),
            ("two bands", _write(tmp_path / "c.tif", np.stack([ones, ones]), 8, 0), "band count or dtype"),
            ("wider numbers", _write(tmp_path / "d.tif", ones.astype("uint16"), 8, 0), "band count or dtype")):
        with pytest.raises(ValueError, match=why):
            mosaic([a, other], tmp_path / f"{name}.tif", resampling=Resampling.mode, blocksize=16)


def test_the_sea_between_islands_must_mean_nothing(tmp_path):
    """Where no island is, the file holds 0. With another number for "nothing" the sea would
    be full of zeros that mean something."""
    paths = [_write(tmp_path / f"{i}.tif", np.ones((4, 4), "uint8"), 8 * i, 0, nodata=255) for i in range(2)]
    with pytest.raises(ValueError, match="assumes nodata 0 or none; islands declare 255"):
        mosaic(paths, tmp_path / "all.tif", resampling=Resampling.mode, blocksize=16)


def test_a_joined_file_that_is_not_of_these_islands_is_an_error_and_not_a_count(tmp_path):
    ones = np.ones((4, 4), "uint8")
    islands = [_write(tmp_path / "a.tif", ones, 0, 0), _write(tmp_path / "b.tif", ones, 8, 0)]
    joined = {name: _write(tmp_path / f"{name}.tif", np.zeros(shape, "uint8"), column, 0, nodata=nodata)
              for name, shape, column, nodata in (("smaller", (4, 8), 0, 0), ("moved", (4, 12), 1, 0),
                                                  ("no nodata", (4, 12), 0, None))}
    for name, why in (("smaller", "mosaic is 1x4x8 uint8, islands make 1x4x12"),
                      ("moved", "not on the islands' grid"), ("no nodata", "declares nodata None, islands 0")):
        with pytest.raises(ValueError, match=why):
            differences(joined[name], islands)
    assert differences(_write(tmp_path / "right.tif", np.zeros((4, 12), "uint8"), 0, 0), islands) == 32
