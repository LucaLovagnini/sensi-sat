"""What `scripts/build.py` does when part of a build fails.

The seam is the jump in measured extent at 2015/2016, where one satellite product ends
and the next begins; `statistics/seam.json` holds one record per island. That file is
tracked in git, and measuring it needs satellite files this suite does not have. So
the measurement is replaced here and every write goes to a temporary folder: these
tests are about which records survive, not about the numbers in them.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread

import pytest

from sensisat import qa, staging
from sensisat.config import PROCESSED, ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402

#: The published record, exactly as committed.
TRACKED = (PROCESSED / "statistics" / "seam.json").read_text()
RECORDS = {r["island"]: r for r in json.loads(TRACKED)}
ISLANDS = ["El Hierro", "Fuerteventura", "Gran Canaria", "La Gomera",
           "La Graciosa", "La Palma", "Lanzarote", "Tenerife"]
ALL_FAILED = f"the seam measurement FAILED for {', '.join(ISLANDS)}"


@pytest.fixture
def seam(tmp_path, monkeypatch):
    """A temporary data/processed holding the tracked seam.json. Returns its path."""
    path = tmp_path / "statistics" / "seam.json"
    path.parent.mkdir()
    path.write_text(TRACKED)
    monkeypatch.setattr(build, "PROCESSED", tmp_path)
    monkeypatch.setattr(build, "STATS_DIR", path.parent)
    monkeypatch.setattr(build, "SEAM_PATH", path)
    return path


def _measure(monkeypatch, *, failing=(), **changed):
    """Replace the measurement: the tracked record, with `changed` fields, or an error."""
    def seam_record(island):
        if island in failing:
            raise OSError("the satellite source is offline")
        return {**RECORDS[island], **changed}
    monkeypatch.setattr(build.derive, "seam_record", seam_record)


@pytest.mark.parametrize("start", ["from the tracked file", "from no file"])
def test_a_full_seam_run_gives_the_tracked_file_byte_for_byte(seam, monkeypatch, start):
    """In whatever order the islands are asked for: `--island` keeps the typed order."""
    if start == "from no file":
        seam.unlink()
    _measure(monkeypatch)
    problems = build.write_seam(ISLANDS[::-1])
    assert seam.read_text() == TRACKED
    assert problems == []


def test_one_failed_island_keeps_its_record_and_the_others_are_updated(seam, monkeypatch, capsys):
    _measure(monkeypatch, failing=["Gran Canaria"], evo30=999.0)
    problems = build.write_seam(ISLANDS)
    after = json.loads(seam.read_text())
    assert [r["island"] for r in after] == ISLANDS
    assert {r["island"]: r["evo30"] for r in after} == {
        **dict.fromkeys(ISLANDS, 999.0), "Gran Canaria": RECORDS["Gran Canaria"]["evo30"]}
    assert problems == ["the seam measurement FAILED for Gran Canaria"]
    out = capsys.readouterr().out
    assert "seam Gran Canaria: OSError" in out
    assert "7 measured in this run" in out and "not measured now: Gran Canaria\n" in out


def test_when_every_island_fails_the_file_is_left_alone(seam, monkeypatch):
    """What happened on 2026-12-22: the source was offline and the file became `[]`."""
    _measure(monkeypatch, failing=ISLANDS)
    problems = build.write_seam(ISLANDS)
    assert seam.read_text() == TRACKED
    assert problems == [ALL_FAILED]


def test_islands_not_asked_for_keep_their_record(seam, monkeypatch, capsys):
    """`--island Tenerife` knows nothing about the other seven (CLAUDE.md #15)."""
    _measure(monkeypatch, evo30=999.0)
    build.write_seam(["Tenerife"])
    after = json.loads(seam.read_text())
    assert after == [RECORDS[i] for i in ISLANDS[:-1]] + [{**RECORDS["Tenerife"], "evo30": 999.0}]
    # Named, because a kept record is only as recent as the run that measured it.
    assert f"not measured now: {', '.join(ISLANDS[:-1])}\n" in capsys.readouterr().out


def test_a_failure_with_no_earlier_record_never_writes_an_empty_file(seam, monkeypatch):
    seam.unlink()
    _measure(monkeypatch, failing=ISLANDS)
    problems = build.write_seam(ISLANDS)
    assert not seam.exists()
    assert problems == [ALL_FAILED, f"seam.json has no record for {', '.join(ISLANDS)}"]


#: Ways the file can be unreadable. The empty mapping once passed for "no records yet".
UNREADABLE = {"cut short": TRACKED[:300], "conflict": f"<<<<<<< HEAD\n{TRACKED}",
              "not a list": '{"a": 1}', "an empty mapping": "{}"}


@pytest.mark.parametrize("content", UNREADABLE.values(), ids=UNREADABLE)
def test_an_unreadable_file_is_replaced_only_by_a_complete_measurement(seam, monkeypatch, content):
    seam.write_text(content)
    _measure(monkeypatch, failing=["Tenerife"])
    problems = build.write_seam(ISLANDS)
    assert seam.read_text() == content, "a file nobody could read was overwritten by seven islands"
    assert problems[0] == "the seam measurement FAILED for Tenerife"
    assert "unreadable and was left alone" in problems[1]

    _measure(monkeypatch)
    assert "unreadable and was left alone" in build.write_seam(["Tenerife"])[0]
    assert seam.read_text() == content

    assert build.write_seam(ISLANDS) == []
    assert seam.read_text() == TRACKED


def test_a_record_for_a_name_that_is_not_an_island_is_dropped(seam, monkeypatch, capsys):
    """No run would measure it again, and `facts.seam_drop_range` would count it."""
    old_name = {**RECORDS["Tenerife"], "island": "Tenerife (old name)"}
    seam.write_text(json.dumps([*RECORDS.values(), old_name], indent=2))
    _measure(monkeypatch)
    assert build.write_seam(["Tenerife"]) == []
    assert seam.read_text() == TRACKED
    assert "'Tenerife (old name)', which is not an island here" in capsys.readouterr().out


def _run_main(monkeypatch, tmp_path, *arguments, failing_builds=(),
              gate_passes=True, figure_gate=0, sync=lambda check: 0, argv=None,
              layer_steps=None, missing=(), build_one=None, write_statistics=None,
              write_mosaics=lambda records, stats: ([], []), write_catalog=lambda stats: Path("catalog.json")) -> int:
    """`main()` for one layer on every island, with every step that needs rasters or
    rewrites documents replaced. Each step passes unless a test says otherwise, so only
    the failure under test can make the exit code non-zero. `argv` replaces the whole
    command line, and `layer_steps` replaces every step of a layer build."""
    import sync_docs

    layer = "density-trend"          # not on the shared 10 m grid, so no alignment gate
    assert build.layers.LAYERS[layer].resolution_m != 10

    def one(name, island):
        if island in failing_builds:
            raise OSError("the satellite source is offline")
        return {"layer": name, "island": island, "gates": []}

    def gate(_path):
        return qa.Gate("stub", layer, "archipelago", gate_passes, 1.0, "stub")

    def write_sizes():
        sizes = build.STATS_DIR / "sizes.json"
        sizes.write_text('{"published_bytes": 0}')
        return sizes

    steps = {"build_one": build_one or one, "write_statistics": write_statistics or (lambda records: {}),
             "write_mosaics": write_mosaics,
             "write_catalog": write_catalog}
    for name, step in steps.items():
        monkeypatch.setattr(build, name, layer_steps or step)
    monkeypatch.setattr(build, "write_version", lambda name: 0)          # test_data_version.py
    monkeypatch.setattr(build, "write_sizes", write_sizes)
    monkeypatch.setattr(build, "_missing_rasters", lambda: list(missing))
    monkeypatch.setattr(build.qa, "stac_valid", gate)
    monkeypatch.setattr(build.qa, "assets_resolve", gate)
    monkeypatch.setattr(sync_docs, "run", sync)
    monkeypatch.setattr(sync_docs, "figure_gate", lambda: figure_gate)
    monkeypatch.setattr(sys, "argv", ["build.py", *(argv or ["--layer", layer, *arguments])])
    monkeypatch.setattr(build, "work", lambda lock: _work_here(monkeypatch))
    return build.main()


def _work_here(monkeypatch) -> int:
    """What the second process does, in this one: the build, with every path in the copy."""
    stage = staging.folder(build.PROCESSED)
    with monkeypatch.context() as inside:
        inside.setattr(build, "PROCESSED", stage)
        inside.setattr(build, "STATS_DIR", stage / "statistics")
        inside.setattr(build, "SEAM_PATH", stage / "statistics" / "seam.json")
        return build.run(build.arguments())


def test_a_build_with_no_failure_exits_zero(seam, monkeypatch, tmp_path, capsys):
    """The control: without it, the tests below could pass because of a stub."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path) == 0
    assert "FAILED" not in capsys.readouterr().out


@pytest.mark.parametrize("failing", [["Gran Canaria"], ISLANDS], ids=["one", "all"])
def test_a_failed_seam_measurement_makes_the_exit_code_non_zero(
        seam, monkeypatch, tmp_path, capsys, failing):
    _measure(monkeypatch, failing=failing)
    assert _run_main(monkeypatch, tmp_path) == 1
    out = capsys.readouterr().out
    assert f"INCOMPLETE: the seam measurement FAILED for {', '.join(failing)}." in out
    assert "or leave the seam out with --no-seam" in out
    assert seam.read_text() == TRACKED


def test_a_failed_layer_build_makes_the_exit_code_non_zero_by_itself(
        seam, monkeypatch, tmp_path, capsys):
    """No gate fails, because gates only run on what was built. The run used to exit 0
    here, with the older island file inside a freshly assembled mosaic."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, failing_builds=["Tenerife"], write_mosaics=_forbidden) == 1
    out = capsys.readouterr().out
    assert "INCOMPLETE: 1 layer build(s) FAILED: density-trend / Tenerife\n" in out


@pytest.mark.parametrize("slip, code", [(0, 0), (1, 2)], ids=["nested", "one-pixel-off"])
def test_the_building_layer_built_alone_is_still_held_to_the_shared_grid(
        seam, monkeypatch, tmp_path, capsys, slip, code):
    """The alignment check used to compare the layers built together. The 5 m layer has no
    other layer like it, and is usually built alone, so it needs a check of its own."""
    from types import SimpleNamespace

    from rasterio.transform import Affine

    from sensisat.grid import for_island, split

    def build_one(name, island):
        transform, shape = split(*for_island(island), 2)
        built = SimpleNamespace(transform=transform * Affine.translation(slip, 0),
                                data=SimpleNamespace(shape=shape))
        return {"layer": name, "island": island, "gates": [], "built": built}

    _measure(monkeypatch)
    monkeypatch.setattr(build, "refuse_changed_register", lambda islands: False)     # the downloads are not in git
    monkeypatch.setattr("sensisat.datasets.cadastre.changed_since_read", list)
    assert _run_main(monkeypatch, tmp_path, argv=["--layer", "buildings-dated"], build_one=build_one) == code
    out = capsys.readouterr().out
    assert out.count("grid-alignment     buildings-dated") >= 8
    assert "grid-alignment 8" in out


def test_the_statistics_are_written_once_after_every_layer(seam, monkeypatch, tmp_path):
    """The layer to 2015 comes after the one from 2016, because it is drawn from its files. It
    needs no record of that layer: the file says which survey and which release it is made of."""
    from types import SimpleNamespace

    from sensisat.grid import for_island

    _measure(monkeypatch)
    (tmp_path / "index.json").write_text("{}")
    steps = []

    def build_one(name, island):
        steps.append((name, (tmp_path / "index.json").exists()))
        transform, shape = for_island(island)
        return {"layer": name, "island": island, "gates": [],
                "built": SimpleNamespace(transform=transform, data=SimpleNamespace(shape=shape))}

    def written(records):
        steps.append(("written", {r["layer"] for r in records}))
        return {}
    code = _run_main(monkeypatch, tmp_path, build_one=build_one, write_statistics=written,
                     argv=["--layer", "settlement-era-a", "--layer", "settlement-era-b", "--island", "Tenerife"])
    assert code == 0
    assert steps == [("settlement-era-b", True), ("settlement-era-a", True),
                     ("written", {"settlement-era-a", "settlement-era-b"})]


# ---------------------------------------------------------------------------
# All or nothing (issues #58 and #70, sensisat/staging.py)
# ---------------------------------------------------------------------------

@pytest.fixture
def earlier(seam, tmp_path, monkeypatch):
    """data/processed as an earlier build left it: a few files, every one of which this build
    changes, but for one. `run(**stubs)` is a build of density-trend that writes them."""
    folder = tmp_path / "processed"
    (folder / "statistics").mkdir(parents=True)
    for name in ("density-trend/tenerife.tif", "density-trend/archipelago.tif", "loss-events/archipelago.tif",
                 "catalog.json", "index.json", "statistics/layers.json", "statistics/seam.json"):
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(f"earlier {name}")
    (folder / "statistics" / "seam.json").write_text(TRACKED)
    (folder / "statistics" / "layers.json").write_text('{"earlier": {}}')
    monkeypatch.setattr(build, "refuse_old_files", lambda rebuilding: False)          # these are lines of text
    monkeypatch.setattr(build, "PROCESSED", folder)
    monkeypatch.setattr(build, "STATS_DIR", folder / "statistics")
    monkeypatch.setattr(build, "SEAM_PATH", folder / "statistics" / "seam.json")
    _measure(monkeypatch, evo30=999.0)

    def write(name, result):
        def step(*args):
            (build.PROCESSED / name).write_text("this build")
            return result
        return step

    def build_one(layer, island):
        (build.PROCESSED / layer / f"{build.catalog._slug(island)}.tif").write_text("this build")
        return {"layer": layer, "island": island, "gates": []}

    def run(**stubs):
        steps = {"build_one": build_one, "write_statistics": write("statistics/layers.json", {}),
                 "write_mosaics": write("density-trend/archipelago.tif", ([], [])),
                 "write_catalog": write("catalog.json", Path("catalog.json")), **stubs}
        return _run_main(monkeypatch, tmp_path, **{"argv": ["--layer", "density-trend"], **steps})
    run.folder, run.build_one = folder, build_one
    return run


def _stops(*args, **kwargs):
    raise KeyboardInterrupt


def test_a_whole_build_changes_the_real_folder_and_leaves_no_copy(earlier):
    before = _files(earlier.folder)
    assert earlier() == 0
    after = _files(earlier.folder)
    assert after["density-trend/tenerife.tif"] == after["density-trend/archipelago.tif"] == "this build"
    assert after["density-trend/la-palma.tif"] == after["statistics/layers.json"] == "this build"
    assert "999.0" in after["statistics/seam.json"]
    assert after["loss-events/archipelago.tif"] == before["loss-events/archipelago.tif"]
    assert "index.json" not in after, "a copy of the old statistics"
    assert not staging.folder(earlier.folder).exists()


@pytest.mark.parametrize("trouble", ["an island fails", "a gate fails", "a mosaic check fails", "the seam fails",
                                     "stopped at an island", "stopped at the mosaics", "stopped at the seam"])
def test_a_build_that_is_not_whole_changes_nothing(earlier, monkeypatch, capsys, trouble):
    before = _files(earlier.folder)
    bad = qa.Gate("read-back", "density-trend", "Tenerife", False, 1.0, "file == array")

    def at_tenerife(happens):
        def build_one(layer, island):
            return happens(earlier.build_one(layer, island)) if island == "Tenerife" else earlier.build_one(layer, island)
        return build_one

    def offline(record):
        raise OSError("offline")
    stubs = {"an island fails": {"build_one": at_tenerife(offline)},
             "a gate fails": {"build_one": at_tenerife(lambda record: {**record, "gates": [bad]})},
             "a mosaic check fails": {"write_mosaics": lambda *a: ([], [bad])},
             "stopped at an island": {"build_one": at_tenerife(_stops)},
             "stopped at the mosaics": {"write_mosaics": _stops}}.get(trouble, {})
    if "seam" in trouble:
        monkeypatch.setattr(build.derive, "seam_record", _stops if "stopped" in trouble else lambda i: offline(i))
    if "stopped" in trouble:
        with pytest.raises(KeyboardInterrupt):
            earlier(**stubs)
    else:
        assert earlier(**stubs) == (2 if "gate" in trouble or "check" in trouble else 1)
        out = capsys.readouterr().out
        assert f"is as it was. The files of this build are in {staging.folder(earlier.folder)}" in out
    assert _files(earlier.folder) == before
    assert (staging.folder(earlier.folder) / "density-trend" / "la-palma.tif").exists(), "they can be looked at"
    # And the next build starts clean, not from what this one left.
    (staging.folder(earlier.folder) / "left.tif").write_text("rubbish")
    _measure(monkeypatch, evo30=999.0)
    assert earlier() == 0
    assert "left.tif" not in _files(earlier.folder)


def test_a_catalogue_that_fails_a_check_changes_nothing(earlier):
    before = _files(earlier.folder)
    bad = qa.Gate("statistics", "loss-events", "archipelago", False, 1.0, "mosaic areas == summed statistics")
    assert earlier(argv=["--catalog-only"], write_mosaics=lambda *a: ([], [bad])) == 2
    assert _files(earlier.folder) == before
    assert earlier(argv=["--catalog-only"]) == 0
    assert _files(earlier.folder)["catalog.json"] == "this build"


def test_nothing_of_an_earlier_copy_is_used(earlier):
    left = staging.folder(earlier.folder) / "density-trend" / "tenerife.tif"
    left.parent.mkdir(parents=True)
    left.write_text("a build that failed")
    left.with_name("left.tif").write_text("a build that failed")
    staging.start(earlier.folder)
    assert _files(staging.folder(earlier.folder)) == _files(earlier.folder)


@pytest.mark.parametrize("moves", [0, 1, 4])
@pytest.mark.parametrize("by", ["a build", "a release"])
def test_the_move_into_place_is_finished_after_an_interruption(earlier, monkeypatch, capsys, moves, by):
    import publish
    real, done = staging.os.replace, []

    def replace(source, target):
        if Path(source).suffix != ".part":                              # that one writes the list
            if len(done) == moves:
                raise KeyboardInterrupt
            done.append(target)
        real(source, target)
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(staging.os, "replace", replace)
        earlier()
    halfway = _files(earlier.folder)
    assert "earlier" in halfway["statistics/layers.json"] and "earlier" in halfway["catalog.json"], "they go last"

    if by == "a release":
        monkeypatch.setattr(publish, "PROCESSED", earlier.folder)
        monkeypatch.setattr(publish, "assemble", lambda budget, pages: 0)
        monkeypatch.setattr(sys, "argv", ["publish.py"])
        assert publish.main() == 0
    else:
        assert _seam_only(monkeypatch, earlier.folder) == 0
    assert "was interrupted while its files moved" in capsys.readouterr().out
    after = _files(earlier.folder)
    assert {after[f"density-trend/{build.catalog._slug(i)}.tif"] for i in ISLANDS} == {"this build"}
    assert after["statistics/layers.json"] == "this build" and "index.json" not in after
    assert staging.complete(earlier.folder) is False


def test_a_file_changed_by_someone_else_meanwhile_is_not_overwritten(earlier, capsys):
    """A git merge brings new statistics while a build runs."""
    def merge(*args):
        (earlier.folder / "statistics" / "layers.json").write_text("from a merge")
        return [], []
    before = _files(earlier.folder)
    assert earlier(write_mosaics=merge) == 1
    assert f"REFUSED: statistics/layers.json changed in {earlier.folder} while the build ran" in capsys.readouterr().out
    assert _files(earlier.folder) == {**before, "statistics/layers.json": "from a merge"}


def test_code_that_changes_while_the_build_runs_stops_it(earlier, monkeypatch, tmp_path, capsys):
    """Switching branch during a build gave later layers the other branch's code, and every
    check passed: 2.69 km2 of sealed ground became 2.47. Read at the start, a module cannot change."""
    code = tmp_path / "code" / "sensisat" / "layers.py"
    for file in (code, tmp_path / "code/scripts/build.py", tmp_path / "code/scripts/publish.py"):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("this branch")
    monkeypatch.setattr(build, "__file__", str(tmp_path / "code/scripts/build.py"))

    def switch(*args):
        code.write_text("another branch")
        return [], []
    before = _files(earlier.folder)
    assert earlier(write_mosaics=switch) == 1
    assert "REFUSED: the code changed while the build ran" in capsys.readouterr().out
    assert _files(earlier.folder) == before

    code.write_text("this branch")
    copy = staging.shutil.copytree
    with monkeypatch.context() as during:
        during.setattr(staging.shutil, "copytree", lambda *folders: (copy(*folders), switch()))
        assert earlier() == 1, "and while the copy is made"
    assert _files(earlier.folder) == before

    late = ("import sys; sys.path.insert(0, 'scripts'); import build; from pathlib import Path; "
            "sys.argv = ['build.py', '--catalog-only']; build.refuse_old_files = lambda _: True; build.run(build.arguments()); "
            ""
            "print([p.stem for p in Path('sensisat/datasets').glob('[a-z]*.py') if f'sensisat.datasets.{p.stem}' not in sys.modules])")
    assert subprocess.run([sys.executable, "-c", late], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT)}).stdout == "[]\n"


def test_a_full_disk_is_said_in_one_sentence(earlier, monkeypatch, capsys):
    def full(*args):
        raise shutil.Error([("a", "b", "[Errno 28] No space left on device: 'b'")])         # what copytree raises
    monkeypatch.setattr(staging.shutil, "copytree", full)
    before = _files(earlier.folder)
    assert earlier() == 1
    assert "the disk is full" in capsys.readouterr().out
    assert _files(earlier.folder) == before


def test_a_disk_that_fails_during_the_move_does_not_cost_the_files_left(earlier, monkeypatch, capsys):
    """The sentence of the full disk would have a person delete the copy, which holds the rest."""
    move = staging.os.replace

    def full(source, target):
        if Path(target).name == "layers.json":
            raise OSError(28, "No space left on device")
        move(source, target)
    with monkeypatch.context() as during:
        during.setattr(staging.os, "replace", full)
        assert earlier() == 1
    out = capsys.readouterr().out
    assert f"{staging.folder(earlier.folder)} holds the rest: do not delete it" in out and "the disk is full" not in out
    assert "earlier" in _files(earlier.folder)["statistics/layers.json"]
    assert staging.complete(earlier.folder) and _files(earlier.folder)["statistics/layers.json"] == "this build"


def test_a_file_changed_after_an_interrupted_move_is_not_overwritten(earlier, monkeypatch, capsys):
    """A git pull, days later, before the next build."""
    import publish
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(staging, "complete", lambda folder: staging.to_move(folder).exists() and _stops())
        earlier()
    (earlier.folder / "statistics" / "layers.json").write_text('{"from a pull": {}}')
    listed = json.loads(staging.to_move(earlier.folder).read_text())
    listed["moved"]["loss-events/collection.json"] = [None, None]           # the name of the data is in it
    staging.to_move(earlier.folder).write_text(json.dumps(listed))
    before = _files(earlier.folder)
    monkeypatch.setattr(publish, "PROCESSED", earlier.folder)
    monkeypatch.setattr(publish, "assemble", _forbidden)
    assert earlier() == 1
    monkeypatch.setattr(sys, "argv", ["publish.py"])
    assert publish.main() == 3
    out = capsys.readouterr().out
    assert out.count(f"statistics/layers.json changed there since. Move {staging.folder(earlier.folder)} "
                     "somewhere else and run the same build again (its maps are of density-trend). ") == 2
    assert out.count("Keep it until that has worked") == 2 and "Delete" not in out
    assert _files(earlier.folder) == before
    staging.folder(earlier.folder).rename(earlier.folder.with_name("kept"))
    assert earlier() == 0, "what it says has to work"


def test_a_file_changed_after_it_was_moved_stops_the_rest_of_the_move(earlier, monkeypatch):
    """The new content is in the list too, so that a pull over a file already moved is seen."""
    replace, moved = staging.os.replace, []

    def stopped_after_three(source, target):
        replace(source, target)
        moved.append(Path(target))
        if len(moved) == 4:                                         # the list, and three files
            raise KeyboardInterrupt
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(staging.os, "replace", stopped_after_three)
        earlier()
    moved[-1].write_text("from a pull")
    before = _files(earlier.folder)
    with pytest.raises(staging.Edited, match=str(moved[-1].relative_to(earlier.folder))):
        staging.complete(earlier.folder)
    assert _files(earlier.folder) == before
    moved[-1].write_text("this build")
    assert staging.complete(earlier.folder)


def test_a_list_of_an_older_version_says_what_to_do(earlier, capsys):
    """It held one content of each file where there are two now, and ended in a traceback."""
    staging.start(earlier.folder)
    staging.to_move(earlier.folder).write_text(json.dumps({"gone": [], "moved": {
        "density-trend/tenerife.tif": "0a1b", "settlement-era-b/tenerife.tif": None, "statistics/layers.json": "2c3d",
        "catalog.json": "4e5f"}}))
    before = _files(earlier.folder)
    assert earlier() == 1
    out = capsys.readouterr().out
    assert ("its files moved: move that folder somewhere else and run the same build again "
            "(its maps are of density-trend, settlement-era-b)") in out
    assert "(no map was in it)" in staging._same_build({"moved": {"statistics/layers.json": []}})
    assert "Keep it until that has worked" in out
    staging.folder(earlier.folder).rename(earlier.folder.with_name("kept"))
    assert _files(earlier.folder) == before
    assert earlier() == 0, "what it says has to work"


def test_one_island_is_not_built_where_the_others_have_no_file(earlier, capsys):
    """In a new clone: the statistics of all islands are in git, and no raster is."""
    (earlier.folder / "statistics" / "layers.json").write_text(json.dumps({"density-trend": dict.fromkeys(ISLANDS, {})}))
    assert earlier(argv=["--layer", "density-trend", "--island", "La Palma"], build_one=_forbidden) == 1
    out = capsys.readouterr().out
    assert "REFUSED: density-trend is one map of all its islands" in out and "El Hierro, Fuerteventura" in out
    assert "Tenerife" not in out.split("no file here: ")[1].split(".")[0], "its file is there"
    assert "Build the whole layer: python scripts/build.py --layer density-trend --no-seam" in out
    assert earlier() == 0


def test_a_build_and_a_release_do_not_run_at_the_same_time(earlier, monkeypatch, capsys):
    import publish
    monkeypatch.setattr(publish, "PROCESSED", earlier.folder)
    monkeypatch.setattr(publish, "assemble", _forbidden)
    before = _files(earlier.folder)
    with staging.alone(earlier.folder):
        assert earlier() == 1
        monkeypatch.setattr(sys, "argv", ["publish.py"])
        assert publish.main() == 1
    assert _files(earlier.folder) == before
    assert earlier() == 0, "the lock goes with the process that held it"


def test_the_second_process_works_in_the_copy_and_holds_the_lock_too(tmp_path, monkeypatch):
    """If only the first process is killed, the second goes on for a while, and no other build
    may start beside it."""
    folder, script = tmp_path / "processed", tmp_path / "build.py"
    folder.mkdir()
    script.write_text("import time; from pathlib import Path; from sensisat import layers\n"
                      "Path(__file__).with_name('says').write_text(str(layers.PROCESSED))\n"
                      "while not Path(__file__).with_name('end').exists(): time.sleep(0.05)")
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.setattr(build, "PROCESSED", folder)
    monkeypatch.setattr(build, "__file__", str(script))
    monkeypatch.setattr(sys, "argv", ["build.py"])
    second = None
    try:
        with staging.alone(folder) as lock:
            second = Thread(target=build.work, args=[lock])
            second.start()
            while not (tmp_path / "says").exists() and second.is_alive():
                time.sleep(0.05)
        with pytest.raises(BlockingIOError), staging.alone(folder):
            pass
    finally:
        (tmp_path / "end").touch()                                  # it runs until it is told to end
        if second and second.is_alive():
            second.join()
    assert (tmp_path / "says").read_text() == str(staging.folder(folder))
    with staging.alone(folder):
        pass


# ---------------------------------------------------------------------------
# The building register has to be the accepted one (issue #70)
# ---------------------------------------------------------------------------

def _count(buildings: int, dated: int | None = None) -> dict:
    return {"buildings": buildings, "dated": buildings if dated is None else dated}


def _register(monkeypatch, now: dict, accepted: dict, tmp_path) -> Path:
    """The cadastre on disk and the accepted record, for Tenerife, as {municipality: counts}."""
    from sensisat.datasets import cadastre

    now = {code: n if isinstance(n, dict) else _count(n) for code, n in now.items()}
    accepted = {code: _count(n) for code, n in accepted.items()}
    record = tmp_path / "cadastre_buildings.json"
    record.write_text(json.dumps({"Tenerife": accepted, "La Palma": {"38037": _count(10)}}))
    monkeypatch.setattr(cadastre, "RECORD", record)
    monkeypatch.setattr(cadastre, "_check_archive", lambda code: None)
    monkeypatch.setattr(cadastre, "DEST", tmp_path / "register")
    monkeypatch.setattr(cadastre, "INDEX", tmp_path / "register" / "index.json")
    monkeypatch.setattr(cadastre, "build_index", dict)
    monkeypatch.setattr(cadastre, "unpack", lambda code: None)
    monkeypatch.setattr(cadastre, "codes_for", lambda island: sorted(now))
    monkeypatch.setattr(cadastre, "count_buildings", now.__getitem__)
    return record


def _forbidden(*args, **kwargs):
    raise AssertionError("the run went on")


def _built(monkeypatch, tmp_path, arguments) -> tuple[int, list]:
    """The exit code and every island file the run tried to build. Recorded, because the run
    catches an error raised in a layer build and goes on."""
    tried = []

    def build_one(layer, island):
        tried.append((layer, island))
        raise OSError("not built in this test")
    return _run_main(monkeypatch, tmp_path, argv=arguments, build_one=build_one), tried


def test_a_missing_town_stops_the_build_before_it_writes_anything(seam, monkeypatch, tmp_path, capsys):
    _register(monkeypatch, {"38023": 30_000}, {"38023": 30_000, "38038": 33_000}, tmp_path)
    before = _files(tmp_path)
    arguments = ["--layer", "loss-events", "--layer", "buildings-dated", "--island", "Tenerife"]
    assert _built(monkeypatch, tmp_path, arguments) == (1, [])
    out = capsys.readouterr().out
    assert "REFUSED: Tenerife: 38038 is GONE, with its 33,000 buildings" in out
    assert "build.py --accept-cadastre 38038 --island Tenerife\n" in out
    assert _files(tmp_path) == before


def test_a_register_that_cannot_be_read_stops_the_build(seam, monkeypatch, tmp_path, capsys):
    _register(monkeypatch, {"38023": 1}, {"38023": 1}, tmp_path)

    def broken(code):
        raise FileNotFoundError("38023 is cut short")
    monkeypatch.setattr("sensisat.datasets.cadastre.count_buildings", broken)
    assert _built(monkeypatch, tmp_path, ["--layer", "buildings-dated"]) == (1, [])
    assert "REFUSED: the building register is not complete" in capsys.readouterr().out


def test_the_accepted_register_is_built(seam, monkeypatch, tmp_path):
    """The control for the two tests above: they see a build when there is one."""
    _register(monkeypatch, {"38023": 5}, {"38023": 5}, tmp_path)
    _, built = _built(monkeypatch, tmp_path, ["--layer", "buildings-dated", "--island", "Tenerife"])
    assert built == [("buildings-dated", "Tenerife")]


@pytest.mark.parametrize("moment", ["right after it is checked", "while it is drawn"])
def test_a_register_replaced_while_the_build_runs_stops_it(seam, monkeypatch, tmp_path, capsys, moment):
    """The layer reads the files again after they were counted, so it could draw another reading."""
    from sensisat.datasets import cadastre
    count = cadastre.count_buildings
    _register(monkeypatch, {"38023": 1}, {"38023": 1}, tmp_path)
    monkeypatch.setattr(cadastre, "count_buildings", count)
    gml = cadastre._gml("38023")
    gml.parent.mkdir(parents=True)
    gml.write_text("<bu-ext2d:Building ><x:beginning>1990</gml:FeatureCollection>")
    check = build.refuse_changed_register

    def replace():
        time.sleep(0.02)                                            # some systems tell the time in steps of 4 ms
        gml.write_text(gml.read_text().replace("1990", "1991"))

    def checked(islands):
        refused = check(islands)
        if moment == "right after it is checked":
            replace()
        return refused

    def build_one(layer, island):
        if moment == "while it is drawn":
            replace()
        return {"layer": layer, "island": island, "gates": []}
    monkeypatch.setattr(build, "refuse_changed_register", checked)
    before = _files(tmp_path / "statistics")
    assert _run_main(monkeypatch, tmp_path, argv=["--layer", "buildings-dated", "--island", "Tenerife"],
                     build_one=build_one, write_mosaics=_forbidden) == 1
    assert "changed while the build ran: A.ES.SDGC.BU.38023.building.gml. Build again" in capsys.readouterr().out
    assert _files(tmp_path / "statistics") == before


def test_another_layer_does_not_ask_about_the_register(seam, monkeypatch, tmp_path):
    monkeypatch.setattr(build, "refuse_changed_register", _forbidden)
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path) == 0


def _accept(monkeypatch, tmp_path, *codes: str) -> int:
    return _run_main(monkeypatch, tmp_path, layer_steps=_forbidden,
                     argv=["--accept-cadastre", *codes, "--island", "Tenerife"])


def test_a_new_reading_is_accepted_on_purpose(seam, monkeypatch, tmp_path, capsys):
    """The ordinary changes together, and each town that lost many buildings by its own code."""
    now = {"38023": 30_100, "38038": 20_000, "38001": 90, "38002": 7}
    record = _register(monkeypatch, now, {"38023": 30_000, "38038": 33_000, "38001": 100}, tmp_path)
    before = record.read_text()
    assert _accept(monkeypatch, tmp_path) == 1
    out = capsys.readouterr().out
    assert "38038 had 33,000 buildings, 33,000 with a year, and has 20,000 buildings, 20,000 with a year" in out
    assert "38002 is new, with 7 buildings" in out
    assert "--accept-cadastre 38001 38038 --island Tenerife\n" in out

    # Naming one does not accept the other, and what it prints then is enough.
    assert _accept(monkeypatch, tmp_path, "38038") == 1
    assert record.read_text() == before
    assert "--accept-cadastre 38001 38038 --island Tenerife\n" in capsys.readouterr().out

    assert _accept(monkeypatch, tmp_path, "38001", "38038") == 0
    out = capsys.readouterr().out
    assert "`read`" in out and "`mosaic_name`" in out and "build.py --layer buildings-dated" in out
    assert "viewer/about-the-data.html and viewer/es/about-the-data.html" in out, "the page links the file by its name"
    assert "translation.py accept es/about-the-data.html" in out and "scripts/prune_r2.py: the old file in KEPT" in out
    import prune_r2
    assert prune_r2.KEPT, "the step names a list that is not there any more"
    assert json.loads(record.read_text()) == {"Tenerife": {code: _count(n) for code, n in now.items()},
                                              "La Palma": {"38037": _count(10)}}
    assert build.refuse_changed_register(["Tenerife"]) is False


def test_what_is_accepted_is_the_reading_that_was_shown(seam, monkeypatch, tmp_path, capsys):
    """And two commands at the same moment do not write over each other."""
    from sensisat.datasets import cadastre
    record = _register(monkeypatch, {"38023": 101}, {"38023": 100}, tmp_path)
    before = record.read_text()
    with staging.alone(build.PROCESSED):
        assert _accept(monkeypatch, tmp_path) == 1
    assert record.read_text() == before

    later = iter([_count(101), _count(102), _count(103)])
    monkeypatch.setattr(cadastre, "count_buildings", lambda code: next(later))
    assert _accept(monkeypatch, tmp_path) == 0
    assert "has 101 buildings" in capsys.readouterr().out
    assert json.loads(record.read_text())["Tenerife"] == {"38023": _count(101)}


@pytest.mark.parametrize("now, code", [(1050, 0), (951, 0), (949, 1), (_count(1000, 951), 0), (_count(1000, 949), 1),
                                       (_count(1000, 0), 1)],
                         ids=["more", "4.9 % fewer", "5.1 % fewer", "4.9 % of the years lost", "5.1 %", "every year lost"])
def test_a_fall_of_more_than_five_percent_must_be_named(seam, monkeypatch, tmp_path, now, code):
    """In the buildings, or in those with a year: a register that lost its years has as many
    buildings as before, and no other check would see it."""
    _register(monkeypatch, {"38023": now}, {"38023": 1000}, tmp_path)
    assert build.refuse_changed_register(["Tenerife"]) is True, "any difference stops the build"
    assert _accept(monkeypatch, tmp_path) == code


def test_a_new_municipality_is_a_difference_too(seam, monkeypatch, tmp_path, capsys):
    _register(monkeypatch, {"38023": 5, "38099": 5}, {"38023": 5}, tmp_path)
    assert build.refuse_changed_register(["Tenerife"]) is True
    assert "changed: Tenerife: 38099 is new" in capsys.readouterr().out
    assert _accept(monkeypatch, tmp_path) == 0


def test_the_command_names_only_the_islands_that_were_shown_and_can_be_pasted():
    assert build._accept_command({"35017"}, {"Gran Canaria", "Tenerife"}) == (
        "python scripts/build.py --accept-cadastre 35017 --island 'Gran Canaria' --island Tenerife")


def test_accepting_builds_nothing(seam, monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, tmp_path, argv=["--accept-cadastre", "--all"], layer_steps=_forbidden)
    assert "--accept-cadastre builds nothing, so it cannot be combined with --all" in capsys.readouterr().err


def test_when_every_layer_build_fails_the_run_says_so(seam, monkeypatch, tmp_path, capsys):
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, failing_builds=ISLANDS) == 1
    assert "INCOMPLETE: 8 layer build(s) FAILED: density-trend / El Hierro, " in capsys.readouterr().out


def _seam_only(monkeypatch, tmp_path, *arguments, **stubs) -> int:
    """`build.py --seam-only`, where any step that belongs to a layer build is an error."""
    def forbidden(*args, **kwargs):
        raise AssertionError("--seam-only ran a step of a layer build")
    return _run_main(monkeypatch, tmp_path, argv=["--seam-only", *arguments],
                     layer_steps=forbidden, **stubs)


def _files(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in folder.rglob("*") if p.is_file()}


def test_seam_only_writes_the_seam_and_the_sizes_and_builds_nothing(seam, monkeypatch, tmp_path):
    """The naming step is replaced here. In a real run another seam is another version of the
    data: it removes `index.json` and writes the catalogue again (test_data_version.py)."""
    others = {"index.json": "index", "catalog.json": "catalogue", "statistics/layers.json": "layers",
              "density-trend/tenerife.tif": "raster", "density-trend/archipelago.tif": "mosaic"}
    for name, text in others.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text)
    _measure(monkeypatch, evo30=999.0)
    synced = []
    assert _seam_only(monkeypatch, tmp_path, sync=lambda check: synced.append(check) or 0) == 0
    after = _files(tmp_path)
    assert {r["evo30"] for r in json.loads(after.pop("statistics/seam.json"))} == {999.0}
    assert after.pop("statistics/sizes.json") == '{"published_bytes": 0}'
    assert after == others
    assert synced == [False], "the documents quote the seam, so they are rewritten (check=False)"


def test_seam_only_measures_the_islands_asked_for(seam, monkeypatch, tmp_path):
    _measure(monkeypatch, evo30=999.0)
    assert _seam_only(monkeypatch, tmp_path, "--island", "Tenerife", "--island", "La Palma") == 0
    changed = {r["island"] for r in json.loads(seam.read_text()) if r != RECORDS[r["island"]]}
    assert changed == {"Tenerife", "La Palma"}


def test_seam_only_fails_when_a_measurement_or_the_figure_gate_does(seam, monkeypatch, tmp_path, capsys):
    _measure(monkeypatch, failing=ISLANDS)
    assert _seam_only(monkeypatch, tmp_path) == 1
    assert seam.read_text() == TRACKED
    assert "the seam measurement FAILED for El Hierro" in capsys.readouterr().out
    _measure(monkeypatch)
    assert _seam_only(monkeypatch, tmp_path, figure_gate=1) == 4


@pytest.mark.parametrize("arguments", [["--seam-only"], ["--layer", "density-trend"], ["--catalog-only"]],
                         ids=lambda a: a[0])
def test_the_recorded_sizes_survive_a_run_without_every_raster(
        seam, monkeypatch, tmp_path, capsys, arguments):
    """sizes.json is tracked and the rasters are not, so a clone holding some of them
    would record the weight of those as the size of the release."""
    sizes = tmp_path / "statistics" / "sizes.json"
    sizes.write_text("the release")
    (tmp_path / "statistics" / "layers.json").write_text("{}")
    _measure(monkeypatch)
    missing = [f"loss-events/{build.catalog.mosaic_file('loss-events')}"]
    assert _run_main(monkeypatch, tmp_path, argv=arguments, missing=missing) == 1
    assert sizes.read_text() == "the release"
    assert ("INCOMPLETE: sizes.json was left alone, because 1 published raster(s) are not on disk "
            f"to be measured: {missing[0]}") in capsys.readouterr().out


def test_a_catalogue_does_not_leave_out_a_layer_that_has_statistics(seam, monkeypatch, tmp_path, capsys):
    """Its files are not here, so it had no entry, no file to check, and no check that failed."""
    (tmp_path / "statistics" / "layers.json").write_text(json.dumps({"loss-events": {i: {} for i in ISLANDS}}))
    _measure(monkeypatch)

    def forbidden(*args):
        raise AssertionError("a catalogue without the layer was written")
    assert _run_main(monkeypatch, tmp_path, argv=["--catalog-only"], write_catalog=forbidden) == 1
    assert "REFUSED: loss-events is one map of all its islands" in capsys.readouterr().out


def _building_files(folder: Path, *, old: tuple[str, ...]) -> None:
    """The building layer's island files: 5 m and one band, or as they were before (10 m
    and two bands) for the islands in `old`."""
    import numpy as np

    from sensisat.grid import for_island, split
    from sensisat.raster import write_cog

    for island in ISLANDS:
        grid = for_island(island)[0], (16, 16)
        transform, shape = grid if island in old else split(*grid, 2)
        data = np.ones((2, *shape) if island in old else shape, "uint8")
        write_cog(folder / "buildings-dated" / f"{island.lower().replace(' ', '-')}.tif", data, transform, "EPSG:4326")


@pytest.mark.parametrize("arguments", [["--catalog-only"], ["--layer", "buildings-dated", "--island", "Tenerife"],
                                       ["--layer", "loss-events"]],
                         ids=lambda a: " ".join(a))
def test_files_of_an_earlier_version_stop_the_run_before_it_writes(seam, monkeypatch, tmp_path, capsys, arguments):
    """The island files are not in git, so a checkout can hold the 10 m ones beside the 5 m
    code. A catalogue-only run would have joined them into the new file."""
    _building_files(tmp_path, old=tuple(ISLANDS))
    (tmp_path / "statistics" / "layers.json").write_text("{}")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def forbidden(*args, **kwargs):
        raise AssertionError("the run went on")
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, argv=arguments, layer_steps=forbidden) == 1
    out = capsys.readouterr().out
    assert "REFUSED: buildings-dated/" in out and "2 band(s)" in out
    assert "python scripts/build.py --all" in out
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_rebuilding_every_island_of_the_layer_is_not_stopped_by_its_old_files(seam, monkeypatch, tmp_path):
    """It is the command the refusal names, so it has to work."""
    _building_files(tmp_path, old=tuple(ISLANDS))
    assert build.files_of_another_version({("buildings-dated", i) for i in ISLANDS}) == []
    _building_files(tmp_path, old=("Tenerife",))
    assert [w.split(" has ")[0] for w in build.files_of_another_version(set())] == ["buildings-dated/tenerife.tif"]


def test_the_mosaic_step_refuses_old_island_files_by_itself(seam, tmp_path):
    _building_files(tmp_path, old=("La Palma",))
    written, gates = build.write_mosaics([{"layer": "buildings-dated"}], {})
    assert written == [] and not (tmp_path / "buildings-dated" / build.catalog.mosaic_file("buildings-dated")).exists()
    assert len(gates) == 1 and not gates[0].passed and "la-palma.tif has 2 band(s)" in gates[0].detail


def test_the_build_reads_the_labels_of_the_file_it_has_just_joined(seam, monkeypatch, tmp_path):
    """The check existed for a mosaic made in its own test, and nothing proved that a build asks
    it (issue #77). Here the island files name the measure the building layer had by mistake."""
    import numpy as np

    from sensisat.grid import for_island, split

    spec, island = build.layers.LAYERS["buildings-dated"], "La Graciosa"
    transform = split(*for_island(island), 2)[0]
    path = tmp_path / "buildings-dated" / f"{build.catalog._slug(island)}.tif"     # one island: a small file
    for measure, passes in ((spec.measure, True), ("extent", False)):
        build.write_cog(path, np.ones((32, 32), "uint8"), transform, "EPSG:4326", tags=build.layers.file_labels(
            "buildings-dated", island, {}) | {"sensisat_measure": measure})
        _, gates = build.write_mosaics([{"layer": "buildings-dated"}], {"buildings-dated": {island: {}}})
        (labels,) = [g for g in gates if g.gate == "labels"]
        assert labels.passed is passes, labels.detail
    # An island with statistics and no file is missing from the map, whatever its area.
    build.write_cog(path, np.ones((32, 32), "uint8"), transform, "EPSG:4326",
                    tags=build.layers.file_labels("buildings-dated", island, {}))
    _, gates = build.write_mosaics([{"layer": "buildings-dated"}], {"buildings-dated": {island: {}, "Tenerife": {}}})
    assert not next(g for g in gates if g.gate == "labels").passed


@pytest.mark.needs_rasters
def test_every_island_file_on_disk_is_what_its_layer_declares(monkeypatch):
    """`bands`, `resolution_m` and `native_pixel_deg` of every layer, against real files."""
    assert build.files_of_another_version(set()) == []


def test_missing_rasters_names_each_published_file_that_is_not_there(seam, tmp_path):
    wanted = [f"{name}/{spec.mosaic_name}.tif" for name, spec in build.layers.LAYERS.items()]
    assert sorted(build._missing_rasters()) == sorted(wanted)
    for name in wanted:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).touch()
    assert build._missing_rasters() == []
    (tmp_path / "density-current" / build.catalog.mosaic_file("density-current")).unlink()
    assert build._missing_rasters() == [f"density-current/{build.catalog.mosaic_file('density-current')}"]


def test_a_document_sync_that_returns_an_error_is_reported(seam, monkeypatch, tmp_path, capsys):
    """`sync_docs.run` returns cog's exit code; only an exception used to be noticed."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, sync=lambda check: 1) == 4
    out = capsys.readouterr().out
    assert "the documents could not be synced" in out and "FIGURE GATE FAILED" not in out


@pytest.mark.parametrize("flags", [["--all"], ["--layer", "density-trend"],
                                   ["--no-seam"], ["--catalog-only"]], ids=lambda f: f[0])
def test_seam_only_refuses_flags_that_ask_for_something_else(seam, monkeypatch, tmp_path, capsys, flags):
    _measure(monkeypatch, evo30=999.0)
    with pytest.raises(SystemExit) as stopped:
        _seam_only(monkeypatch, tmp_path, *flags)
    assert stopped.value.code == 2                      # argparse's code for a wrong command line
    assert f"cannot be combined with {flags[0]}" in capsys.readouterr().err
    assert _files(tmp_path) == {"statistics/seam.json": TRACKED}


def test_the_documents_are_not_touched_by_a_build_that_changed_nothing(seam, monkeypatch, tmp_path):
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, gate_passes=False, sync=_forbidden) == 2


def test_every_failure_after_the_change_is_named_and_the_lowest_code_wins(seam, monkeypatch, tmp_path, capsys):
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, missing=["loss-events/archipelago.tif"], figure_gate=1) == 1
    ending = capsys.readouterr().out.split("Built into")[1]
    assert "INCOMPLETE: sizes.json was left alone" in ending and "FIGURE GATE FAILED" in ending and "exit 1" in ending


@pytest.mark.parametrize("left_out", [ISLANDS, ["Gran Canaria"]], ids=["all", "one main island"])
def test_an_incomplete_seam_file_is_a_clear_error(monkeypatch, left_out):
    """Without Gran Canaria the range was stated over the four main islands left."""
    from sensisat import facts

    records = [r for i, r in RECORDS.items() if i not in left_out]
    monkeypatch.setattr(facts, "seam", lambda: records)
    with pytest.raises(ValueError, match=rf"seam\.json has {len(records)} records for 8 islands"):
        facts.seam_drop_range()


def test_the_build_checks_empty_ground_for_exactly_the_layers_that_claim_buildings(monkeypatch):
    """Which layers reach the check is decided in `run_gates`. It once asked for measure
    "extent", so renaming a measure dropped a layer from the check without a word (#71)."""
    from types import SimpleNamespace

    import numpy as np

    from sensisat import layers

    asked = []
    for name in dir(build.qa):
        if callable(getattr(build.qa, name)) and not name.startswith("_") and name.islower():
            monkeypatch.setattr(build.qa, name, lambda *a, **k: None)
    monkeypatch.setattr(build.qa, "negative_control", lambda layer, *a: asked.append(layer))
    built = SimpleNamespace(data=np.zeros((2, 2), "uint8"), transform=None, nodata=0,
                            properties={"change_km2": {label: {} for _, label in layers.LOSS_PERIODS}})
    for spec in layers.LAYERS.values():
        try:
            build.run_gates(spec, "Tenerife", built, None, 0.0)
        except (KeyError, TypeError, IndexError):
            pass                                  # a later gate that needs real data
    assert asked == ["buildings-dated", "settlement-era-a", "settlement-era-b"]
