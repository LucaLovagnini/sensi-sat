"""The figure review's attestation must record a named reviewer and three judgements.

Everything here writes to a temporary copy: the real `docs/figures-review.json` is
never touched, and the figure set is stubbed so the test does not depend on the
documents or on a build.
"""

from __future__ import annotations

import json
import sys

import pytest

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import review_figures as rf  # noqa: E402

FULL = {k: "read, and it holds" for k in rf.JUDGEMENTS}


@pytest.fixture
def record(tmp_path, monkeypatch):
    path = tmp_path / "figures-review.json"
    monkeypatch.setattr(rf, "REVIEW", path)
    monkeypatch.setattr(rf, "figure_set", lambda: {"tokens": {}, "sections": {}, "generated": {},
                                                   "declarations": {}, "registry": [], "page_registries": {}, "live": {"area(x)": 1.0}})
    monkeypatch.setattr(rf, "fingerprint", lambda: "f" * 64)
    return path


def test_complete_attestation_is_current(record):
    assert rf.attest("Luca", FULL, "changes", "automated") == 0
    assert rf.check() == 0


@pytest.mark.parametrize("reviewer, judgements", [
    ("", FULL),
    ("   ", FULL),
    ("Luca", {**FULL, "registry_holds_no_live_claim": ""}),
    ("Luca", {**FULL, "declarations_plausible": None}),
    ("Luca", {k: v for k, v in FULL.items() if k != "generated_from_right_fact"}),
])
def test_attest_refuses_an_incomplete_review(record, reviewer, judgements):
    assert rf.attest(reviewer, judgements, "full", "person") == 5
    assert not record.exists()


def test_check_reports_an_incomplete_record_as_stale(record):
    """A matching fingerprint is not enough: the record must say who judged what."""
    assert rf.attest("Luca", FULL, "changes", "automated") == 0
    rec = json.loads(record.read_text())
    rec["judgements"]["declarations_plausible"] = " "
    record.write_text(json.dumps(rec))
    assert rf.check() == 5


def test_no_build_on_disk_is_not_checked_rather_than_current(record, monkeypatch):
    """Without the build the live values read as None on both sides, and None == None
    would 'match' having compared nothing (CLAUDE.md #11)."""
    assert rf.attest("Luca", FULL, "changes", "automated") == 0
    monkeypatch.setattr(rf, "figure_set", lambda: {"tokens": {}, "sections": {}, "generated": {},
                                                   "declarations": {}, "registry": [], "page_registries": {}, "live": None})
    assert rf.check() == 5


@pytest.mark.parametrize("how_much, who, says", [
    ("full", "person", "read: everything, by: a person"),
    ("changes", "automated", "read: only the changes, by: an automated session"),
])
def test_check_says_how_much_was_read_and_by_whom(record, capsys, how_much, who, says):
    assert rf.attest("Luca", FULL, how_much, who) == 0
    capsys.readouterr()
    assert rf.check() == 0
    assert says in capsys.readouterr().out


@pytest.mark.parametrize("how_much, who, missing", [
    (None, "person", "--read"), ("full", None, "--by"), ("most of it", "person", "--read"), ("full", "the owner", "--by")])
def test_attest_refuses_without_saying_how_much_and_who(record, capsys, how_much, who, missing):
    assert rf.attest("Luca", FULL, how_much, who) == 5
    said = capsys.readouterr().out
    assert missing in said and ("--by" in said) != ("--read" in said)
    assert not record.exists()


def test_the_command_passes_both_on(record, monkeypatch):
    monkeypatch.setattr("sys.argv", ["review_figures.py", "--attest", "--reviewer", "Luca", "--read", "full", "--by", "person",
                                     "--generated", "yes", "--registry", "yes", "--declarations", "yes"])
    assert rf.main() == 0
    rec = json.loads(record.read_text())
    assert (rec["read"], rec["by"]) == ("full", "person")


def test_a_review_from_before_the_two_fields_stays_valid_and_says_so(record, capsys):
    """The one in git when they were added. publish.py, the hook and GitHub all ask `check`."""
    assert rf.attest("Luca", FULL, "full", "person") == 0
    rec = json.loads(record.read_text())
    del rec["read"], rec["by"]
    record.write_text(json.dumps(rec))
    capsys.readouterr()
    assert rf.check() == 0
    assert "read: not recorded, by: not recorded" in capsys.readouterr().out


def test_a_value_written_by_hand_that_means_nothing_is_stale(record):
    assert rf.attest("Luca", FULL, "full", "person") == 0
    rec = json.loads(record.read_text())
    record.write_text(json.dumps({**rec, "by": "somebody"}))
    assert rf.check() == 5
