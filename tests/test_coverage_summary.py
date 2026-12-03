"""scripts/coverage_summary.py: the arithmetic behind the figures CI prints.

(Not to be confused with tests/test_coverage.py, which is about the map's COG
overviews, an older and unrelated use of the word.)
"""

from __future__ import annotations

import sys

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

from coverage_summary import main, summary, viewer_totals  # noqa: E402

#: The shape of monocart-coverage-reports' JSON report, cut to what is read. The
#: blank and comment counts sit beside the line total and must not be added to it.
VIEWER_REPORT = {"summary": {
    "lines": {"total": 16, "covered": 10, "blank": 7, "comment": 40, "uncovered": 6, "pct": 62.5},
    "branches": {"total": 2, "covered": 1, "uncovered": 1, "pct": 50},
    "bytes": {"total": 900, "covered": 500},
}}


def test_viewer_totals_are_lines_of_code_not_physical_lines():
    """16 lines of code, 10 covered, 2 branches, 1 covered. Adding the blank (7) or
    comment (40) lines would bring back the physical-line count this tool was chosen
    to avoid, and would make the share 17 of 63 instead of 10 of 16."""
    assert viewer_totals(VIEWER_REPORT) == (16, 10, 2, 1)


def test_the_combined_figure_counts_lines_not_an_average_of_percentages():
    """Python 30 of 40 statements (75 %), the viewer 10 of 16 lines (62.5 %). Both
    together are 40 of 56 lines, 71.4 %; the mean of the two percentages, 68.75 %,
    would give the smaller codebase the same weight as the larger one."""
    python = {"covered_lines": 30, "num_statements": 40, "covered_branches": 5, "num_branches": 10}
    lines = summary(python, (16, 10, 2, 1))
    assert lines[0].startswith("Python   lines  75.0 % (30 of 40)   branches  50.0 % (5 of 10)")
    assert lines[1].startswith("viewer   lines  62.5 % (10 of 16)   branches  50.0 % (1 of 2)")
    assert lines[2].startswith("both     lines  71.4 % (40 of 56)")


def test_nothing_counted_reads_as_not_applicable_rather_than_zero():
    """A report with no branches (or no lines) has no share to give. 0 % would read
    as "none executed", which is a different and false statement."""
    python = {"covered_lines": 3, "num_statements": 3, "covered_branches": 0, "num_branches": 0}
    lines = summary(python, (0, 0, 0, 0))
    assert "branches   n/a (none counted)" in lines[0]
    assert lines[1] == "viewer   lines   n/a (none counted)   branches   n/a (none counted)"


def test_a_missing_report_is_named_with_the_command_that_writes_it(tmp_path, monkeypatch, capsys):
    """Relative paths are taken from where the command was started, both of them
    (the script itself then works from the repository root), and each missing report
    is named with what writes it, instead of a traceback from deep inside coverage.py."""
    monkeypatch.chdir(tmp_path)
    assert main(["--data", "here.coverage", "--viewer", "there.json"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"no coverage report at {tmp_path.resolve() / 'here.coverage'}: run `python -m pytest --cov` first",
        f"no coverage report at {tmp_path.resolve() / 'there.json'}: run `cd viewer && npm run coverage` first",
    ]
