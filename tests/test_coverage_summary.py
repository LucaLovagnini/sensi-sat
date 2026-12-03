"""scripts/coverage_summary.py: the arithmetic behind the figures CI prints.

(Not to be confused with tests/test_coverage.py, which is about the map's COG
overviews, an older and unrelated use of the word.)
"""

from __future__ import annotations

import sys

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

from coverage_summary import lcov_totals, summary  # noqa: E402

#: Two files as c8 writes them, with the records the totals must NOT add: function
#: counts (FNF, FNH), per-line hits (DA) and per-branch detail (BRDA).
LCOV = """TN:
SF:app.js
FNF:3
FNH:1
DA:1,0
BRDA:1,0,0,0
LF:10
LH:4
BRF:2
BRH:1
end_of_record
TN:
SF:count.js
DA:1,5
LF:6
LH:6
BRF:0
BRH:0
end_of_record
"""


def test_lcov_totals_add_each_files_line_and_branch_counts():
    """Summed per record over both files: 10 + 6 lines found, 4 + 6 hit, 2 + 0
    branches found, 1 + 0 hit. A parser matching on a prefix would also add FNF/FNH
    or BRDA into them."""
    assert lcov_totals(LCOV) == (16, 10, 2, 1)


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
