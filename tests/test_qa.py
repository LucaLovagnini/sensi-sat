"""The gates: each one must fire on the failure it was written for, and not otherwise."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import box

from sensisat import encoding as enc
from sensisat import qa


def test_totals_gate_accepts_a_definitional_difference():
    """The cadastre is a fifth of CORINE's artificial surfaces. That is not a bug."""
    assert qa.totals_in_band("buildings-dated", "Gran Canaria", 34.1).passed


def test_totals_gate_rejects_a_dynamic_world_sized_inflation():
    """Dynamic World reported 308 km2 for Gran Canaria — twice CORINE's total."""
    gate = qa.totals_in_band("settlement-era-b", "Gran Canaria", 307.8)
    assert not gate.passed
    assert gate.value > 2


def test_totals_gate_skips_islands_too_small_to_police():
    gate = qa.totals_in_band("density-current", "La Graciosa", 0.5)
    assert gate.passed and "too small" in gate.expected


def test_growth_only_gate_catches_an_impossible_year(tiny_transform):
    sane = enc.encode_year(np.array([[1985, 2015], [0, 2000]]))
    assert qa.growth_only("x", "Tenerife", sane).passed

    broken = np.array([[250, 0], [0, 0]], dtype="uint8")   # 250 + 1899 = 2149
    assert not qa.growth_only("x", "Tenerife", broken).passed


def test_growth_only_gate_ignores_the_undated_code(tiny_transform):
    """255 is 'built, year unknown', not the year 2154."""
    arr = np.array([[enc.UNDATED, 116], [0, 0]], dtype="uint8")
    gate = qa.growth_only("x", "Tenerife", arr)
    assert gate.passed and gate.value == 2015


def test_loss_rate_gate_accepts_measured_reality():
    """M0 measured 0.052 %/yr over 2018-2021 from a purpose-built change layer."""
    assert qa.loss_rate("loss-events", "Tenerife", 0.03, 100.0, 3).passed


def test_loss_rate_gate_rejects_a_method_change():
    """Copernicus's own status layers imply 30 km2 'lost' between releases."""
    gate = qa.loss_rate("loss-events", "Tenerife", 30.0, 215.0, 3)
    assert not gate.passed


def test_loss_rate_gate_whitelists_the_eruption():
    """Tajogaite really did bury Todoque; the loss layer exists to show it."""
    assert qa.loss_rate("loss-events", "La Palma", 30.0, 215.0, 3).passed


def test_agreement_gate_uses_iou_not_plain_agreement():
    """95 % of pixels are 'neither built', so plain agreement would pass anything."""
    ours = np.zeros((100, 100), bool)
    ours[0:10, 0:10] = True
    theirs = np.zeros((100, 100), bool)
    theirs[50:60, 50:60] = True
    assert (ours == theirs).mean() > 0.95      # plain agreement would say 98 %
    assert not qa.agreement("x", "Tenerife", ours, theirs).passed
    assert qa.agreement("x", "Tenerife", ours, ours).passed


def test_grid_alignment_gate_catches_a_slip():
    from rasterio.transform import Affine

    from sensisat.grid import for_island

    transform, shape = for_island("La Gomera")
    good = qa.grid_alignment("La Gomera", {"a": (transform, shape), "b": (transform, shape)})
    assert all(g.passed for g in good)

    slipped = transform * Affine.translation(0.5, 0)
    bad = qa.grid_alignment("La Gomera", {"a": (transform, shape), "b": (slipped, shape)})
    assert not any(g.passed for g in bad)


def test_a_finer_layer_is_held_to_the_shared_grid_too():
    """`grid_alignment` compares layers with identical pixels, so the 5 m building layer
    would have left it unnoticed: a skipped check is not a passed one (CLAUDE.md #11)."""
    from rasterio.transform import Affine

    from sensisat.grid import PIXEL_DEG, for_island, split

    coarse = for_island("El Hierro")
    transform, shape = split(*coarse, 2)
    gate = qa.grid_nesting("buildings-dated", "El Hierro", (transform, shape), coarse, 2)
    assert gate.passed and not gate.skipped and gate.gate == "grid-alignment"

    for wrong in ((transform * Affine.translation(1, 0), shape),        # one small pixel east
                  (transform * Affine.translation(0.5, 0), shape),
                  (transform, (shape[0], shape[1] - 2)),
                  for_island("El Hierro", PIXEL_DEG / 2),
                  coarse):
        assert not qa.grid_nesting("buildings-dated", "El Hierro", wrong, coarse, 2).passed


def test_a_skipped_gate_is_not_counted_as_a_pass():
    """A check that did not run must not inflate the score.

    The build once reported "217/217 gates passed" when 49 of those had never run —
    28 of them the lava control, which is on Lanzarote and can say nothing about
    the other seven islands. That claims more assurance than the build has.
    """
    ran = qa.totals_in_band("buildings-dated", "Gran Canaria", 34.1)
    # La Graciosa's only protected area includes its village, so it has no control.
    did_not = qa.negative_control("x", "La Graciosa", np.zeros((4, 4), bool), None)

    assert not ran.skipped
    assert did_not.skipped and did_not.passed      # passed, but only vacuously

    passed, measured, skipped = qa.summarise([ran, did_not])
    assert (passed, measured, skipped) == (1, 1, 1)
    assert "SKIP" in str(did_not)


@pytest.fixture
def lanzarote_has_a_control(monkeypatch):
    """Lanzarote has a protected area to use as a control, without loading the real one.

    The gate asks two questions in turn: `zones.has_negative_control` (does this
    island have a control?) and then `zones.negative_control_for` (load it). Both
    go through `zones.control_areas_for`, which on a clean checkout downloads the
    island outlines from Nominatim (OpenStreetMap's place-name search) and a 10 MB
    protected-areas archive from the Canary government. These tests used to replace
    only the second question, so the first one downloaded on every fresh clone.
    Replacing what both go through answers the first offline; each test then
    decides what loading the control does.
    """
    import sensisat.zones as zones

    area = gpd.GeoDataFrame({"name": ["Lanzarote"]}, geometry=[box(-13.80, 28.95, -13.70, 29.05)],
                            crs="EPSG:4326")
    monkeypatch.setattr(zones, "control_areas_for", lambda island: ("1 protected area (tier 1)", area))
    return zones


def test_an_unavailable_negative_control_fails_rather_than_skipping(lanzarote_has_a_control, monkeypatch):
    """The distinction that matters: 'does not apply' vs 'could not be checked'.

    La Graciosa has no qualifying protected area — that is a skip. But an island that
    HAS a control whose polygon cannot be loaded is a failure, because this is the
    only gate that catches settlement hallucinated onto empty ground, and it once
    went silently missing on the one island it then applied to.

    Here the protected area exists, and the step that turns it into a control
    fails: fetching the roads and buildings to cut out of it, from the Overpass
    service (OpenStreetMap's query server).
    """
    zones = lanzarote_has_a_control

    def overpass_unreachable(polygon, **kwargs):
        raise ConnectionError("Overpass did not answer")

    monkeypatch.setattr(zones, "infrastructure_in", overpass_unreachable)
    gate = qa.negative_control("x", "Lanzarote", np.zeros((4, 4), bool), None)

    assert not gate.passed
    assert not gate.skipped
    # The failure must be THIS one, reported: not some other error on the way.
    assert "Overpass did not answer" in str(gate)


def test_only_categories_that_forbid_settlement_can_be_controls():
    """The protection category decides this, and the tiers are not interchangeable.

    A Parque Rural or Paisaje Protegido explicitly includes inhabited land, so a
    product finding buildings inside one is RIGHT. Using it as a control would turn
    correct detections into reported errors.
    """
    from sensisat import zones

    forbidden = {"Parque Natural", "Paisaje Protegido", "Parque Rural"}
    assert not (set(zones.ENP_TIER1) & forbidden)
    assert not (set(zones.ENP_TIER2) & forbidden)


def test_la_graciosa_is_the_one_island_without_a_control():
    """Recorded so that closing the gap, or losing a control, is a deliberate act.

    Its only protected area is the Chinijo Parque Natural, which covers nearly the
    whole island including Caleta de Sebo. Cleaning it would mean trusting OSM to
    know where the village is, and OSM holds 299 of the island's 539 cadastral
    buildings.
    """
    from sensisat import zones

    assert "La Graciosa" in zones.NO_CONTROL
    assert not zones.has_negative_control("La Graciosa")


def test_a_layer_without_a_classifier_is_not_tested_against_a_control():
    """Farming is legal inside protected areas, and a crop survey cannot hallucinate."""
    from sensisat.layers import LAYERS

    assert LAYERS["covered-agriculture"].commission_risk is False
    assert LAYERS["settlement-era-b"].commission_risk is True


def test_a_control_that_lands_on_no_pixel_fails_rather_than_passing(lanzarote_has_a_control, monkeypatch):
    """0 km2 checked is not a clean control. A polygon outside the grid (or moved
    off it by a CRS mismatch) once gave share 0.0, which passed."""
    from affine import Affine

    zones = lanzarote_has_a_control
    far_away = gpd.GeoDataFrame({"name": ["elsewhere"]}, geometry=[box(10, 50, 10.1, 50.1)],
                                crs="EPSG:4326")
    monkeypatch.setattr(zones, "negative_control_for", lambda island: ("a control off the grid", far_away))
    gate = qa.negative_control("x", "Lanzarote", np.zeros((4, 4), bool),
                               Affine(0.0001, 0, -13.8, 0, -0.0001, 29.0))

    assert not gate.passed
    assert not gate.skipped
    assert "0 km2 of the control on the grid" in str(gate)


def test_readback_passes_only_a_file_that_holds_its_array(tmp_path, tiny_transform):
    """Issue #32: every other gate measures the array in memory, so a writer that
    changes values on the way to disk passed them all. This one reopens the file."""
    from sensisat.raster import write_cog

    arr = np.zeros((2, 256, 256), "uint8")
    arr[0, :50, :50] = 2
    arr[1, :100, :100] = 1
    path = write_cog(tmp_path / "x.tif", arr, tiny_transform, "EPSG:4326", nodata=0)

    gate = qa.readback(path, arr, "loss-events", "El Hierro", nodata=0)
    assert gate.passed and gate.value == 0 and not gate.skipped

    changed = arr.copy()
    changed[0, 60:62, 60:62] = 1          # what the bump did: four 0s that read back as 1
    gate = qa.readback(path, changed, "loss-events", "El Hierro", nodata=0)
    assert not gate.passed and gate.value == 4

    gate = qa.readback(path, arr, "density-current", "El Hierro", nodata=None)
    assert not gate.passed and "nodata" in gate.detail, \
        "a file declaring the wrong nodata must fail: it decides how overviews average"


def test_readback_of_a_missing_file_fails_rather_than_skipping(tmp_path):
    """CLAUDE.md #11. A check that could not read the file has checked nothing."""
    gate = qa.readback(tmp_path / "absent.tif", np.zeros((4, 4), "uint8"), "x", "Tenerife",
                       nodata=0)
    assert not gate.passed and not gate.skipped
    gate = qa.mosaic_readback(tmp_path / "absent.tif", [tmp_path / "also-absent.tif"], "x")
    assert not gate.passed and not gate.skipped


# --- the map against its own statistics (issue #32, the part the read-backs miss) ---

def _island_file(path, data, transform, **tags):
    """A plain island GeoTIFF, written directly rather than through `write_cog`, so
    a test can put in it exactly what an older writer left on disk."""
    import rasterio

    arr = data if data.ndim == 3 else data[np.newaxis, ...]
    with rasterio.open(path, "w", driver="GTiff", height=arr.shape[1], width=arr.shape[2],
                       count=arr.shape[0], dtype=arr.dtype.name, crs="EPSG:4326",
                       transform=transform, nodata=0, tiled=True,
                       blockxsize=16, blockysize=16) as dst:
        dst.write(arr)
        dst.update_tags(**tags)
    return path


def _two_islands(tmp_path, arrays, files=None):
    """Two islands on one grid, mosaicked. `files` overrides what goes on disk."""
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin

    from sensisat.grid import PIXEL_DEG
    from sensisat.mosaic import mosaic

    transforms = [from_origin(-15.5, 28.1, PIXEL_DEG, PIXEL_DEG),
                  from_origin(-15.5 + 40 * PIXEL_DEG, 28.1 - 24 * PIXEL_DEG, PIXEL_DEG, PIXEL_DEG)]
    paths = [_island_file(tmp_path / f"{i}.tif", (files or arrays)[i], t)
             for i, t in enumerate(transforms)]
    out = mosaic(paths, tmp_path / "archipelago.tif", blocksize=16, resampling=Resampling.mode)
    return out, transforms


def _loss_like(seed):
    """Two periods of change classes, with band 1 at 0 beside a non-zero band 2."""
    rng = np.random.default_rng(seed)
    a = np.zeros((2, 32, 32), np.uint8)
    a[0, 4:10, 4:10] = rng.choice([1, 2, 10], (6, 6))
    a[1, 4:28, 4:28] = 10
    a[1, 20:24, 20:24] = 1
    return a


def _loss_statistics(arrays, transforms):
    """What `layers._loss_events` and `build.write_statistics` record per island."""
    from sensisat.raster import area_km2

    periods = ["2018-2021", "2021-2024"]
    return {f"island {i}": {
        "headline_km2": round(area_km2(a[0] > 0, t), 3),
        "properties": {"periods": periods, "change_km2": {
            p: {"new_cover_km2": round(area_km2(a[b] == 1, t), 4),
                "loss_of_cover_km2": round(area_km2(a[b] == 2, t), 4)}
            for b, p in enumerate(periods)}},
    } for i, (a, t) in enumerate(zip(arrays, transforms, strict=True))}


def test_a_map_holding_its_statistics_passes(tmp_path):
    arrays = [_loss_like(1), _loss_like(2)]
    out, transforms = _two_islands(tmp_path, arrays)
    gate = qa.mosaic_statistics(out, "loss-events", "epoch first built",
                                _loss_statistics(arrays, transforms))
    assert gate.passed and not gate.skipped, gate.detail
    assert "5 figures" in gate.expected


def test_an_island_file_with_phantom_new_cover_fails(tmp_path):
    """The case `readback` and `mosaic_readback` cannot see. An island file left on
    disk by the old writer holds a 1 ("new cover") wherever band 1 was 0 beside a
    non-zero band 2, the mosaic copies it faithfully, and both read-backs pass. The
    statistics were computed from the array, so they were always right: comparing
    the map with them is what fails."""
    arrays = [_loss_like(1), _loss_like(2)]
    stale = arrays[0].copy()
    stale[0] = np.where((stale[0] == 0) & (stale[1] != 0), 1, stale[0])
    out, transforms = _two_islands(tmp_path, arrays, files=[stale, arrays[1]])
    gate = qa.mosaic_statistics(out, "loss-events", "epoch first built",
                                _loss_statistics(arrays, transforms))
    assert not gate.passed and not gate.skipped
    assert "2018-2021 new_cover_km2" in gate.detail and "headline" in gate.detail
    assert "2021-2024" not in gate.detail, "the untouched period must still agree"


@pytest.mark.parametrize("old", [(0, 1), (1,)], ids=["every island", "one island"])
@pytest.mark.parametrize("layer, encoding, series", [
    ("settlement-era-a", "year first built", "extent_by_year"),
    ("settlement-era-b", "epoch first built", "extent_by_epoch")])
def test_old_years_under_the_new_name_fail(tmp_path, layer, encoding, series, old):
    """Old island files on disk, new statistics from a merge, and `build.py --catalog-only`:
    the old years were published under the new file's name with every check green, because
    the places and the total area had not changed (issue #69)."""
    from sensisat import layers
    from sensisat.raster import area_km2

    rng, dated = np.random.default_rng(69), encoding == "year first built"
    values = [86, 90, 101, 116, enc.UNDATED] if dated else [1, 2, 7, 20]
    new = [np.where(rng.random((1, 200, 200)) < .5, rng.choice(np.array(values, "uint8"), (1, 200, 200)), 0)
           .astype("uint8") for _ in range(2)]
    # The same places, with the values of the row above where there is one.
    moved = [np.where((a > 0) & (np.roll(a, 1, 1) > 0), np.roll(a, 1, 1), a) for a in new]
    assert all(((a > 0) == (b > 0)).all() for a, b in zip(new, moved, strict=True))

    from rasterio.enums import Resampling
    from rasterio.transform import from_origin

    from sensisat.grid import PIXEL_DEG
    from sensisat.mosaic import mosaic
    at = [from_origin(-15.5 + i * 250 * PIXEL_DEG, 28.1, PIXEL_DEG, PIXEL_DEG) for i in (0, 1)]
    statistics = {f"island {i}": {"headline_km2": round(area_km2(a[0] > 0, t), 3), "properties": {
        series: {str(k): v for k, v in (layers.extent_by_year(a[0], t) if dated
                                        else layers.extent_by_epoch(a[0], t, 20)).items()}}}
        for i, (a, t) in enumerate(zip(new, at, strict=True))}

    def joined(name, arrays):
        (tmp_path / name).mkdir()
        paths = [_island_file(tmp_path / name / f"{i}.tif", a, t) for i, (a, t) in enumerate(zip(arrays, at, strict=True))]
        out = mosaic(paths, tmp_path / name / "archipelago-aligned.tif", blocksize=256, resampling=Resampling.mode)
        return qa.mosaic_statistics(out, layer, encoding, statistics)
    bad = joined("old", [moved[i] if i in old else a for i, a in enumerate(new)])
    assert not bad.passed, "the old years were accepted"
    assert "built by" in bad.detail and "headline" not in bad.detail
    good = joined("new", new)
    assert good.passed, good.detail
    assert f"{32 if dated else 21} figures" in good.expected       # the headline and every date


def test_an_amount_layer_is_checked_epoch_by_epoch(tmp_path):
    """density-trend: square metres built per cell, one band per epoch. The headline
    is the latest epoch only, so a wrong earlier epoch must fail on its own figure."""
    epochs = [1975, 1990, 2020]
    arrays = []
    for seed in (3, 4):
        a = np.zeros((3, 32, 32), np.uint16)
        a[:, 8:16, 8:16] = np.random.default_rng(seed).integers(100, 900, (8, 8))
        a[2, 8:24, 8:24] += 500
        arrays.append(a)

    def statistics(arrs):
        return {f"island {i}": {
            "headline_km2": round(float(a[-1].sum()) / 1e6, 3),
            "properties": {"epochs": epochs, "surface_km2": {
                str(e): round(float(a[b].sum()) / 1e6, 3) for b, e in enumerate(epochs)}},
        } for i, a in enumerate(arrs)}

    out, _ = _two_islands(tmp_path, arrays)
    gate = qa.mosaic_statistics(out, "density-trend", "amount", statistics(arrays))
    assert gate.passed, gate.detail
    assert "4 figures" in gate.expected

    wrong = arrays[1].copy()
    wrong[0, 30, 30] = 5000                   # 5,000 m2 in 1975 that the statistics lack
    again = tmp_path / "again"
    again.mkdir()
    out, _ = _two_islands(again, arrays, files=[arrays[0], wrong])
    gate = qa.mosaic_statistics(out, "density-trend", "amount", statistics(arrays))
    assert not gate.passed and "1975 surface" in gate.detail
    assert "headline" not in gate.detail


def test_a_percentage_layer_is_measured_as_area_sealed(tmp_path):
    """density-current: a 40 % sealed pixel is 0.4 of a pixel's ground area."""
    from sensisat.raster import weighted_km2

    arrays = [np.zeros((32, 32), np.uint8) for _ in range(2)]
    arrays[0][2:12, 2:12] = 40
    arrays[1][5:9, :] = 95
    out, transforms = _two_islands(tmp_path, arrays)
    stats = {f"island {i}": {"headline_km2": round(weighted_km2(a / 100.0, t), 3), "properties": {}}
             for i, (a, t) in enumerate(zip(arrays, transforms, strict=True))}
    assert qa.mosaic_statistics(out, "density-current", "percent", stats).passed
    stats["island 0"]["headline_km2"] += 0.01
    assert not qa.mosaic_statistics(out, "density-current", "percent", stats).passed


def test_a_map_with_no_statistics_or_no_file_fails_rather_than_skipping(tmp_path):
    """CLAUDE.md #11. A comparison that could not be made has compared nothing."""
    out, _ = _two_islands(tmp_path, [_loss_like(1), _loss_like(2)])
    gate = qa.mosaic_statistics(out, "loss-events", "epoch first built", {})
    assert not gate.passed and not gate.skipped
    gate = qa.mosaic_statistics(tmp_path / "absent.tif", "loss-events", "epoch first built",
                                {"x": {"headline_km2": 1.0, "properties": {}}})
    assert not gate.passed and not gate.skipped


def test_the_two_settlement_layers_must_stand_on_the_same_places(tmp_path, tiny_transform):
    """The layer to 2015 is drawn on the first map of the later one. Rebuilding only the later
    one would leave the first on places that no longer match, and nothing else would say so."""
    later = np.zeros((1, 32, 32), "uint8")
    later[0, 4:20, 4:20], later[0, 4:8, 4:8] = 1, 7                   # 7: built after 2016
    years = np.zeros((2, 32, 32), "uint8")
    years[:, later[0] == 1] = 90
    b = _island_file(tmp_path / "b.tif", later, tiny_transform)
    good = qa.same_places(_island_file(tmp_path / "a.tif", years, tiny_transform), b, rows=5)
    assert good.passed and good.value == 0
    years[0, 30, 30] = 255
    bad = qa.same_places(_island_file(tmp_path / "bad.tif", years, tiny_transform), b, rows=5)
    assert not bad.passed and bad.value == 1 and "--layer settlement-era-a --no-seam" in bad.detail
    moved = _island_file(tmp_path / "moved.tif", years, tiny_transform * tiny_transform.translation(1, 0))
    assert "not on the same grid" in qa.same_places(moved, b).detail
    assert not qa.same_places(tmp_path / "absent.tif", b).passed


def test_an_island_file_drawn_the_old_way_is_not_joined(tmp_path, tiny_transform):
    """Same bands, same grid, same places: only the years were old (issue #69). With their own
    old statistics beside them nothing else could tell until the site was assembled."""
    from sensisat.layers import LAYERS
    from sensisat.mosaic import DRAWING_TAG

    spec, years = LAYERS["settlement-era-a"], np.zeros((2, 32, 32), "uint8")
    old = _island_file(tmp_path / "old.tif", years, tiny_transform)
    assert "does not say how it was drawn" in qa.fits_layer(old, spec)
    new = _island_file(tmp_path / "new.tif", years, tiny_transform, **{DRAWING_TAG: spec.drawing})
    assert qa.fits_layer(new, spec) is None
    other = _island_file(tmp_path / "other.tif", years, tiny_transform, **{DRAWING_TAG: "some other way"})
    assert "drawn in another way (some other way)" in qa.fits_layer(other, spec)
    crops = _island_file(tmp_path / "crops.tif", years[:1], tiny_transform)
    assert qa.fits_layer(crops, LAYERS["covered-agriculture"]) is None, "a layer that names no drawing needs no mark"


def test_every_layer_whose_squares_changed_in_december_2026_refuses_its_old_files(tmp_path, tiny_transform):
    """The five layers of the data update kept their bands, their pixels or both, so only the mark
    tells the files of the build before from the new ones (issues #58 and #69)."""
    import numpy as np

    from sensisat.layers import LAYERS
    from sensisat.mosaic import DRAWING_TAG
    marks = {"settlement-era-a": "each WSF Evolution tile in its own place"}       # what the old files say
    for name in ("settlement-era-a", "settlement-era-b", "density-current", "density-trend", "loss-events"):
        spec = LAYERS[name]
        transform = tiny_transform * tiny_transform.scale(spec.pixel_deg / tiny_transform.a)
        zeros = np.zeros((spec.bands, 32, 32), "uint8")
        old = {DRAWING_TAG: marks[name]} if name in marks else {}
        said = qa.fits_layer(_island_file(tmp_path / f"{name}-old.tif", zeros, transform, **old), spec)
        assert said and "build.py --all" in said, name
        new = _island_file(tmp_path / f"{name}.tif", zeros, transform, **{DRAWING_TAG: spec.drawing})
        assert qa.fits_layer(new, spec) is None, name


def test_the_mark_of_the_island_files_is_not_published(tmp_path, tiny_transform):
    """The published file must keep its bytes: a new byte would need a new name."""
    import rasterio
    from rasterio.enums import Resampling

    from sensisat.mosaic import DRAWING_TAG, mosaic
    years = np.zeros((2, 32, 32), "uint8")
    years[:, 4:9, 4:9] = 90
    written = []
    for name, tags in (("plain", {}), ("marked", {DRAWING_TAG: "some way"})):
        (tmp_path / name).mkdir()
        island = _island_file(tmp_path / name / "island.tif", years, tiny_transform, sensisat_layer="x", **tags)
        written.append(mosaic([island], tmp_path / name / "all.tif", blocksize=16, resampling=Resampling.mode))
    assert written[0].read_bytes() == written[1].read_bytes()
    with rasterio.open(written[1]) as src:
        assert src.tags()["sensisat_layer"] == "x"


# ---------------------------------------------------------------------------
# Checks that have nothing to look at, or cannot look (CLAUDE.md #11)
# ---------------------------------------------------------------------------

def test_a_check_with_nothing_to_measure_is_skipped_and_says_why():
    nothing = np.zeros((4, 4), "uint8")
    gates = {"no reference": qa.totals_in_band("loss-events", "Gran Canaria", 1.0),
             "no island": qa.totals_in_band("buildings-dated", "Madeira", 1.0),
             "no year": qa.growth_only("x", "Tenerife", nothing),
             "nothing built": qa.loss_rate("loss-events", "Tenerife", 0.0, 0.0, 3),
             "neither map": qa.agreement("x", "Tenerife", nothing, nothing)}
    assert {name: gate.skipped for name, gate in gates.items()} == dict.fromkeys(gates, True)
    assert qa.summarise(list(gates.values())) == (0, 0, 5)


def test_the_reference_table_can_be_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(qa, "CORINE_TABLE", tmp_path / "gone.csv")
    assert qa.totals_in_band("buildings-dated", "Gran Canaria", 34.1).skipped


def test_one_layer_alone_has_no_other_to_line_up_with():
    assert qa.grid_alignment("Tenerife", {"settlement-era-b": (None, (2, 2))}) == []


def test_a_file_that_is_no_raster_is_not_a_valid_cog(tmp_path):
    """A COG is a GeoTIFF laid out so that a browser can read a part of it."""
    (tmp_path / "gran-canaria.tif").write_text("not a map")
    gate = qa.cog_valid(tmp_path / "gran-canaria.tif")
    assert not gate.passed and not gate.skipped and gate.layer == "gran-canaria"


def test_a_plain_geotiff_is_not_a_valid_cog(tmp_path, tiny_transform):
    import rasterio

    path = tmp_path / "plain.tif"
    with rasterio.open(path, "w", driver="GTiff", height=1024, width=1024, count=1, dtype="uint8",
                       crs="EPSG:4326", transform=tiny_transform) as dst:
        dst.write(np.ones((1, 1024, 1024), "uint8"))
    gate = qa.cog_valid(path, "x", "Tenerife")
    assert not gate.passed and not gate.skipped and gate.detail


def test_without_the_validator_the_layout_is_not_called_valid(tmp_path, tiny_transform, monkeypatch):
    from sensisat.raster import write_cog

    path = write_cog(tmp_path / "a.tif", np.ones((64, 64), "uint8"), tiny_transform, "EPSG:4326")

    def missing(*args, **kwargs):
        raise FileNotFoundError("rio")
    monkeypatch.setattr(qa.subprocess, "run", missing)
    assert qa.cog_valid(path).skipped


@pytest.fixture
def validator(monkeypatch):
    """The STAC validator without its downloads (it fetches the schemas): it reports `says`.
    STAC is the format of the catalogue that describes our files to other people's programs."""
    from stac_validator import stac_validator

    says: list[dict] = []

    class Fake:
        def __init__(self, path, recursive):
            assert recursive
            self.message = []

        def run(self):
            self.message = says
    monkeypatch.setattr(stac_validator, "StacValidate", Fake)
    return says


def test_one_invalid_object_fails_the_catalogue_and_is_named(validator, tmp_path):
    validator += [{"id": "sensisat", "valid_stac": True}, {"id": "loss-events", "valid_stac": True}]
    assert qa.stac_valid(tmp_path / "catalog.json").passed
    validator[1] = {"id": "loss-events", "valid_stac": False, "error_message": "'license' is required"}
    gate = qa.stac_valid(tmp_path / "catalog.json")
    assert not gate.passed and gate.value == 2 and "loss-events: 'license' is required" in gate.detail


def test_a_catalogue_of_which_nothing_was_checked_is_not_valid(validator, tmp_path):
    """The validator that answers with an empty list has looked at no object, and that passed."""
    gate = qa.stac_valid(tmp_path / "catalog.json")
    assert not gate.passed and not gate.skipped


def test_a_catalogue_without_a_single_file_does_not_resolve(tmp_path):
    """Every one of no files was there, so an empty catalogue passed."""
    import pystac

    empty = pystac.Catalog("sensisat", "nothing in it")
    empty.normalize_and_save(str(tmp_path / "out"), pystac.CatalogType.SELF_CONTAINED)
    gate = qa.assets_resolve(tmp_path / "out" / "catalog.json")
    assert not gate.passed and not gate.skipped
    unreadable = qa.assets_resolve(tmp_path / "gone" / "catalog.json")
    assert not unreadable.passed and unreadable.expected == "catalogue readable"
