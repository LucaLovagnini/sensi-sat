"""What `scripts/build.py` does when part of a build fails.

The seam is the jump in measured extent at 2015/2016, where one satellite product ends
and the next begins; `statistics/seam.json` holds one record per island. That file is
tracked in git, and measuring it needs satellite files this suite does not have. So
the measurement is replaced here and every write goes to a temporary folder: these
tests are about which records survive, not about the numbers in them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from sensisat import qa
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


def _run_main(monkeypatch, tmp_path, *arguments, failing_builds=(), skipped=False,
              gate_passes=True, figure_gate=0, sync=lambda check: 0, argv=None,
              layer_steps=None, missing=(), build_one=None, write_statistics=None) -> int:
    """`main()` for one layer on every island, with every step that needs rasters or
    rewrites documents replaced. Each step passes unless a test says otherwise, so only
    the failure under test can make the exit code non-zero. `argv` replaces the whole
    command line, and `layer_steps` replaces every step of a layer build."""
    import sync_docs

    layer = "density-trend"          # not on the shared 10 m grid, so no alignment gate
    assert build.layers.LAYERS[layer].resolution_m != 10

    def one(name, island, *, skip_existing=False):
        if island in failing_builds:
            raise OSError("the satellite source is offline")
        return None if skipped else {"layer": name, "island": island, "gates": []}

    def gate(_path):
        return qa.Gate("stub", layer, "archipelago", gate_passes, 1.0, "stub")

    def write_sizes():
        sizes = tmp_path / "statistics" / "sizes.json"
        sizes.write_text('{"published_bytes": 0}')
        return sizes

    steps = {"build_one": build_one or one, "write_statistics": write_statistics or (lambda records: {}),
             "write_mosaics": lambda records, stats: ([], []),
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
    """Every gate passes, because gates only run on what was built. The run used to
    exit 0 here, with the older island file inside a freshly assembled mosaic."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, failing_builds=["Tenerife"]) == 1
    out = capsys.readouterr().out
    assert "2/2 gates passed" in out
    assert "INCOMPLETE: 1 layer build(s) FAILED: density-trend / Tenerife." in out


@pytest.mark.parametrize("slip, code", [(0, 0), (1, 2)], ids=["nested", "one-pixel-off"])
def test_the_building_layer_built_alone_is_still_held_to_the_shared_grid(
        seam, monkeypatch, tmp_path, capsys, slip, code):
    """The alignment check used to compare the layers built together. The 5 m layer has no
    other layer like it, and is usually built alone, so it needs a check of its own."""
    from types import SimpleNamespace

    from rasterio.transform import Affine

    from sensisat.grid import for_island, split

    def build_one(name, island, *, skip_existing=False):
        transform, shape = split(*for_island(island), 2)
        built = SimpleNamespace(transform=transform * Affine.translation(slip, 0),
                                data=SimpleNamespace(shape=shape))
        return {"layer": name, "island": island, "gates": [], "built": built}

    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, argv=["--layer", "buildings-dated"], build_one=build_one) == code
    out = capsys.readouterr().out
    assert out.count("grid-alignment     buildings-dated") >= 8
    assert "grid-alignment 8" in out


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


def test_the_statistics_are_written_once_after_every_layer(seam, monkeypatch, tmp_path):
    """The layer to 2015 reads what it needs to know about its places from their file. It used
    to read the record in layers.json, so that was written, and the index deleted, halfway: a
    run that stopped there left a preview without its local data (issue #69)."""
    from types import SimpleNamespace

    from sensisat.grid import for_island

    _measure(monkeypatch)
    (tmp_path / "index.json").write_text("{}")
    steps = []

    def build_one(name, island, *, skip_existing=False):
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
    assert not (tmp_path / "index.json").exists()


def test_when_every_layer_build_fails_the_run_says_so(seam, monkeypatch, tmp_path, capsys):
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, failing_builds=ISLANDS) == 1
    assert "INCOMPLETE: 8 layer build(s) FAILED: density-trend / El Hierro, " in capsys.readouterr().out


def test_when_nothing_is_built_the_run_fails_even_if_the_seam_would_not(
        seam, monkeypatch, tmp_path, capsys):
    """A run killed after its last raster leaves every raster on disk beside the old
    statistics, mosaics and catalogue. `--skip-existing` then builds nothing, and must
    not report success over that."""
    _measure(monkeypatch, evo30=999.0)
    assert _run_main(monkeypatch, tmp_path, "--skip-existing", skipped=True) == 1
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
                                       ["--layer", "buildings-dated", "--skip-existing"], ["--layer", "loss-events"]],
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
    assert "python scripts/build.py --layer buildings-dated --no-seam" in out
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
