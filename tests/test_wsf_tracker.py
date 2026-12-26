"""WSF Tracker is read from a copy of our own, of one release named in the code.

Its producer deletes each release when the next one comes out (issue #58). So a build must
never ask the server, never take another release because it is newer, and never draw a file
whose values are not the ones somebody looked at.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from sensisat import catalog, layers
from sensisat.config import ISLAND_BBOX
from sensisat.datasets import wsf_tracker as wt


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """A copy with the values of one small island, made up here."""
    import rasterio

    box = (-13.60, 29.20, -13.55, 29.24)
    rows, cols, transform = wt.window_for(box)
    shape = (rows.stop - rows.start, cols.stop - cols.start)
    values = np.random.default_rng(58).integers(0, wt.N_EPOCHS + 1, shape).astype("uint8")
    monkeypatch.setattr(wt, "RAW", tmp_path)
    monkeypatch.setattr(wt, "ISLAND_BBOX", {"La Graciosa": box})
    monkeypatch.setitem(wt.VALUES_SHA256, "La Graciosa", hashlib.sha256(values.tobytes()).hexdigest())
    monkeypatch.setattr(wt, "open_store", lambda *a: pytest.fail("the producer's server was asked"))
    path = wt.island_path("La Graciosa")
    path.parent.mkdir(parents=True)

    def write(data):
        wt._island.cache_clear()
        with rasterio.open(path, "w", driver="GTiff", height=shape[0], width=shape[1], count=1, dtype="uint8",
                           crs="EPSG:4326", transform=transform) as dst:
            dst.write(data, 1)
    write(values)
    yield box, values, transform, path, write
    wt._island.cache_clear()


def test_a_box_is_cut_from_the_islands_file_at_its_own_place(copy):
    box, values, transform, *_ = copy
    whole, t, crs = wt.load(box)
    assert np.array_equal(whole, values) and t.almost_equals(transform) and crs == "EPSG:4326"

    part, t, _ = wt.load((box[0] + .011, box[1] + .008, box[2] - .02, box[3] - .013))
    col, row = (round(v) for v in ~transform * (t.c, t.f))
    assert row > 0 and col > 0
    assert np.array_equal(part, values[row:row + part.shape[0], col:col + part.shape[1]])


def test_what_is_not_the_release_somebody_looked_at_is_refused(copy):
    box, values, _, path, write = copy
    changed = values.copy()
    changed[7, 7] = (changed[7, 7] + 1) % 21
    write(changed)
    with pytest.raises(ValueError, match="does not hold the values of World_WSF_2607"):
        wt.load(box)
    path.unlink()
    wt._island.cache_clear()
    with pytest.raises(FileNotFoundError, match="fetch_wsf_tracker"):
        wt.load(box)


def test_a_box_over_two_islands_is_refused(copy):
    box = copy[0]
    with pytest.raises(ValueError, match="cut by island"):
        wt.load((box[0] - .1, box[1], box[2], box[3]))


def test_the_evidence_of_a_deleted_release_cannot_be_measured_on_another(copy):
    """The analyses of September 2026 write the numbers our decisions rest on. Run again now,
    they would put those of another release in the same files."""
    with pytest.raises(LookupError, match="deleted"):
        wt.load(copy[0], release=wt.M0_RELEASE)
    from sensisat.config import ROOT
    for script in [*ROOT.glob("scripts/analysis_*.py"), *ROOT.glob("docs/figures/src/*.py")]:
        calls = script.read_text().count("wt.load(")
        assert calls == script.read_text().count("release=wt.M0_RELEASE)"), script.name


def test_the_number_of_half_years_follows_from_the_releases_name():
    """The producer's own formula and its own example: 2607 holds 1 to 21."""
    assert [wt.epochs_in(f"World_WSF_{r}") for r in ("1607", "1701", "2601", "2607")] == [1, 2, 20, 21]
    assert (wt.epoch_to_label(1), wt.epoch_to_label(2), wt.epoch_to_label(20)) == ("2016-07", "2017-01", "2026-01")
    yymm = wt.RELEASE[-4:]
    assert wt.LAST_LABEL == f"20{yymm[:2]}-{yymm[2:]}"
    with pytest.raises(ValueError, match="YYMM"):
        wt.epochs_in(wt.M0_RELEASE)
    assert set(wt.VALUES_SHA256) == set(ISLAND_BBOX)


def test_every_text_with_the_newest_date_takes_it_from_the_release():
    """They were typed in five places, and one left behind would name a wrong end of the layer."""
    spec = layers.LAYERS["settlement-era-b"]
    assert spec.end == f"{wt.LAST_LABEL}-01"
    assert wt.LAST_LABEL in spec.description
    assert catalog.UNITS[spec.encoding] == f"epoch index (1 = 2016-07, {wt.N_EPOCHS} = {wt.LAST_LABEL})"


def test_the_copy_on_disk_says_which_release_it_is():
    source = wt.island_path("El Hierro").with_name("SOURCE.json")
    if source.exists():                              # data/raw is not in git
        said = json.loads(source.read_text())
        assert said["release"] == wt.RELEASE and set(said["islands"]) == set(ISLAND_BBOX)
        assert {i["max_epoch"] for i in said["islands"].values()} == {wt.N_EPOCHS}
