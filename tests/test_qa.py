"""The gates: each one must fire on the failure it was written for, and not otherwise."""

from __future__ import annotations

import numpy as np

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


def test_an_unavailable_negative_control_fails_rather_than_skipping():
    """The distinction that matters: 'does not apply' vs 'could not be checked'.

    La Graciosa has no qualifying protected area — that is a skip. But an island that
    HAS a control whose polygon cannot be loaded is a failure, because this is the
    only gate that catches settlement hallucinated onto empty ground, and it once
    went silently missing on the one island it then applied to.
    """
    import sensisat.zones as zones

    original = zones.negative_control_for
    try:
        zones.negative_control_for = lambda island: (_ for _ in ()).throw(
            LookupError("nominatim returned nothing"))
        gate = qa.negative_control("x", "Lanzarote", np.zeros((4, 4), bool), None)
    finally:
        zones.negative_control_for = original

    assert not gate.passed
    assert not gate.skipped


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


def test_a_control_that_lands_on_no_pixel_fails_rather_than_passing():
    """0 km2 checked is not a clean control. A polygon outside the grid (or moved
    off it by a CRS mismatch) once gave share 0.0, which passed."""
    import geopandas as gpd
    from affine import Affine
    from shapely.geometry import box

    import sensisat.zones as zones

    far_away = gpd.GeoDataFrame({"name": ["elsewhere"]}, geometry=[box(10, 50, 10.1, 50.1)],
                                crs="EPSG:4326")
    original = zones.negative_control_for
    try:
        zones.negative_control_for = lambda island: ("a control off the grid", far_away)
        gate = qa.negative_control("x", "Lanzarote", np.zeros((4, 4), bool),
                                   Affine(0.0001, 0, -13.8, 0, -0.0001, 29.0))
    finally:
        zones.negative_control_for = original

    assert not gate.passed
    assert not gate.skipped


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
