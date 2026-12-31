"""How much of the code the tests ran, and whether that is less than it must be.

    python -m pytest --cov                    # Python: writes .coverage
    (cd viewer && npm run test:browser)       # the map in a browser: writes viewer/coverage-browser/
    (cd viewer && npm run coverage)           # the map, both kinds of test: viewer/coverage/coverage-report.json
    python scripts/coverage_summary.py        # fails when a language is below its floor
    python scripts/coverage_summary.py --set-floor

**Line coverage** is the share of a language's lines of code that some test ran. For
Python a line is a "statement", as coverage.py counts it. For the map it is a line of
code as monocart-coverage-reports counts it (`viewer/mcr.config.mjs`): blank and
comment lines are left out, and a line counts as covered only if all of it ran.
Neither counts comments, so the two are close; they are still not the same unit,
which is why each language is judged on its own figure (decision D2 of issue #42) and
the combined one is printed for information only.

**A line that ran is not a line that was checked.** The figure says which code no test
can protect. It does not say that a test would notice a mistake in the rest.

**The floor** is the lowest figure that the `tests` check on GitHub accepts, one per
language, in `coverage-floor.json` (issue #107). What is compared is the figure as
printed, with one decimal. The file also holds what each source file had when the floor
was set, only so that a failure can name the files that lost something.

- **Raising it**: `--set-floor` writes the figures just measured, and git shows the
  change. The floor is what GitHub measures, where the tests that read the map files
  skip, so the command refuses to run in a copy that has those files. It is not raised
  by itself: that would need a workflow allowed to write to the repository. It stops
  at 80 % (`GOAL`), for each language: above that, a pull request may lose some.
- **Lowering it** is the same command. The usual reason is a change that deletes
  well-tested code: the share falls although no test was lost, and the failure says so.

**Branch coverage** is whether both outcomes of each `if` ran, and it is printed
beside each language, without a floor. pytest's own report gives one "Cover" per file
that mixes statements and branches; the Python line here counts statements alone, so
the two can differ.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_DATA = ROOT / ".coverage"
MAP_REPORT = ROOT / "viewer" / "coverage" / "coverage-report.json"
FLOOR = ROOT / "coverage-floor.json"
#: Only a copy with the map files has this folder; see tests/conftest.py, BUILD_RASTER.
MAP_FILES = ROOT / "data" / "processed" / "buildings-dated"

NAMES = {"python": "Python", "map": "Map"}
#: How far under the measured figure --set-floor puts the floor, in points. Python's
#: tests run the same lines each time and on every machine. What a page runs can depend
#: on the machine: on its letters, which decide what has room, and on its speed. In three
#: runs of the same code the figure moved by 1 line of 1,999.
MARGIN = {"python": 0.0, "map": 0.5}
#: The floor follows the measured figure up to here and stays (issue #107): a higher one would ask
#: for tests of what is hardest to test, and fail pull requests for a line or two.
GOAL = 80.0

#: What one language's report says: lines and branches as (covered, total), and the
#: same for the lines of each file, by its path in the repository.
Measured = dict


def python_measured(report: dict) -> Measured:
    """From coverage.py's JSON report."""
    totals = report["totals"]
    return {"lines": (totals["covered_lines"], totals["num_statements"]),
            "branches": (totals["covered_branches"], totals["num_branches"]),
            "files": {path: (one["summary"]["covered_lines"], one["summary"]["num_statements"])
                      for path, one in report["files"].items()}}


def map_measured(report: dict) -> Measured:
    """From monocart-coverage-reports' JSON report. Its blank and comment counts sit
    beside the line total and are not part of it."""
    def pair(summary: dict, what: str) -> tuple[int, int]:
        return summary[what]["covered"], summary[what]["total"]
    return {"lines": pair(report["summary"], "lines"), "branches": pair(report["summary"], "branches"),
            "files": {f"viewer/{one['sourcePath']}": pair(one["summary"], "lines") for one in report["files"]}}


def _share(done: int, total: int) -> str:
    return f"{100 * done / total:5.1f} % ({done:,} of {total:,})" if total else "  n/a (none counted)"


def _figure(measured: Measured) -> float:
    """The share as it is printed, which is what the floor is compared with."""
    done, total = measured["lines"]
    return round(100 * done / total, 1)


def summary(measured: dict[str, Measured]) -> list[str]:
    """One line per language and one for both."""
    out = [f"{NAMES[key]:8s} lines {_share(*one['lines'])}   branches {_share(*one['branches'])}"
           for key, one in measured.items()]
    done, total = (sum(one["lines"][i] for one in measured.values()) for i in (0, 1))
    out.append(f"{'both':8s} lines {_share(done, total)}"
               "   for information: Python statements and lines of the map are counted differently")
    return out


def losses(now: dict, then: dict) -> list[str]:
    """The files with more lines that no test runs than when the floor was set, worst first."""
    more = {path: (total - done) - (then[path][1] - then[path][0] if path in then else 0)
            for path, (done, total) in now.items()}
    return [f"  {path}: {more[path]} more {'line' if more[path] == 1 else 'lines'} without a test, now "
            f"{now[path][1] - now[path][0]} of {now[path][1]}{'' if path in then else ' (a new file)'}"
            for path in sorted(more, key=lambda path: (-more[path], path)) if more[path] > 0]


def below_the_floor(key: str, measured: Measured, floor: dict, root: Path = ROOT) -> list[str]:
    """Why this language fails, as lines to print. Empty when it does not."""
    name, then = NAMES[key], {path: tuple(pair) for path, pair in floor["files"][key].items()}
    if not measured["lines"][1]:
        return [f"{name}: the report counts no line at all, so it measured nothing"]
    # A file that is no longer counted raises the share, so the floor alone would not see it.
    if gone := [path for path in then if path not in measured["files"] and (root / path).exists()]:
        return [f"{name}: these files exist and are no longer counted:", *(f"  {path}" for path in gone),
                "If that is on purpose, give the reason beside the setting and run --set-floor."]
    figure, least = _figure(measured), floor["floor"][key]
    if figure >= least:
        return []
    lost = losses(measured["files"], then)
    if lost:
        return [f"{name} {figure} %, the floor is {least} %: these files lost coverage since the floor was set.",
                *lost, "Add tests that run these lines."]
    return [f"{name} {figure} %, the floor is {least} %, but no file has more lines without a test than when the "
            "floor was set: code that tests ran was deleted.",
            "Lower the floor with --set-floor, and say so in the pull request."]


def floor_text(measured: dict[str, Measured]) -> str:
    """coverage-floor.json: the floors first, then one line per file, so that git shows a change well."""
    floors = {key: min(GOAL, math.floor(10 * (_figure(one) - MARGIN[key]) + 1e-6) / 10) for key, one in measured.items()}
    blocks = [f'    "{key}": {{\n' + ",\n".join(f"      {json.dumps(path)}: {json.dumps(list(pair))}"
                                                 for path, pair in sorted(one["files"].items())) + "\n    }"
              for key, one in measured.items()]
    about = ("The least share of lines that tests must run, in percent, and [covered, total] of each file when it was "
             "set. Written by scripts/coverage_summary.py --set-floor.")
    return (f'{{\n  "about": {json.dumps(about)},\n  "floor": {json.dumps(floors)},\n'
            '  "files": {\n' + ",\n".join(blocks) + "\n  }\n}\n")


def missing_reports(data: Path, viewer: Path) -> list[str]:
    """One line per report that is not there, naming the command that writes it."""
    wanted = [(data, "python -m pytest --cov"),
              (viewer, "cd viewer && npm run test:browser && npm run coverage")]
    return [f"no coverage report at {path}: run `{command}` first" for path, command in wanted
            if not path.exists()]


def _python_report(data: Path) -> dict:
    import coverage

    # From the repository root, where [tool.coverage] names the measured folders.
    with contextlib.chdir(ROOT), tempfile.TemporaryDirectory() as tmp:
        cov = coverage.Coverage(data_file=str(data), config_file=str(ROOT / "pyproject.toml"), messages=False)
        cov.load()
        cov.json_report(outfile=str(Path(tmp) / "coverage.json"))
        return json.loads((Path(tmp) / "coverage.json").read_text())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=PYTHON_DATA, help="coverage.py's data file")
    ap.add_argument("--viewer", type=Path, default=MAP_REPORT, help="the map's JSON report")
    ap.add_argument("--set-floor", action="store_true", help="make the figures just measured the floor")
    args = ap.parse_args(argv)
    # Both against the directory this was started from, before moving to ROOT below.
    data, viewer = args.data.resolve(), args.viewer.resolve()
    if problems := missing_reports(data, viewer):
        print("\n".join(problems))
        return 1
    measured = {"python": python_measured(_python_report(data)), "map": map_measured(json.loads(viewer.read_text()))}
    print("\n".join(summary(measured)))

    if args.set_floor:
        if empty := [NAMES[key] for key, one in measured.items() if not one["lines"][1]]:
            print(f"\nNot set: the report of {' and of '.join(empty)} counts no line at all, so it measured nothing.")
            return 1
        if MAP_FILES.exists():
            print("\nNot set: this copy has the map files, so more tests ran here than on GitHub, and the floor "
                  "would be too high for it. Run this in a fresh clone.")
            return 1
        FLOOR.write_text(floor_text(measured))
        print(f"\n{FLOOR.name} is written: look at it with `git diff`.")
        return 0

    floor = json.loads(FLOOR.read_text())
    problems = [below_the_floor(key, one, floor) for key, one in measured.items()]
    for lines in filter(None, problems):
        print("\n" + "\n".join(lines))
    if any(problems):
        return 1
    print("floor    " + ", ".join(f"{NAMES[key]} {least} %" for key, least in floor["floor"].items())
          + ": neither is below it")
    for key, one in measured.items():
        if (above := min(GOAL, _figure(one) - MARGIN[key]) - floor["floor"][key]) >= 1:
            print(f"{NAMES[key]}'s floor can go up by {above:.1f} points: raise it with --set-floor.")
    if MAP_FILES.exists():
        print("This copy has the map files, so more tests ran than on GitHub, where Python's figure is a little lower.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
