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
    failed = build.write_seam(ISLANDS[::-1])
    assert seam.read_text() == TRACKED
    assert failed == []


def test_one_failed_island_keeps_its_record_and_the_others_are_updated(seam, monkeypatch, capsys):
    _measure(monkeypatch, failing=["Gran Canaria"], evo30=999.0)
    failed = build.write_seam(ISLANDS)
    after = json.loads(seam.read_text())
    assert [r["island"] for r in after] == ISLANDS
    assert {r["island"]: r["evo30"] for r in after} == {
        **dict.fromkeys(ISLANDS, 999.0), "Gran Canaria": 125.52}     # 125.52: the tracked value
    assert failed == ["Gran Canaria"]
    out = capsys.readouterr().out
    assert "seam Gran Canaria: OSError" in out and "earlier record is kept" in out


def test_when_every_island_fails_the_file_is_left_alone(seam, monkeypatch):
    """What happened on 2026-12-22: the source was offline and the file became `[]`."""
    _measure(monkeypatch, failing=ISLANDS)
    failed = build.write_seam(ISLANDS)
    assert seam.read_text() == TRACKED
    assert failed == ISLANDS


def test_islands_not_asked_for_keep_their_record(seam, monkeypatch):
    """`--island Tenerife` knows nothing about the other seven (CLAUDE.md #15)."""
    _measure(monkeypatch, evo30=999.0)
    build.write_seam(["Tenerife"])
    after = json.loads(seam.read_text())
    assert after == [RECORDS[i] for i in ISLANDS[:-1]] + [{**RECORDS["Tenerife"], "evo30": 999.0}]


def test_a_failure_with_no_earlier_record_never_writes_an_empty_file(seam, monkeypatch, capsys):
    seam.unlink()
    _measure(monkeypatch, failing=ISLANDS)
    failed = build.write_seam(ISLANDS)
    assert not seam.exists()
    assert failed == ISLANDS
    assert "no earlier record" in capsys.readouterr().out


def _run_main(monkeypatch, tmp_path, *, failing_builds=(), gate_passes=True) -> int:
    """`main()` for one layer on every island, with every step that needs rasters or
    rewrites documents replaced. The figure gate always passes, so it cannot be what
    makes the exit code non-zero."""
    import sync_docs

    layer = "density-trend"          # not on the shared 10 m grid, so no alignment gate
    assert build.layers.LAYERS[layer].resolution_m != 10

    def build_one(name, island, *, skip_existing=False):
        if island in failing_builds:
            raise OSError("the satellite source is offline")
        return {"layer": name, "island": island, "gates": []}

    def gate(_path):
        return qa.Gate("stub", layer, "archipelago", gate_passes, 1.0, "stub")

    sizes = tmp_path / "statistics" / "sizes.json"
    sizes.write_text('{"published_bytes": 0}')
    monkeypatch.setattr(build, "build_one", build_one)
    monkeypatch.setattr(build, "write_statistics", lambda records: {})
    monkeypatch.setattr(build, "write_mosaics", lambda records, stats: ([], []))
    monkeypatch.setattr(build, "write_catalog", lambda stats: tmp_path / "catalog.json")
    monkeypatch.setattr(build, "write_sizes", lambda: sizes)
    monkeypatch.setattr(build.qa, "stac_valid", gate)
    monkeypatch.setattr(build.qa, "assets_resolve", gate)
    monkeypatch.setattr(sync_docs, "run", lambda check: 0)
    monkeypatch.setattr(sync_docs, "figure_gate", lambda: 0)
    monkeypatch.setattr(sys, "argv", ["build.py", "--layer", layer])
    return build.main()


def test_a_build_with_no_failure_exits_zero(seam, monkeypatch, tmp_path, capsys):
    """The control: without it, the tests below could pass because of a stub."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path) == 0
    assert "INCOMPLETE" not in capsys.readouterr().out


@pytest.mark.parametrize("failing", [["Gran Canaria"], ISLANDS], ids=["one", "all"])
def test_a_failed_seam_measurement_makes_the_exit_code_non_zero(
        seam, monkeypatch, tmp_path, capsys, failing):
    _measure(monkeypatch, failing=failing)
    assert _run_main(monkeypatch, tmp_path) == 1
    out = capsys.readouterr().out
    assert f"the seam measurement FAILED for {', '.join(failing)}." in out
    assert seam.read_text() == TRACKED


def test_a_failed_layer_build_makes_the_exit_code_non_zero_by_itself(
        seam, monkeypatch, tmp_path, capsys):
    """Every gate passes, because gates only run on what was built. The run used to
    exit 0 here, with the older island file inside a freshly assembled mosaic."""
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, failing_builds=["Tenerife"]) == 1
    out = capsys.readouterr().out
    assert "2/2 gates passed" in out
    assert "1 layer build(s) FAILED: density-trend / Tenerife." in out


def test_a_failed_gate_still_exits_two(seam, monkeypatch, tmp_path):
    _measure(monkeypatch)
    assert _run_main(monkeypatch, tmp_path, gate_passes=False) == 2


def test_an_empty_seam_file_is_a_clear_error(monkeypatch):
    from sensisat import facts

    monkeypatch.setattr(facts, "seam", lambda: [])
    with pytest.raises(ValueError, match=r"seam\.json has no island"):
        facts.seam_drop_range()
