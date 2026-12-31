"""The drape: what it is allowed to claim, and what it must refuse to claim."""

from __future__ import annotations

import numpy as np
import pytest
from toy import make as plan

from sensisat import derive
from sensisat import encoding as enc
from sensisat.grid import for_island


def _coarse_years():
    """A 4x4 coarse grid: the left half dated 1990, the right half never dated."""
    years = np.zeros((4, 4), dtype="int32")
    years[:, :2] = 1990
    return years


def test_drape_never_invents_a_footprint(tiny_transform, coarse_transform):
    """A dated coarse pixel must not switch on fine ground no fine product saw.

    This is the property that makes the drape defensible at all: the 30 m product
    decides *when*, never *where*.
    """
    footprint = np.zeros((12, 12), dtype=bool)
    footprint[0:2, 0:2] = True          # only a 2x2 corner is really built
    years, provenance = derive.drape(_coarse_years(), coarse_transform, "EPSG:4326",
                                     footprint, tiny_transform, "EPSG:4326")
    assert (years > 0).sum() == footprint.sum()
    assert not (years > 0)[~footprint].any()
    assert not (provenance > 0)[~footprint].any()


def test_drape_dates_what_it_can_and_flags_what_it_cannot(tiny_transform, coarse_transform):
    footprint = np.ones((12, 12), dtype=bool)
    years, provenance = derive.drape(_coarse_years(), coarse_transform, "EPSG:4326",
                                     footprint, tiny_transform, "EPSG:4326")

    dated = provenance == enc.P_DATED
    undated = provenance == enc.P_UNDATED
    assert dated.sum() + undated.sum() == footprint.sum()

    # The dated half carries the real year, not a nearby one.
    assert set(enc.decode_year(years[dated]).tolist()) == {1990}
    # The undated half is marked, never given a year.
    assert (years[undated] == enc.UNDATED).all()
    assert (enc.decode_year(years[undated]) == -1).all()


def test_undated_pixels_never_appear_in_a_dated_query(tiny_transform, coarse_transform):
    """115 km2 of real settlement has no year; a time slider must not show it early."""
    footprint = np.ones((12, 12), dtype=bool)
    years, _ = derive.drape(_coarse_years(), coarse_transform, "EPSG:4326",
                            footprint, tiny_transform, "EPSG:4326")
    assert enc.built_by(years, 2015).sum() == 72        # only the dated half
    assert enc.built_by(years, None).sum() == 144       # everything, when undated counts


def test_provenance_summary_reports_the_split(tiny_transform, coarse_transform):
    footprint = np.ones((12, 12), dtype=bool)
    _, provenance = derive.drape(_coarse_years(), coarse_transform, "EPSG:4326",
                                 footprint, tiny_transform, "EPSG:4326")
    summary = derive.provenance_summary(provenance, tiny_transform)
    assert summary["dated_share_pct"] == 50.0


def test_apply_mask_removes_only_the_masked_ground():
    arr = np.arange(9, dtype="uint8").reshape(3, 3)
    mask = np.zeros((3, 3), dtype=bool)
    mask[1, 1] = True
    out = derive.apply_mask(arr, mask)
    assert out[1, 1] == 0
    assert out.sum() == arr.sum() - 4
    assert out.dtype == arr.dtype


# ---------------------------------------------------------------------------
# On the toy archipelago
# ---------------------------------------------------------------------------

def test_the_seam_of_an_island_compares_four_measured_areas(toy):
    """Areas in km2, from the plan: WSF Evolution and WSF 2015 show the town, the suburb and
    ACROSS, 684 pixels, 0.0603. WSF Tracker's first map has those, the hamlet (81) and the
    greenhouses (540), 1305 pixels, 0.1150, and without the greenhouses 765, 0.0674. What it
    has at sea (54 pixels) and what it saw later (216) is in none. The factors are ratios of
    the areas as they are stored, with two decimals: 0.12 / 0.06 = 2 and 0.07 / 0.06 = 1.17."""
    seam = derive.seam_record("Gran Canaria")
    assert seam == {
        "island": "Gran Canaria", "evo30": 0.06, "wsf15": 0.06, "trk_e1": 0.12, "trk_e1_nogh": 0.07,
        "resolution_factor": 1.0, "definition_factor_raw": 2.0, "definition_factor_masked": 1.17,
        "greenhouse_removed_km2": 0.05, "net_evo_to_tracker_masked": 1.17, "greenhouse_survey_year": 2024}


def test_an_island_nobody_saw_built_has_no_factor(toy):
    """La Graciosa here: WSF saw nothing, and 0.00 km2 cannot be divided by."""
    seam = derive.seam_record("La Graciosa")
    assert seam["evo30"] == seam["wsf15"] == 0
    assert np.isnan(seam["resolution_factor"]) and np.isnan(seam["net_evo_to_tracker_masked"])


def test_two_islands_in_one_box_do_not_share_ground(toy):
    """La Graciosa's box lies over the corner of Lanzarote's, as in reality. On the ground in
    both boxes every pixel is of one island at most, so the sum of the islands counts none twice."""
    transform, shape = for_island("Lanzarote")
    masks = [derive.island_mask(island, transform, shape) for island in ("Lanzarote", "La Graciosa")]
    assert masks[0].sum() == plan.LAND["Lanzarote"].pixels and masks[1].any()
    assert not (masks[0] & masks[1]).any()


def test_an_island_without_a_coastline_cannot_be_cut_out(toy):
    toy.server.files = {url: b"[]" if "Lanzarote" in url else f for url, f in toy.server.files.items()}
    with pytest.raises(LookupError, match="no boundary polygon cached for 'Lanzarote'"):
        derive.island_mask("Lanzarote", *for_island("Lanzarote"))


def test_a_coarse_cell_holds_the_share_of_it_that_is_built(tiny_transform):
    """A cell of 0.001 degrees is 11 x 11 of our pixels. The first two rows of cells are built,
    and the third for 5 of its 11 rows. The last 3 rows and columns fill no cell and are left out."""
    mask = np.zeros((36, 36), dtype=bool)
    mask[:27] = True
    share, transform = derive.to_fraction(mask, tiny_transform)
    assert share.shape == (3, 3) and transform.a == pytest.approx(11 * tiny_transform.a)
    assert share.tolist() == [[1, 1, 1], [1, 1, 1], pytest.approx([5 / 11] * 3)]


def test_masked_ground_takes_the_value_asked_for():
    values = np.array([[7, 8], [9, 0]], dtype="uint8")
    assert derive.apply_mask(values, np.array([[1, 0], [0, 1]]), fill=5).tolist() == [[5, 8], [9, 5]]
