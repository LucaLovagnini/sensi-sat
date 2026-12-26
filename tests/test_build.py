"""What `scripts/build.py` does when part of a build fails.

The seam is the jump in measured extent at 2015/2016, where one satellite product ends
and the next begins; `statistics/seam.json` holds one record per island. That file is
tracked in git, and measuring it needs satellite files this suite does not have. So
the measurement is replaced here and every write goes to a temporary folder: these
tests are about which records survive, not about the numbers in them.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest
from rasterio.transform import Affine

from sensisat import half_made, qa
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


def test_a_write_that_stops_halfway_leaves_the_old_file(seam, monkeypatch):
    """Ctrl-C while writing. `write_text` had already emptied the file by then."""
    _measure(monkeypatch, evo30=999.0)
    real = Path.write_text

    def interrupted(path, text, *args, **kwargs):
        real(path, text[:100], *args, **kwargs)
        raise KeyboardInterrupt
    monkeypatch.setattr(Path, "write_text", interrupted)
    with pytest.raises(KeyboardInterrupt):
        build.write_seam(ISLANDS)
    assert seam.read_text() == TRACKED
    assert [p.name for p in seam.parent.iterdir()] == ["seam.json"], "a half-written file would be published"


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
              write_mosaics=lambda records, stats: ([], [])) -> int:
    """`main()` for one layer on every island, with every step that needs rasters or
    rewrites documents replaced. Each step passes unless a test says otherwise, so only
    the failure under test can make the exit code non-zero. `argv` replaces the whole
    command line, and `layer_steps` replaces every step of a layer build."""
    import sync_docs

    layer = "density-trend"          # not on the shared 10 m grid, so no alignment gate
    assert build.layers.LAYERS[layer].resolution_m != 10

    def one(name, island, replacing):
        if island in failing_builds:
            raise OSError("the satellite source is offline")
        replacing()
        return {"layer": name, "island": island, "gates": []}

    def gate(_path):
        return qa.Gate("stub", layer, "archipelago", gate_passes, 1.0, "stub")

    def write_sizes():
        sizes = tmp_path / "statistics" / "sizes.json"
        sizes.write_text('{"published_bytes": 0}')
        return sizes

    steps = {"build_one": build_one or one, "write_statistics": write_statistics or (lambda records: {}),
             "write_mosaics": write_mosaics,
             "write_catalog": lambda stats: tmp_path / "catalog.json"}
    for name, step in steps.items():
        monkeypatch.setattr(build, name, layer_steps or step)
    monkeypatch.setattr(build, "write_sizes", write_sizes)
    monkeypatch.setattr(build, "_missing_rasters", lambda: list(missing))
    monkeypatch.setattr(build.qa, "stac_valid", gate)
    monkeypatch.setattr(build.qa, "assets_resolve", gate)
    monkeypatch.setattr(sync_docs, "run", sync)
    monkeypatch.setattr(sync_docs, "figure_gate", lambda: figure_gate)
    monkeypatch.setattr(sys, "argv", ["build.py", *(argv or ["--layer", layer, *arguments])])
    return build.main()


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
    assert "To measure the seam again: python scripts/build.py --seam-only" in out
    assert seam.read_text() == TRACKED


def test_a_failed_layer_build_makes_the_exit_code_non_zero_by_itself(
        seam, monkeypatch, tmp_path, capsys):
    """No gate fails, because gates only run on what was built. The run used to exit 0
    here, with the older island file inside a freshly assembled mosaic."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, failing_builds=["Tenerife"], write_mosaics=_forbidden) == 1
    out = capsys.readouterr().out
    assert "INCOMPLETE: 1 layer build(s) FAILED: density-trend / Tenerife." in out
    assert "INCOMPLETE: density-trend is half made: Tenerife still from an earlier build" in out


@pytest.mark.parametrize("slip, kept", [(0, True), (1, False)], ids=["nested", "one-pixel-off"])
def test_the_building_layer_built_alone_is_still_held_to_the_shared_grid(island_build, monkeypatch, slip, kept):
    """The alignment check compares the layers built together. The 5 m layer has no other
    layer like it, and is usually built alone, so it needs a check of its own."""
    folder, built = island_build
    moved = dataclasses.replace(built, transform=built.transform * Affine.translation(slip, 0))
    monkeypatch.setattr(build.layers, "build", lambda layer, island: moved)
    record = build.build_one("buildings-dated", "La Graciosa")
    assert [g.passed for g in record["gates"] if g.gate == "grid-alignment"] == [kept]
    assert (folder / "la-graciosa.tif").exists() == kept


def test_an_unreadable_seam_file_does_not_stop_the_steps_after_it(seam, monkeypatch, tmp_path, capsys):
    """By then the statistics are rewritten and index.json is gone. A traceback here
    skipped the sizes, the documents and the figure gate, on every run until someone
    repaired the file. The document sync reads seam.json too, and fails with it."""
    seam.write_text(TRACKED[:300])
    _measure(monkeypatch, failing=["Tenerife"])

    def sync(check):
        json.loads(seam.read_text())
    assert _run_main(monkeypatch, tmp_path, sync=sync, figure_gate=1) == 1
    out = capsys.readouterr().out
    assert (tmp_path / "statistics" / "sizes.json").exists()
    assert "seam.json is unreadable and was left alone" in out
    assert "the documents could not be synced" in out
    assert "the FIGURE GATE FAILED" in out


def test_an_islands_statistics_are_written_as_soon_as_it_is_built(seam, monkeypatch, tmp_path):
    """And the index is a copy of the statistics, so it goes the moment they change. The layer
    from 2016 comes first, because the one to 2015 is drawn from its files."""
    from types import SimpleNamespace

    from sensisat.grid import for_island

    _measure(monkeypatch)
    (tmp_path / "index.json").write_text("{}")
    steps = []

    def build_one(name, island, replacing):
        replacing()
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
    assert steps == [("settlement-era-b", True), ("written", {"settlement-era-b"}),
                     ("settlement-era-a", False), ("written", {"settlement-era-a"})]


# ---------------------------------------------------------------------------
# An island file and its statistics stay together (issues #58 and #70)
# ---------------------------------------------------------------------------

@pytest.fixture
def island_build(seam, tmp_path, monkeypatch):
    """`build_one` for the building layer of La Graciosa, on its real grid but with one block
    of buildings. Returns the layer's folder and the array, which a test may spoil."""
    import numpy as np

    from sensisat.grid import for_island, split

    transform, shape = split(*for_island("La Graciosa"), 2)
    years = np.zeros(shape, "uint8")
    years[400:500, 400:500] = 91                                                      # 1990
    built = build.layers.Built(data=years, transform=transform, crs="EPSG:4326", band_descriptions=["year"],
                               properties={"extent_by_year": build.layers.extent_by_year(years, transform)})
    monkeypatch.setattr(build.layers, "build", lambda layer, island: built)
    monkeypatch.setattr(build, "per_zone", lambda *a: None)
    # It reads the protected areas, which are not in git.
    monkeypatch.setattr(build.qa, "negative_control", lambda *a: qa.Gate("x", *a[:2], True, None, "", skipped=True))
    return tmp_path / "buildings-dated", built


def test_an_island_file_that_passes_takes_its_name_and_leaves_nothing_else(island_build):
    folder, built = island_build
    record = build.build_one("buildings-dated", "La Graciosa")
    assert build.failures(record["gates"]) == []
    assert [p.name for p in folder.iterdir()] == ["la-graciosa.tif"]
    assert qa.readback(folder / "la-graciosa.tif", built.data, "x", "y", nodata=0).passed


def test_the_record_is_written_before_the_file_is_replaced_and_only_then(island_build, monkeypatch):
    """After it, a build killed between the two would leave a new file that no record knows."""
    folder, _ = island_build
    folder.mkdir()
    (folder / "la-graciosa.tif").write_text("the earlier one")
    seen = []
    build.build_one("buildings-dated", "La Graciosa",
                    lambda: seen.append((folder / "la-graciosa.tif").read_text()))
    assert seen == ["the earlier one"]
    monkeypatch.setattr(build.qa, "growth_only", lambda *a: qa.Gate("growth", "x", "y", False, 1.0, "none"))
    build.build_one("buildings-dated", "La Graciosa", _forbidden)


@pytest.mark.parametrize("trouble", ["a gate fails", "the statistics fail", "stopped by hand"])
def test_an_island_file_that_is_not_checked_does_not_replace_the_good_one(island_build, monkeypatch, trouble):
    folder, _ = island_build
    folder.mkdir()
    (folder / "la-graciosa.tif").write_text("the good one")
    if trouble == "a gate fails":
        monkeypatch.setattr(build.qa, "growth_only", lambda *a: qa.Gate("growth", "x", "y", False, 1.0, "none"))
        assert len(build.failures(build.build_one("buildings-dated", "La Graciosa")["gates"])) == 1
    else:
        error = KeyboardInterrupt if trouble == "stopped by hand" else OSError

        def fails(*args):
            raise error
        monkeypatch.setattr(build, "per_zone", fails)
        with pytest.raises(error):
            build.build_one("buildings-dated", "La Graciosa")
    assert _files(folder) == {"la-graciosa.tif": "the good one"}


def test_an_island_that_fails_a_gate_keeps_its_earlier_statistics(seam, monkeypatch, tmp_path, capsys):
    """Its file is the earlier one, so the statistics must be too."""
    _measure(monkeypatch)
    written = []

    def build_one(name, island, replacing):
        gate = qa.Gate("read-back", name, island, island != "Tenerife", 1.0, "file == array")
        if gate.passed:
            replacing()
        return {"layer": name, "island": island, "gates": [gate]}
    assert _run_main(monkeypatch, tmp_path, build_one=build_one,
                     write_statistics=lambda records: written.extend(r["island"] for r in records) or {}) == 1
    assert written == ISLANDS[:-1]
    assert "Tenerife       NOT KEPT, it failed read-back" in capsys.readouterr().out


def _record(island, headline, properties):
    from types import SimpleNamespace
    return {"layer": "buildings-dated", "island": island, "headline_km2": headline, "MiB": 1.0,
            "built": SimpleNamespace(properties=properties), "statistics": None}


def test_a_statistics_write_that_stops_halfway_leaves_the_old_file(seam, monkeypatch):
    path = seam.with_name("layers.json")
    build.write_statistics([_record("Tenerife", 1.0, {})])
    before, real = path.read_text(), Path.write_text

    def interrupted(path, text, *args, **kwargs):
        real(path, text[:20], *args, **kwargs)
        raise KeyboardInterrupt
    monkeypatch.setattr(Path, "write_text", interrupted)
    with pytest.raises(KeyboardInterrupt):
        build.write_statistics([_record("Tenerife", 2.0, {})])
    assert path.read_text() == before
    assert sorted(p.name for p in seam.parent.iterdir()) == ["layers.json", "seam.json"]


# ---------------------------------------------------------------------------
# A layer with islands of two builds (issue #58, sensisat/half_made.py)
# ---------------------------------------------------------------------------

LAYER = "settlement-era-b"
ONE = ["--layer", LAYER, "--no-seam"]


@pytest.fixture
def builds(seam, tmp_path, monkeypatch):
    """`run(*arguments, stop=island, offline=islands)`: a build whose island files are lines of
    text, stopped by hand when it reaches `stop`. Every file is there from an earlier build.
    Returns the exit code (None if stopped), the islands it built and the layers it joined."""
    from types import SimpleNamespace

    from sensisat.grid import for_island

    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / "register.zip").write_text("the first reading")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "build.py").write_text("the code")
    monkeypatch.setattr(half_made, "ROOT", tmp_path)
    monkeypatch.setattr(half_made, "RAW", tmp_path / "inputs")
    monkeypatch.setattr(half_made, "ZONES", tmp_path / "zones")
    monkeypatch.setattr(build.qa, "fits_layer", lambda path, spec: None)
    monkeypatch.setattr(build.qa, "grid_alignment", lambda island, grids: [])
    (tmp_path / "statistics" / "layers.json").write_text("{}")
    for layer in (LAYER, "settlement-era-a"):
        for island in ISLANDS:
            build.island_file(layer, island).parent.mkdir(exist_ok=True)
            build.island_file(layer, island).write_text("an earlier build")

    def run(*arguments, stop=None, offline=(), join_gates=()):
        built, joined = [], []

        def build_one(layer, island, replacing):
            if island in offline:
                raise OSError("the satellite source is offline")
            if island == stop:
                raise KeyboardInterrupt
            replacing()
            build.island_file(layer, island).write_text("this build")
            built.append(island)
            transform, shape = for_island(island)
            return {"layer": layer, "island": island, "gates": [],
                    "built": SimpleNamespace(transform=transform, data=SimpleNamespace(shape=shape))}

        def join(records, stats):
            if stop == "the mosaics":
                raise KeyboardInterrupt
            joined.extend(r["layer"] for r in records)
            return [], list(join_gates)
        try:
            code = _run_main(monkeypatch, tmp_path, argv=list(arguments), build_one=build_one, write_mosaics=join)
        except KeyboardInterrupt:
            code = None
        return code, built, joined
    return run


def test_a_stopped_build_is_finished_and_nothing_of_the_one_before_is_left(builds, capsys):
    """The islands it had not reached hold an earlier file that agrees with its own earlier
    statistics, so they used to be passed over: two readings in one map, and exit 0."""
    assert builds(*ONE, stop="Lanzarote") == (None, ISLANDS[:6], [])
    assert builds(*ONE, "--skip-existing") == (0, ISLANDS[6:], [LAYER])
    assert {build.island_file(LAYER, i).read_text() for i in ISLANDS} == {"this build"}
    assert half_made.recorded(build.PROCESSED) == {}


@pytest.mark.parametrize("again", [ONE, [*ONE, "--skip-existing"]], ids=["in full", "finishing"])
def test_a_layer_stays_half_made_when_the_next_try_fails(builds, capsys, again):
    """Stopped after El Hierro and tried again with the source offline: the record went, and
    `--catalog-only` joined one new island and seven old ones, with every gate passing."""
    builds(*ONE, stop="Fuerteventura")
    assert builds(*again, offline=ISLANDS) == (1, [], [])
    capsys.readouterr()
    assert builds("--catalog-only") == (1, [], [])
    assert (f"REFUSED: {LAYER} is half made: {', '.join(ISLANDS[1:])} still from an earlier build. Finish it with "
            f"python scripts/build.py --layer {LAYER} --no-seam --skip-existing\n") in capsys.readouterr().out
    assert builds(*ONE, "--skip-existing") == (0, ISLANDS[1:], [LAYER])


def test_a_build_that_replaced_nothing_leaves_no_record(builds):
    """`--all` stopped at 0 of 56 files used to block every other build."""
    assert builds(*ONE, stop=ISLANDS[0]) == (None, [], [])
    assert half_made.recorded(build.PROCESSED) == {}


def test_another_layer_is_built_and_joined_but_not_the_catalogue(builds, monkeypatch, capsys):
    builds(*ONE, stop="Lanzarote")
    other = ["--layer", "settlement-era-a", "--no-seam"]
    assert builds(*other) == (1, ISLANDS, ["settlement-era-a"])
    assert f"INCOMPLETE: {LAYER} is half made: Lanzarote, Tenerife still" in capsys.readouterr().out
    # Finishing the first one puts both in the catalogue.
    assert builds(*ONE, "--skip-existing") == (0, ISLANDS[6:], ["settlement-era-a", LAYER])
    assert half_made.recorded(build.PROCESSED) == {}


def test_a_build_stopped_before_its_mosaics_is_joined_later(builds):
    """Its islands are whole, so any run that joins may do it."""
    assert builds(*ONE, stop="the mosaics") == (None, ISLANDS, [])
    assert half_made.recorded(build.PROCESSED) == {LAYER: []}
    assert builds(*ONE, "--skip-existing") == (0, [], [LAYER])
    builds(*ONE, stop="the mosaics")
    assert builds("--catalog-only")[0] == 0
    assert half_made.recorded(build.PROCESSED) == {}


def test_a_map_that_fails_its_checks_is_not_ready_until_the_layer_is_built_again(builds):
    """Old statistics put back by git, say: the check of the map against them sees it."""
    bad = [qa.Gate("statistics", LAYER, "archipelago", False, 1.0, "mosaic areas == summed statistics")]
    assert builds(*ONE, join_gates=bad)[0] == 2
    assert half_made.recorded(build.PROCESSED) == {LAYER: []}
    assert builds(*ONE) == (0, ISLANDS, [LAYER])
    assert half_made.recorded(build.PROCESSED) == {}


@pytest.mark.parametrize("change, said", [("inputs/register.zip", "inputs/register.zip"), ("scripts/build.py", "the code"),
                                          (f"{LAYER}/half-made.json~", "which cannot be read")])
def test_a_build_is_not_finished_from_other_inputs_or_code(builds, tmp_path, capsys, change, said):
    """Or when its record is cut short. All of it is made again, and the reason is said."""
    builds(*ONE, stop="Lanzarote")
    (tmp_path / change).write_text("")
    assert builds(*ONE, "--skip-existing", stop="La Palma")[1] == ISLANDS[:5]
    out = capsys.readouterr().out
    assert said in out and "Building all of it again" in out
    # And what the first build made no longer counts.
    assert half_made.recorded(build.PROCESSED) == {LAYER: ISLANDS[5:]}


def test_an_input_the_build_downloads_does_not_stop_it_from_being_finished(builds, tmp_path):
    builds(*ONE, stop="Lanzarote")
    (tmp_path / "inputs" / "another.tif").write_text("downloaded")
    assert builds(*ONE, "--skip-existing")[1] == ISLANDS[6:]


def test_building_some_islands_does_not_finish_the_others(builds, capsys):
    builds(*ONE, stop="Fuerteventura")
    assert builds(*ONE, "--island", "Tenerife") == (1, ["Tenerife"], [])
    assert half_made.recorded(build.PROCESSED) == {LAYER: ISLANDS[1:-1]}


def test_without_a_stopped_build_everything_asked_for_is_built(builds):
    assert builds(*ONE, "--skip-existing") == (0, ISLANDS, [LAYER])


def test_the_command_to_finish_names_the_islands_that_were_asked_for(builds):
    builds(*ONE, "--island", "La Palma", "--island", "Tenerife", stop="Tenerife")
    assert half_made.unfinished(build.PROCESSED)[LAYER].endswith(
        f"--layer {LAYER} --island 'La Palma' --island 'Tenerife' --no-seam --skip-existing")


def test_two_builds_do_not_run_at_the_same_time(builds, capsys):
    import fcntl
    import os
    other = os.open(build.PROCESSED, os.O_RDONLY)
    fcntl.flock(other, fcntl.LOCK_EX)
    assert builds(*ONE) == (1, [], [])
    assert "another build is running here" in capsys.readouterr().out
    os.close(other)                                 # as when that process ends, however it does
    assert builds(*ONE)[0] == 0


@pytest.mark.parametrize("missing, said", [(ISLANDS[1:], "is half made"), ([], "is built and not joined")])
def test_nothing_is_published_while_a_layer_waits(builds, monkeypatch, tmp_path, capsys, missing, said):
    import publish
    (tmp_path / "catalog.json").write_text("{}")
    half_made.begin(tmp_path, LAYER, ISLANDS, half_made.made_from())
    for island in set(ISLANDS) - set(missing):
        half_made.done(tmp_path, LAYER, island)
    monkeypatch.setattr(publish, "PROCESSED", tmp_path)
    monkeypatch.setattr(publish, "build_bundle", _forbidden)
    monkeypatch.setattr(sys, "argv", ["publish.py"])
    assert publish.main() == 3
    assert f"{LAYER} {said}" in capsys.readouterr().out
    assert build.catalog.is_local_clutter(half_made.path(tmp_path, LAYER).name)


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

    def build_one(layer, island, replacing):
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
    assert json.loads(record.read_text()) == {"Tenerife": {code: _count(n) for code, n in now.items()},
                                              "La Palma": {"38037": _count(10)}}
    assert build.refuse_changed_register(["Tenerife"]) is False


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


def test_when_nothing_is_built_the_rest_is_not_touched(seam, monkeypatch, tmp_path, capsys):
    _measure(monkeypatch, evo30=999.0)
    assert _run_main(monkeypatch, tmp_path, failing_builds=ISLANDS, write_mosaics=_forbidden) == 1
    assert seam.read_text() == TRACKED
    out = capsys.readouterr().out
    assert "nothing built" in out and "were not updated" in out and "--seam-only" in out


def _seam_only(monkeypatch, tmp_path, *arguments, **stubs) -> int:
    """`build.py --seam-only`, where any step that belongs to a layer build is an error."""
    def forbidden(*args, **kwargs):
        raise AssertionError("--seam-only ran a step of a layer build")
    return _run_main(monkeypatch, tmp_path, argv=["--seam-only", *arguments],
                     layer_steps=forbidden, **stubs)


def _files(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in folder.rglob("*") if p.is_file()}


def test_seam_only_writes_the_seam_and_the_sizes_and_nothing_else(seam, monkeypatch, tmp_path):
    """`index.json` stays too: it copies layers.json, which does not change here, and
    holds nothing from the seam, so unlike after a layer build it is not stale."""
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
    assert "To measure the seam again: python scripts/build.py --seam-only" in capsys.readouterr().out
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
        _, gates = build.write_mosaics([{"layer": "buildings-dated"}], {})
        (labels,) = [g for g in gates if g.gate == "labels"]
        assert labels.passed is passes, labels.detail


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


@pytest.mark.parametrize("flags", [["--all"], ["--layer", "density-trend"], ["--skip-existing"],
                                   ["--no-seam"], ["--catalog-only"]], ids=lambda f: f[0])
def test_seam_only_refuses_flags_that_ask_for_something_else(seam, monkeypatch, tmp_path, capsys, flags):
    _measure(monkeypatch, evo30=999.0)
    with pytest.raises(SystemExit) as stopped:
        _seam_only(monkeypatch, tmp_path, *flags)
    assert stopped.value.code == 2                      # argparse's code for a wrong command line
    assert f"cannot be combined with {flags[0]}" in capsys.readouterr().err
    assert _files(tmp_path) == {"statistics/seam.json": TRACKED}


@pytest.mark.parametrize("seam_fails, gate_passes, figure_gate, code", [
    (True, False, 1, 1), (False, False, 1, 2), (False, True, 1, 4), (True, True, 1, 1)])
def test_every_failure_is_named_and_the_lowest_code_wins(
        seam, monkeypatch, tmp_path, capsys, seam_fails, gate_passes, figure_gate, code):
    _measure(monkeypatch, failing=["Tenerife"] if seam_fails else [])
    assert _run_main(monkeypatch, tmp_path, gate_passes=gate_passes, figure_gate=figure_gate) == code
    ending = capsys.readouterr().out.split("Built into")[1]
    assert ("seam measurement FAILED" in ending) == seam_fails
    assert ("2 QA gate(s) FAILED" in ending) == (not gate_passes)
    assert "FIGURE GATE FAILED" in ending
    assert f"exit {code}" in ending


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
