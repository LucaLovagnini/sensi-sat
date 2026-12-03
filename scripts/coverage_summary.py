"""How much of the code the tests executed: one line per language, one for both.

    python -m pytest --cov                    # Python: writes .coverage
    (cd viewer && npm run coverage)           # the viewer: writes viewer/coverage/lcov.info
    python scripts/coverage_summary.py

**Line coverage** is the share of executable lines that some test executed. For
Python a line is a "statement" as coverage.py counts it; for the viewer, an
executable line as V8 (the JavaScript engine) and c8 count it. **Branch coverage**,
whether both outcomes of every `if` ran, is printed beside it. The two tools count
different things, so each language is judged on its own figure (decision D2 of issue
#42) and the combined one is printed for information only. No threshold here.

pytest's own report gives one "Cover" per file that mixes statements and branches
(coverage.py does so whenever branches are measured); the Python line here counts
statements alone, so the two can differ.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def lcov_totals(text: str) -> tuple[int, int, int, int]:
    """(lines found, lines hit, branches found, branches hit), summed over every file
    of an lcov report: the LF, LH, BRF and BRH records of each file's section."""
    sums = dict.fromkeys(("LF", "LH", "BRF", "BRH"), 0)
    for record in text.splitlines():
        key, _, value = record.partition(":")
        if key in sums:
            sums[key] += int(value)
    return sums["LF"], sums["LH"], sums["BRF"], sums["BRH"]


def _share(done: int, total: int) -> str:
    return f"{100 * done / total:5.1f} % ({done:,} of {total:,})" if total else "  n/a (none counted)"


def summary(python: dict, viewer: tuple[int, int, int, int]) -> list[str]:
    """The report's lines, from coverage.py's JSON `totals` and the viewer's lcov totals."""
    found, hit, branches, branches_hit = viewer
    rows = [("Python", python["covered_lines"], python["num_statements"],
             python["covered_branches"], python["num_branches"]),
            ("viewer", hit, found, branches_hit, branches)]
    out = [f"{name:8s} lines {_share(done, total)}   branches {_share(b_done, b_total)}"
           for name, done, total, b_done, b_total in rows]
    out.append(f"{'both':8s} lines {_share(python['covered_lines'] + hit, python['num_statements'] + found)}"
               "   for information: Python statements and viewer lines are counted differently")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=ROOT / ".coverage", help="coverage.py's data file")
    ap.add_argument("--lcov", type=Path, default=ROOT / "viewer" / "coverage" / "lcov.info")
    args = ap.parse_args(argv)

    import coverage

    # From the repository root, where [tool.coverage] names the measured folders.
    with contextlib.chdir(ROOT), tempfile.TemporaryDirectory() as tmp:
        cov = coverage.Coverage(data_file=str(args.data), config_file=str(ROOT / "pyproject.toml"),
                                messages=False)
        cov.load()
        cov.json_report(outfile=str(Path(tmp) / "coverage.json"))
        python = json.loads((Path(tmp) / "coverage.json").read_text())["totals"]
    print("\n".join(summary(python, lcov_totals(args.lcov.read_text()))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
