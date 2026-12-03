"""How much of the code the tests executed: one line per language, one for both.

    python -m pytest --cov                    # Python: writes .coverage
    (cd viewer && npm run coverage)           # the viewer: writes viewer/coverage/coverage-report.json
    python scripts/coverage_summary.py

**Line coverage** is the share of a language's lines of code that some test executed.
For Python a line is a "statement", as coverage.py counts it. For the viewer it is a
line of code as monocart-coverage-reports counts it (`viewer/mcr.config.mjs`): blank
and comment lines are left out, and a line counts as covered only if all of it ran.
Neither counts comments, so the two are close; they are still not the same unit,
which is why each language is judged on its own figure (decision D2 of issue #42) and
the combined one is printed for information only.

**Branch coverage** is whether both outcomes of each `if` ran, and it is printed
beside each language. A file no test loads still has its branches counted, at zero,
in both tools.

pytest's own report gives one "Cover" per file that mixes statements and branches
(coverage.py does so whenever branches are measured); the Python line here counts
statements alone, so the two can differ. No threshold here.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_DATA = ROOT / ".coverage"
VIEWER_REPORT = ROOT / "viewer" / "coverage" / "coverage-report.json"


def viewer_totals(report: dict) -> tuple[int, int, int, int]:
    """(lines of code, lines covered, branches, branches covered) from the summary
    of monocart-coverage-reports' JSON report. Its blank and comment counts sit
    beside the line total and are not part of it."""
    lines, branches = report["summary"]["lines"], report["summary"]["branches"]
    return lines["total"], lines["covered"], branches["total"], branches["covered"]


def _share(done: int, total: int) -> str:
    return f"{100 * done / total:5.1f} % ({done:,} of {total:,})" if total else "  n/a (none counted)"


def summary(python: dict, viewer: tuple[int, int, int, int]) -> list[str]:
    """The report's lines, from coverage.py's JSON `totals` and the viewer's totals."""
    found, hit, branches, branches_hit = viewer
    rows = [("Python", python["covered_lines"], python["num_statements"],
             python["covered_branches"], python["num_branches"]),
            ("viewer", hit, found, branches_hit, branches)]
    out = [f"{name:8s} lines {_share(done, total)}   branches {_share(b_done, b_total)}"
           for name, done, total, b_done, b_total in rows]
    out.append(f"{'both':8s} lines {_share(python['covered_lines'] + hit, python['num_statements'] + found)}"
               "   for information: Python statements and viewer code lines are counted differently")
    return out


def missing_reports(data: Path, viewer: Path) -> list[str]:
    """One line per report that is not there, naming the command that writes it."""
    wanted = [(data, "python -m pytest --cov"), (viewer, "cd viewer && npm run coverage")]
    return [f"no coverage report at {path}: run `{command}` first" for path, command in wanted
            if not path.exists()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=PYTHON_DATA, help="coverage.py's data file")
    ap.add_argument("--viewer", type=Path, default=VIEWER_REPORT, help="the viewer's JSON report")
    args = ap.parse_args(argv)
    # Both against the directory this was started from, before moving to ROOT below.
    data, viewer = args.data.resolve(), args.viewer.resolve()
    if problems := missing_reports(data, viewer):
        print("\n".join(problems))
        return 1

    import coverage

    # From the repository root, where [tool.coverage] names the measured folders.
    with contextlib.chdir(ROOT), tempfile.TemporaryDirectory() as tmp:
        cov = coverage.Coverage(data_file=str(data), config_file=str(ROOT / "pyproject.toml"), messages=False)
        cov.load()
        cov.json_report(outfile=str(Path(tmp) / "coverage.json"))
        python = json.loads((Path(tmp) / "coverage.json").read_text())["totals"]
    print("\n".join(summary(python, viewer_totals(json.loads(viewer.read_text())))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
