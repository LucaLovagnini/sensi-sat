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


@pytest.fixture
def store(copy, tmp_path, monkeypatch):
    """The producer's store of a newer release, with room for one block to be missing."""
    import sys

    from sensisat import download
    from sensisat.config import ROOT
    sys.path.insert(0, str(ROOT / "scripts"))
    import fetch_wsf_tracker as script

    box, ours, *_ = copy
    rows, cols, _ = wt.window_for(box)
    theirs = np.where(ours == 0, 0, 22).astype("uint8")

    class Array:
        shape, dtype = wt.SHAPE, np.dtype("uint8")

        def __getitem__(self, window):
            assert window == (rows, cols)
            return theirs.copy()
    monkeypatch.setattr(wt, "open_store", lambda release: Array())
    monkeypatch.setattr(script, "ISLAND_BBOX", {"La Graciosa": box})
    monkeypatch.setattr(download, "MANIFEST", tmp_path / "manifest.json")
    monkeypatch.setattr(download, "RAW", tmp_path / "a" / "b")       # its records are relative to two levels up
    monkeypatch.setattr(download.Asset, "as_record", lambda self: {"url": self.url, "downloaded_at": self.downloaded_at})
    monkeypatch.setattr(sys, "argv", ["fetch", "--release", "World_WSF_2701"])
    return script, theirs, wt.island_path("La Graciosa", "World_WSF_2701")


def test_a_complete_release_is_saved_beside_ours(store):
    import rasterio
    script, theirs, path = store
    assert script.main() == 0
    with rasterio.open(path) as src:
        assert np.array_equal(src.read(1), theirs)
    said = json.loads(path.with_name("SOURCE.json").read_text())
    assert said["release"] == "World_WSF_2701" and said["islands"]["La Graciosa"]["max_epoch"] == 22
    assert not list(path.parent.glob("*.part"))


@pytest.mark.parametrize("missing", ["a block", "the newest half-year"])
def test_a_release_with_a_hole_is_not_saved(store, capsys, missing):
    """The store gives zeros for a block it cannot find. Saved, they would mean "no settlement",
    and after the next deletion nobody could tell."""
    script, theirs, path = store
    if missing == "a block":
        theirs[:512, :] = 0
        assert theirs.any() or theirs.shape[0] <= 512
        theirs[-1, -1] = 22                           # the newest half-year is still there
    else:
        theirs[theirs == 22] = 21
    assert script.main() == 1
    out = capsys.readouterr().out
    assert ("nothing is settled in rows 0-512" if missing == "a block" else "ends at 22") in out
    assert not path.exists() and not list(path.parent.glob("*"))


def test_an_interrupted_saving_is_finished_without_the_producer(store, copy, monkeypatch):
    """Stopped at the first record, when every file must have its name already: the release can be
    deleted before the next try. Two islands, because with one the order makes no difference."""
    from sensisat import download
    script, _, path = store
    islands = {"La Graciosa": copy[0], "El Hierro": copy[0]}
    monkeypatch.setattr(script, "ISLAND_BBOX", islands)
    monkeypatch.setattr(download, "_record", lambda asset: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        script.main()
    assert {f.name for f in path.parent.iterdir()} == {"la-graciosa.tif", "el-hierro.tif"}
    recorded = []
    monkeypatch.setattr(download, "_record", recorded.append)
    monkeypatch.setattr(wt, "open_store", lambda release: pytest.fail("the producer's server was asked"))
    assert script.main() == 0 and len(recorded) == len(islands) and path.with_name("SOURCE.json").exists()


def test_a_half_year_has_one_date_in_words_and_in_numbers():
    """Code 1 is July 2016 and 2 is January 2017."""
    assert [wt.epoch_to_label(e) for e in (1, 2, 3, 21)] == ["2016-07", "2017-01", "2017-07", "2026-07"]
    assert [wt.epoch_to_decimal_year(e) for e in (1, 2, 21)] == [2016.5, 2017.0, 2026.5]


@pytest.mark.parametrize("date, last", [(2016.4, 0), (2016.5, 1), (2016.99, 1), (2017.0, 2), (2015.0, 0), (2050.0, 21)])
def test_a_date_holds_the_half_years_up_to_it(date, last):
    assert wt.epochs_up_to(date) == last


def test_the_producers_store_is_opened_without_a_password(monkeypatch):
    import zarr

    asked = {}
    monkeypatch.setattr(zarr.storage.FsspecStore, "from_url",
                        lambda url, **options: asked.update(url=url, **options) or "the store")
    monkeypatch.setattr(zarr, "open_array", lambda store, mode: (store, mode))
    assert wt.open_store() == ("the store", "r")
    assert asked["url"] == "s3://us-west-2.opendata.source.coop/mindearth/wsf/World_WSF_2607.zarr/0/wsf_tracker"
    assert asked["read_only"] and asked["storage_options"]["anon"]
