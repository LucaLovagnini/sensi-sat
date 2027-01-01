"""WSF Tracker is read from a copy of our own, of one release named in the code.

Its producer deletes each release when the next one comes out (issue #58). So a build must
never ask the server, never take another release because it is newer, and never draw a file
whose values are not the ones somebody looked at.
"""

from __future__ import annotations

import hashlib
import json
import re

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
        text = script.read_text()
        if re.search(r'if wt\.RELEASE != "World_WSF_\d{4}":\n +raise SystemExit', text):
            continue                      # a later analysis, which names its own release and stops on another
        assert text.count("wt.load(") == text.count("release=wt.M0_RELEASE)"), script.name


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


NEXT = "World_WSF_2701"                              # 22 half-years
BOXES = {"El Hierro": (-18.05, 27.685, -17.96, 27.77), "La Graciosa": (-13.60, 29.20, -13.55, 29.24)}


@pytest.fixture
def saving(tmp_path, monkeypatch):
    """The script, our copy of two invented islands, and the producer's store of the next release.
    `theirs` is what the store holds, island by island; `asked` the islands that were downloaded."""
    import sys
    from types import SimpleNamespace

    from sensisat import download
    from sensisat.config import ROOT
    sys.path.insert(0, str(ROOT / "scripts"))
    import fetch_wsf_tracker as script

    monkeypatch.setattr(wt, "RAW", tmp_path)
    monkeypatch.setattr(download, "RAW", tmp_path / "a" / "b")       # its records are relative to two levels up
    monkeypatch.setattr(download, "MANIFEST", tmp_path / "manifest.json")
    for module in (wt, script):
        monkeypatch.setattr(module, "ISLAND_BBOX", BOXES)
    windows, theirs, asked = {i: wt.window_for(box) for i, box in BOXES.items()}, {}, []
    for island, (rows, cols, _) in windows.items():
        ours = np.random.default_rng(118).integers(0, 22, (rows.stop - rows.start, cols.stop - cols.start)).astype("uint8")
        monkeypatch.setitem(wt.VALUES_SHA256, island, hashlib.sha256(ours.tobytes()).hexdigest())
        write(wt.island_path(island), ours)
        theirs[island] = np.where(ours == 21, 22, ours).astype("uint8")

    class Array:
        shape, dtype, chunks = wt.SHAPE, np.dtype("uint8"), (512, 512)

        def __getitem__(self, window):
            island = next(i for i, w in windows.items() if w[:2] == window)
            asked.append(island)
            return theirs[island].copy()

    def run(*arguments: str) -> int:
        wt._island.cache_clear()
        monkeypatch.setattr(sys, "argv", ["fetch", *(arguments or ("--release", NEXT))])
        return script.main()

    def deleted():
        """From now on the producer has no such release."""
        monkeypatch.setattr(wt, "open_store", lambda release: pytest.fail("the producer's server was asked"))
    monkeypatch.setattr(wt, "open_store", lambda release: Array())
    yield SimpleNamespace(script=script, theirs=theirs, asked=asked, run=run, known=wt._island, deleted=deleted, windows=windows, store=Array,
                          folder=wt.island_path("El Hierro", NEXT).parent)
    wt._island.cache_clear()


def write(path, values):
    import rasterio
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", height=values.shape[0], width=values.shape[1], count=1,
                       dtype="uint8", crs="EPSG:4326", compress="deflate", transform=wt.Affine.scale(2)) as dst:
        dst.write(values, 1)


def files(folder) -> dict[str, bytes]:
    return {f.name: f.read_bytes() for f in folder.iterdir()} if folder.exists() else {}


WHOLE = {"el-hierro.tif", "la-graciosa.tif", "SOURCE.json"}


def test_a_complete_release_is_saved_beside_ours(saving, capsys):
    import rasterio
    before = files(wt.island_path("El Hierro").parent)
    assert saving.run() == 0
    for island, theirs in saving.theirs.items():
        with rasterio.open(wt.island_path(island, NEXT)) as src:
            assert np.array_equal(src.read(1), theirs)
            assert src.transform.almost_equals(saving.windows[island][2])
    said = json.loads((saving.folder / "SOURCE.json").read_text())
    assert said["release"] == NEXT and said["islands"]["La Graciosa"]["max_epoch"] == 22
    assert set(files(saving.folder)) == WHOLE and files(wt.island_path("El Hierro").parent) == before
    out = capsys.readouterr().out
    assert "NOT CHECKED" not in out and f"--releases World_WSF_2607 {NEXT}" in out


def test_an_island_with_nothing_new_does_not_refuse_the_release(saving):
    """A small island can pass half a year without a new building. The release must reach its end somewhere."""
    saving.theirs["La Graciosa"][saving.theirs["La Graciosa"] == 22] = 0
    assert saving.run() == 0
    said = json.loads((saving.folder / "SOURCE.json").read_text())["islands"]
    assert [said[i]["max_epoch"] for i in BOXES] == [22, 20]


def test_a_release_that_ends_too_early_is_not_saved(saving, capsys):
    for theirs in saving.theirs.values():
        theirs[theirs == 22] = 20
    assert saving.run() == 1
    assert "number 20, and the release ends at 22" in capsys.readouterr().out
    assert set(files(saving.folder)) == {"el-hierro.tif.part", "la-graciosa.tif.part"}, "no file has its own name"


def block(island: str, number: tuple[int, int]) -> tuple[slice, slice]:
    """One whole block of the store, in the rows and columns of the island: the first, or the one after."""
    rows, cols, _ = wt.window_for(BOXES[island])
    top, left = (-w.start % 512 + 512 * (n - 1) for w, n in zip((rows, cols), number, strict=True))
    return slice(max(top, 0), top + 512), slice(max(left, 0), left + 512)


def test_a_missing_block_of_the_store_is_not_saved_as_no_settlement(saving, capsys):
    """The store gives zeros for a block it cannot find. Its blocks do not begin where the island does,
    so counted from the island's corner this one would lie across several, none of them empty."""
    theirs, hole = saving.theirs["El Hierro"], block("El Hierro", (1, 1))
    assert hole[0].start and hole[1].start and hole[0].stop <= theirs.shape[0] and hole[1].stop <= theirs.shape[1]
    theirs[hole] = 0
    assert all(theirs[r:r + 512, c:c + 512].any() for r in range(0, theirs.shape[0], 512) for c in range(0, theirs.shape[1], 512))
    assert saving.run() == 1
    out = capsys.readouterr().out
    assert f"El Hierro: nothing is settled in rows {hole[0].start}-{hole[0].stop}, columns {hole[1].start}-{hole[1].stop}" in out
    bad = saving.folder / "el-hierro.tif.part"
    assert f"move it away first:\n  {bad}\nRun this again" in out
    before = files(saving.folder)
    assert set(before) == {"el-hierro.tif.part", "la-graciosa.tif.part"}
    # Again: the same answer and the same files. Moved away, only that island is downloaded, now without the hole.
    assert saving.run() == 1 and files(saving.folder) == before and len(saving.asked) == 2
    theirs[hole] = 21
    bad.rename(wt.RAW / "looked-at.tif")
    assert saving.run() == 0 and saving.asked == ["El Hierro", "La Graciosa", "El Hierro"]
    assert set(files(saving.folder)) == WHOLE


def command(capsys) -> list[str]:
    """What the refusal told somebody to run, after they have looked."""
    said = capsys.readouterr().out
    line = next(line for line in said.splitlines() if "--accept-refused" in line).split()
    assert line[:2] == ["python", "scripts/fetch_wsf_tracker.py"]
    return line[2:]


def test_a_refused_release_is_accepted_after_somebody_has_looked(saving, monkeypatch, capsys):
    """Too early and with a hole, both named at once. The producer has deleted the release by then."""
    from sensisat import download
    for theirs in saving.theirs.values():
        theirs[theirs == 22] = 20
    saving.theirs["El Hierro"][block("El Hierro", (1, 1))] = 0
    assert saving.run() == 1
    accept = command(capsys)
    saving.deleted()
    with monkeypatch.context() as broken:              # stopped before SOURCE.json: the same command goes on
        broken.setattr(download, "_record", lambda asset: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            saving.run(*accept)
    assert saving.run() == 1, "nothing says yet that it was accepted"
    assert saving.run(*accept) == 0 and set(files(saving.folder)) == WHOLE
    source = saving.folder / "SOURCE.json"
    said, before = json.loads(source.read_text())["accepted"], source.read_bytes()
    assert [len(said[i]["refused_because"]) for i in BOXES] == [2, 1]
    assert "nothing is settled in rows" in said["El Hierro"]["refused_because"][0]
    assert saving.run() == 0 and source.read_bytes() == before, "later runs know it, without the option"
    # Other values are not what was accepted.
    path = wt.island_path("El Hierro", NEXT)
    write(path, np.where(saving.theirs["El Hierro"] == 7, 8, saving.theirs["El Hierro"]))
    assert saving.run() == 1 and saving.run(*accept) == 1


def test_accepting_one_reason_does_not_accept_another(saving, capsys):
    """Without our copy only the early end was seen. With the copy back there is a hole as well, and
    neither the record nor the old command may pass it."""
    ours = wt.island_path("El Hierro")
    copy = ours.read_bytes()
    ours.unlink()
    for theirs in saving.theirs.values():
        theirs[theirs == 22] = 20
    saving.theirs["El Hierro"][block("El Hierro", (1, 1))] = 0
    assert saving.run() == 1
    accept = command(capsys)
    assert saving.run(*accept) == 2, "accepted, and still not checked"
    ours.write_bytes(copy)
    for arguments in ((), accept):
        capsys.readouterr()
        assert saving.run(*arguments) == 1
        out = capsys.readouterr().out
        assert "El Hierro: nothing is settled in rows" in out and "the newest half-year" not in out
        assert ("does not stand for what is wrong now" in out) == bool(arguments)
    assert saving.run() == 1 and saving.run(*command(capsys)) == 0
    said = json.loads((saving.folder / "SOURCE.json").read_text())["accepted"]["El Hierro"]["refused_because"]
    assert len(said) == 2


def test_a_number_above_the_end_does_not_hide_a_hole_nor_blame_the_others(saving, capsys):
    """One square of 255 on El Hierro, where a block is missing too. La Graciosa is right and reaches the end."""
    saving.theirs["El Hierro"][block("El Hierro", (1, 1))] = 0
    saving.theirs["El Hierro"][0, 0] = 255
    assert saving.run() == 1
    out = capsys.readouterr().out
    assert "El Hierro: it holds the number 255" in out and "El Hierro: nothing is settled in rows" in out
    assert "La Graciosa" not in out and "the newest half-year" not in out
    # Nor does it stand for the newest half-year, if nothing else reaches it.
    for island in BOXES:
        saving.theirs[island][saving.theirs[island] == 22] = 20
        wt.island_path(island, NEXT).with_suffix(".tif.part").unlink()
    assert saving.run() == 1 and "the newest half-year is number 20" in capsys.readouterr().out


def test_of_two_files_for_one_island_none_is_chosen(saving, capsys):
    """An old one with its own name must not win over a good download, nor the other way."""
    assert saving.run() == 0
    good = wt.island_path("El Hierro", NEXT)
    write(good.with_name(good.name + ".part"), saving.theirs["El Hierro"])
    before = files(saving.folder)
    assert saving.run() == 1
    assert "El Hierro: no file to check. FileExistsError: there are two, " in capsys.readouterr().out
    assert files(saving.folder) == before


def test_an_island_that_cannot_be_downloaded_does_not_stop_the_others(saving, capsys):
    """El Hierro fails. La Graciosa has nothing in its newest half-year, but that is asked of the whole release,
    so nobody can accept it yet. Its old copy is not here, which is said in a refusal too."""
    path = wt.island_path("La Graciosa")
    path.unlink()
    saving.theirs["La Graciosa"][0, 0] = 200
    theirs, saving.theirs["El Hierro"] = saving.theirs["El Hierro"], None
    assert saving.run() == 1
    out = capsys.readouterr().out
    assert "El Hierro: no file to check. AttributeError" in out
    assert "La Graciosa: it holds the number 200" in out and "--accept-refused" not in out
    assert "NOT CHECKED" in out and f"  {path} is missing" in out
    assert set(files(saving.folder)) == {"la-graciosa.tif.part"}
    saving.theirs["El Hierro"] = theirs
    assert saving.run() == 1 and saving.asked.count("La Graciosa") == 1
    assert saving.run(*command(capsys)) == 2


def test_the_blocks_are_those_the_store_says_it_has(saving):
    """A release with smaller blocks: one of them is missing, inside a block of 512 that is not empty."""
    saving.store.chunks = (128, 128)
    r, c = (s.start for s in block("El Hierro", (1, 1)))
    copy = wt.island_path("El Hierro")
    ours = copy.read_bytes()
    saving.theirs["El Hierro"][r + 128:r + 256, c + 128:c + 256] = 0
    assert saving.run() == 1
    # Saved while our copy was not here to compare, and checked when it is back: the store is not
    # asked then, and the file itself says how large its blocks were.
    copy.unlink()
    assert saving.run() == 2
    copy.write_bytes(ours)
    saving.deleted()
    assert saving.run() == 1


def test_the_empty_blocks_with_most_settlement_are_named_first(saving, monkeypatch, capsys):
    """One code accepts the whole list, so a hole must not stand below places of a few houses, on
    whatever island they are."""
    ours = np.minimum(saving.theirs["El Hierro"], 21)
    small, large = block("El Hierro", (1, 0)), block("El Hierro", (1, 1))
    ours[small] = 0
    ours[small[0].start, 0] = 3
    write(wt.island_path("El Hierro"), ours)
    monkeypatch.setitem(wt.VALUES_SHA256, "El Hierro", hashlib.sha256(ours.tobytes()).hexdigest())
    saving.theirs["El Hierro"][small] = saving.theirs["El Hierro"][large] = 0
    top = block("La Graciosa", (1, 1))
    saving.theirs["La Graciosa"][top] = 0
    counts = {"La Graciosa": np.count_nonzero(saving.known("La Graciosa")[top]), "El Hierro": np.count_nonzero(ours[large])}
    first, second = sorted(counts, key=counts.get, reverse=True)
    assert saving.run() == 1
    said = [line.strip() for line in capsys.readouterr().out.splitlines() if "our copy has" in line]
    assert [(line.split(":")[0], int(line.split()[-2])) for line in said[:3]] == [
        (first, counts[first]), (second, counts[second]), ("El Hierro", 1)]
    assert said[3:] == [f"Empty blocks: 3, where our copy has {sum(counts.values()) + 1:,} squares in all"]


def test_one_settled_square_in_an_empty_block_is_enough_to_ask(saving, monkeypatch, capsys):
    """The producer may have taken a house back, and somebody can accept that. It is never silent."""
    ours, hole = np.minimum(saving.theirs["El Hierro"], 21), block("El Hierro", (1, 1))
    ours[hole] = 0
    ours[hole[0].start, hole[1].start] = 3
    write(wt.island_path("El Hierro"), ours)
    monkeypatch.setitem(wt.VALUES_SHA256, "El Hierro", hashlib.sha256(ours.tobytes()).hexdigest())
    saving.theirs["El Hierro"][hole] = 0
    assert saving.run() == 1 and "where our copy has 1 squares" in capsys.readouterr().out


@pytest.mark.parametrize("values, says", [("nothing", "no settlement at all"), ("a later date", "holds the number 23"),
                                          ("another size", "the island's box is")])
def test_values_that_cannot_be_an_island_are_refused(saving, capsys, values, says):
    theirs = saving.theirs["La Graciosa"]
    saving.theirs["La Graciosa"] = {"nothing": theirs * 0, "another size": theirs[:-1],
                                    "a later date": np.where(theirs == 22, 23, theirs).astype("uint8")}[values]
    assert saving.run() == 1
    assert "La Graciosa: it" in (out := capsys.readouterr().out) and says in out


@pytest.mark.parametrize("bad", ["a hole", "damaged"])
def test_a_bad_file_that_is_here_already_is_named_and_not_touched(saving, capsys, bad):
    """Otherwise each run would say the same. The good island that was downloaded beside it stays."""
    path = wt.island_path("El Hierro", NEXT)
    if bad == "a hole":
        saving.theirs["El Hierro"][block("El Hierro", (1, 1))] = 0
        write(path, saving.theirs["El Hierro"])
    else:
        write(path, saving.theirs["El Hierro"])
        path.write_bytes(path.read_bytes()[:20_000])
    before = path.read_bytes()
    assert saving.run() == 1
    out = capsys.readouterr().out
    assert f"move it away first:\n  {path}\nRun this again" in out
    assert ("--accept-refused" in out) == (bad == "a hole"), "a file that cannot be read cannot be accepted"
    assert path.read_bytes() == before and set(files(saving.folder)) == {"el-hierro.tif", "la-graciosa.tif.part"}

    saving.theirs["El Hierro"][saving.theirs["El Hierro"] == 0] = 22
    path.unlink()
    assert saving.run() == 0 and saving.asked == ["La Graciosa", "El Hierro"], "the good one was downloaded once"


@pytest.mark.parametrize("ours", ["missing", "damaged", "of other values"])
def test_what_could_not_be_checked_is_saved_and_said(saving, capsys, ours):
    """The old release is damaged or not here: that must not lose the new one, nor pass for a check."""
    path = wt.island_path("El Hierro")
    if ours == "missing":
        path.unlink()
    elif ours == "damaged":
        path.write_bytes(path.read_bytes()[:20_000])
    else:
        write(path, saving.theirs["El Hierro"])
    assert saving.run() == 2
    out = capsys.readouterr().out
    assert "NOT CHECKED for missing blocks" in out and f"  {path} " in out and str(wt.island_path("La Graciosa")) not in out
    assert set(files(saving.folder)) == WHOLE


def test_a_wrong_file_of_the_release_we_build_from_is_named(saving, capsys):
    path = wt.island_path("El Hierro")
    write(path, np.minimum(saving.theirs["El Hierro"], 20))
    assert saving.run("--release", wt.RELEASE) == 1
    out = capsys.readouterr().out
    assert "El Hierro: not the values this code was written for" in out and f"\n  {path}\n" in out
    assert "--accept-refused" not in out, "the build would refuse them all the same"
    assert path.exists() and not saving.asked


@pytest.mark.parametrize("moment", ["the last download", "the first name", "the second name", "the first record", "SOURCE.json"])
def test_an_interrupted_saving_is_finished_from_what_is_here(saving, monkeypatch, moment):
    """The producer can delete the release before the next try, so what was downloaded must be enough."""
    from pathlib import Path

    from sensisat import download

    def stop(*args):
        raise KeyboardInterrupt
    replace = Path.replace

    def rename(self, target):
        if self.name == {"the first name": "el-hierro.tif.part", "the second name": "la-graciosa.tif.part"}[moment]:
            stop()
        return replace(self, target)
    with monkeypatch.context() as broken:
        if "name" in moment:
            broken.setattr(Path, "replace", rename)
        elif moment == "the last download":
            broken.setitem(saving.theirs, "La Graciosa", None)
        elif moment == "the first record":
            broken.setattr(download, "_record", stop)
        else:
            broken.setattr(download, "write_whole", lambda path, text: stop() if path.name == "SOURCE.json" else None)
        if moment == "the last download":
            assert saving.run() == 1
        else:
            with pytest.raises(KeyboardInterrupt):
                saving.run()
    if moment != "the last download":
        saving.deleted()
    assert saving.run() == 0
    assert set(files(saving.folder)) == WHOLE and saving.asked.count("El Hierro") == 1


def test_a_download_that_did_not_end_is_not_used(saving, monkeypatch):
    """GDAL gives zeros for the part of a file that was never written, so a file of an unfinished
    download could be read as an island without settlement."""
    from pathlib import Path

    import rasterio
    opened, empty = rasterio.open, wt.RAW / "empty.tif"
    write(empty, saving.theirs["El Hierro"] * 0)

    def stops_while_writing(path, mode="r", **options):
        if mode == "w":
            Path(path).write_bytes(empty.read_bytes())
            raise KeyboardInterrupt
        return opened(path, mode, **options)
    with monkeypatch.context() as broken:
        broken.setattr(rasterio, "open", stops_while_writing)
        with pytest.raises(KeyboardInterrupt):
            saving.run()
    assert set(files(saving.folder)) == {"el-hierro.tif.writing"}
    assert saving.run() == 0 and saving.asked == ["El Hierro", "El Hierro", "La Graciosa"]
    assert set(files(saving.folder)) == WHOLE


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
