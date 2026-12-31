"""scripts/coverage_summary.py: the figures CI prints, and when they fail the run.

(Not to be confused with tests/test_coverage.py, which is about the map's COG
overviews, an older and unrelated use of the word.)
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from fnmatch import fnmatch

import pytest

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import coverage_summary  # noqa: E402
from coverage_summary import below_the_floor, floor_text, main, map_measured, python_measured, summary  # noqa: E402


def lines(covered: int, total: int) -> dict:
    return {"covered": covered, "total": total}


#: The shape of monocart-coverage-reports' JSON report, cut to what is read. The
#: blank and comment counts sit beside the line total and must not be added to it.
MAP_REPORT = {
    "summary": {"lines": {**lines(10, 16), "blank": 7, "comment": 40, "uncovered": 6, "pct": 62.5},
                "branches": {**lines(1, 2), "uncovered": 1, "pct": 50}, "bytes": lines(500, 900)},
    "files": [{"sourcePath": "app.js", "summary": {"lines": {**lines(4, 10), "blank": 5}}},
              {"sourcePath": "count.js", "summary": {"lines": {**lines(6, 6), "blank": 2}}}],
}
#: The shape of coverage.py's.
PYTHON_REPORT = {
    "totals": {"covered_lines": 30, "num_statements": 40, "covered_branches": 5, "num_branches": 10},
    "files": {"scripts/build.py": {"summary": {"covered_lines": 10, "num_statements": 20}},
              "sensisat/grid.py": {"summary": {"covered_lines": 20, "num_statements": 20}}},
}


def test_the_map_is_counted_in_lines_of_code_not_physical_lines():
    """16 lines of code, 10 covered, 2 branches, 1 covered. Adding the blank (7) or
    comment (40) lines would bring back the physical-line count this tool was chosen
    to avoid, and would make the share 17 of 63 instead of 10 of 16."""
    assert map_measured(MAP_REPORT) == {"lines": (10, 16), "branches": (1, 2),
                                        "files": {"viewer/app.js": (4, 10), "viewer/count.js": (6, 6)}}


def test_the_combined_figure_counts_lines_not_an_average_of_percentages():
    """Python 30 of 40 statements (75 %), the map 10 of 16 lines (62.5 %). Both
    together are 40 of 56 lines, 71.4 %; the mean of the two percentages, 68.75 %,
    would give the smaller codebase the same weight as the larger one."""
    out = summary({"python": python_measured(PYTHON_REPORT), "map": map_measured(MAP_REPORT)})
    assert out[0].startswith("Python   lines  75.0 % (30 of 40)   branches  50.0 % (5 of 10)")
    assert out[1].startswith("Map      lines  62.5 % (10 of 16)   branches  50.0 % (1 of 2)")
    assert out[2].startswith("both     lines  71.4 % (40 of 56)")


def test_nothing_counted_reads_as_not_applicable_rather_than_zero():
    """A report with no branches (or no lines) has no share to give. 0 % would read
    as "none executed", which is a different and false statement."""
    out = summary({"python": {"lines": (3, 3), "branches": (0, 0)}, "map": {"lines": (0, 0), "branches": (0, 0)}})
    assert "branches   n/a (none counted)" in out[0]
    assert out[1] == "Map      lines   n/a (none counted)   branches   n/a (none counted)"


def test_a_missing_report_is_named_with_the_command_that_writes_it(tmp_path, monkeypatch, capsys):
    """Relative paths are taken from where the command was started, both of them
    (the script itself then works from the repository root), and each missing report
    is named with what writes it, instead of a traceback from deep inside coverage.py."""
    monkeypatch.chdir(tmp_path)
    assert main(["--data", "here.coverage", "--viewer", "there.json"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"no coverage report at {tmp_path.resolve() / 'here.coverage'}: run `python -m pytest --cov` first",
        f"no coverage report at {tmp_path.resolve() / 'there.json'}: "
        "run `cd viewer && npm run test:browser && npm run coverage` first",
    ]


# ---------------------------------------------------------------------------
# The floor
# ---------------------------------------------------------------------------

#: 2,000 lines, 1,000 of them run by a test: 50.0 %, with the floor just there.
THEN = {"a.py": [700, 1000], "b.py": [300, 1000]}
FLOOR = {"floor": {"python": 50.0}, "files": {"python": THEN}}


def python(**files: tuple[int, int]) -> dict:
    now = {f"{name}.py": pair for name, pair in files.items()}
    return {"lines": tuple(sum(pair[i] for pair in now.values()) for i in (0, 1)), "branches": (0, 0), "files": now}


def test_the_figure_of_the_day_the_floor_was_set_passes():
    assert below_the_floor("python", python(a=(700, 1000), b=(300, 1000)), FLOOR) == []


def test_a_figure_that_prints_as_the_floor_is_not_below_it():
    """999 of 2,000 is 49.95 %, printed as 50.0 (Python rounds a tie to the even
    digit, and 49.95 is stored a hair above). 998 is 49.9 %, and fails: a reader never
    sees "50.0 %, the floor is 50.0 %" beside a failure."""
    assert below_the_floor("python", python(a=(699, 1000), b=(300, 1000)), FLOOR) == []
    assert below_the_floor("python", python(a=(698, 1000), b=(300, 1000)), FLOOR)[0].startswith("Python 49.9 %")


def test_a_lost_test_names_the_files_that_lost_lines_the_worst_first():
    """a.py loses 100 lines and b.py 200; the untouched c.py is not named."""
    floor = {"floor": {"python": 50.0}, "files": {"python": {**THEN, "c.py": [10, 20]}}}
    assert below_the_floor("python", python(a=(600, 1000), b=(100, 1000), c=(10, 20)), floor) == [
        "Python 35.1 %, the floor is 50.0 %: these files lost coverage since the floor was set.",
        "  b.py: 200 more lines without a test, now 900 of 1000",
        "  a.py: 100 more lines without a test, now 400 of 1000",
        "Add tests that run these lines.",
    ]


def test_new_code_without_tests_is_named_as_a_new_file():
    out = below_the_floor("python", python(a=(700, 1000), b=(300, 1000), c=(0, 500)), FLOOR)
    assert out[0].startswith("Python 40.0 %")
    assert out[1:-1] == ["  c.py: 500 more lines without a test, now 500 of 500 (a new file)"]


def test_deleting_tested_code_fails_and_says_that_no_test_was_lost():
    """500 tested lines go: 500 of 1,500 is 33.3 %, with the same 1,000 untested ones."""
    out = below_the_floor("python", python(a=(200, 500), b=(300, 1000)), FLOOR)
    assert out[0].startswith("Python 33.3 %, the floor is 50.0 %, but no file has more lines without a test")
    assert "--set-floor" in out[1]


def test_a_file_that_is_no_longer_counted_fails_although_the_share_rises(tmp_path):
    """Leaving b.py (30 % tested) out makes the figure 70 %. If b.py was deleted that is
    right; while it exists, somebody stopped measuring it."""
    only_a = python(a=(700, 1000))
    assert below_the_floor("python", only_a, FLOOR, root=tmp_path) == []
    (tmp_path / "b.py").touch()
    assert below_the_floor("python", only_a, FLOOR, root=tmp_path)[:2] == [
        "Python: these files exist and are no longer counted:", "  b.py"]


def test_a_report_that_counted_nothing_fails():
    assert "measured nothing" in below_the_floor("python", python(), FLOOR)[0]


@pytest.fixture
def reports(tmp_path, monkeypatch):
    """main() on the two small reports above, with a floor file of its own. Gives a way to run it."""
    (tmp_path / ".coverage").touch()
    monkeypatch.setattr(coverage_summary, "FLOOR", tmp_path / "coverage-floor.json")
    monkeypatch.setattr(coverage_summary, "MAP_FILES", tmp_path / "map files")
    monkeypatch.setattr(coverage_summary, "MARGIN", {"python": 0.0, "map": 1.0})

    def run(*args: str, python: dict = PYTHON_REPORT, on_map: dict = MAP_REPORT) -> int:
        monkeypatch.setattr(coverage_summary, "_python_report", lambda data: python)
        (tmp_path / "map.json").write_text(json.dumps(on_map))
        return main(["--data", str(tmp_path / ".coverage"), "--viewer", str(tmp_path / "map.json"), *args])
    return run


def test_each_language_is_judged_alone(reports, capsys):
    """The map loses all it had, and Python gains more than that: both together rise."""
    assert reports("--set-floor") == 0
    assert reports() == 0
    better = {"totals": {**PYTHON_REPORT["totals"], "covered_lines": 40},
              "files": {**PYTHON_REPORT["files"],
                        "scripts/build.py": {"summary": {"covered_lines": 20, "num_statements": 20}}}}
    worse = {"summary": {"lines": lines(6, 16), "branches": lines(0, 2)},
             "files": [{"sourcePath": "app.js", "summary": {"lines": lines(0, 10)}}, MAP_REPORT["files"][1]]}
    capsys.readouterr()
    assert reports(python=better, on_map=worse) == 1
    out = capsys.readouterr().out
    assert "both     lines  82.1 % (46 of 56)" in out      # it was 71.4 %
    assert "Map 37.5 %, the floor is 61.5 %" in out and "viewer/app.js: 4 more lines without a test" in out
    assert "Python 100.0 %, the floor" not in out


def test_the_map_may_vary_by_its_margin_and_no_more(reports, capsys):
    """Measured 62.5 %, with a margin of 1 point: 61.5 % passes and 61.4 % does not."""
    def with_lines(covered: int) -> dict:
        return {"summary": {"lines": lines(covered, 1000), "branches": lines(0, 0)},
                "files": [{"sourcePath": "app.js", "summary": {"lines": lines(covered, 1000)}}]}
    assert reports("--set-floor", on_map=with_lines(625)) == 0
    assert reports(on_map=with_lines(615)) == 0
    assert reports(on_map=with_lines(614)) == 1
    assert "Map 61.4 %, the floor is 61.5 %" in capsys.readouterr().out


def test_the_floor_follows_the_figure_up_to_80_and_stays_there(reports, tmp_path, capsys):
    """Python has 30 of 40, 75 %, and the map 9 of 10, 90 %. Above 80 nothing asks for more."""
    ninety = {"summary": {"lines": lines(9, 10), "branches": lines(0, 0)},
              "files": [{"sourcePath": "app.js", "summary": {"lines": lines(9, 10)}}]}
    eighty = {"summary": {"lines": lines(8, 10), "branches": lines(0, 0)},
              "files": [{"sourcePath": "app.js", "summary": {"lines": lines(8, 10)}}]}
    assert reports("--set-floor", on_map=ninety) == 0
    assert json.loads((tmp_path / "coverage-floor.json").read_text())["floor"] == {"python": 75.0, "map": 80.0}
    capsys.readouterr()
    assert reports(on_map=ninety) == reports(on_map=eighty) == 0
    assert "raise it" not in capsys.readouterr().out
    # Python at 97.5 % could have a floor of 80, 5 more than it has.
    better = {"totals": {**PYTHON_REPORT["totals"], "covered_lines": 39},
              "files": {**PYTHON_REPORT["files"],
                        "scripts/build.py": {"summary": {"covered_lines": 19, "num_statements": 20}}}}
    assert reports(on_map=ninety, python=better) == 0
    assert "Python's floor can go up by 5.0 points" in capsys.readouterr().out


def test_the_floor_is_not_set_where_more_tests_run_than_on_github(reports, tmp_path, capsys):
    (tmp_path / "map files").mkdir()
    assert reports("--set-floor") == 1
    assert "more tests ran here than on GitHub" in capsys.readouterr().out
    assert not (tmp_path / "coverage-floor.json").exists()


def test_the_floor_is_not_set_from_a_report_that_counted_nothing(reports, tmp_path, capsys):
    """It ended in a division by zero."""
    assert reports("--set-floor", on_map={"summary": {"lines": lines(0, 0), "branches": lines(0, 0)}, "files": []}) == 1
    assert "the report of Map counts no line" in capsys.readouterr().out
    assert not (tmp_path / "coverage-floor.json").exists()


#: Comments that take code out of the count, for coverage.py (in every spelling it accepts) and for
#: the JavaScript tools.
HIDING = re.compile(r"pragma[:\s]?\s*no\s*(cover|branch)|(v8|c8|istanbul)\s+ignore|node:coverage\s+(disable|ignore)", re.I)
#: Where one may stand, "file: the line", with the reason. None today.
HIDDEN_ON_PURPOSE: dict[str, str] = {}


@pytest.mark.parametrize("comment", ["def f():  # pragma: no cover", "#pragma:no cover", "# PRAGMA: NO COVER",
                                     "# pragma no cover", "if x:  # pragma: no branch", "/* v8 ignore next 3 */",
                                     "/* c8 ignore start */", "/* istanbul ignore if */", "/* node:coverage disable */"])
def test_a_comment_that_hides_code_is_recognised(comment):
    assert HIDING.search(comment)


def test_no_comment_hides_untested_code_from_the_floor():
    """201 untested lines in a function marked "no cover" left the figure as it was, without a word."""
    code = [*(ROOT / "sensisat").rglob("*.py"), *(ROOT / "scripts").glob("*.py"), *(ROOT / "viewer").glob("*.js")]
    found = [f"{path.relative_to(ROOT)}: {line.strip()}" for path in code if not path.name.startswith("app.bundle")
             for line in path.read_text().splitlines() if HIDING.search(line)]
    assert len(code) > 60 and [place for place in found if place not in HIDDEN_ON_PURPOSE] == []


def test_a_file_left_out_by_a_decision_is_not_counted():
    """The settings named three files and the figure counted them all the same, whenever a
    test had started Python in another folder: 285 lines, 22 of them covered."""
    omit = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["coverage"]["run"]["omit"]
    counted = json.loads((ROOT / "coverage-floor.json").read_text())["files"]["python"]
    assert omit and not [path for path in counted for pattern in omit if fnmatch(f"/{path}", pattern)]
    # A pattern that matches nothing would pass too.
    assert all(list(ROOT.glob(pattern.removeprefix("*/"))) for pattern in omit)


def test_the_floor_file_of_this_repository_is_as_the_command_writes_it():
    """Written back from its own content it is the same, so nobody typed a figure into it
    in another form. The floor may be typed: it is read here, not worked out again."""
    text = (ROOT / "coverage-floor.json").read_text()
    floor = json.loads(text)
    assert floor["floor"].keys() == floor["files"].keys() == coverage_summary.NAMES.keys()
    assert all(0 < least <= coverage_summary.GOAL for least in floor["floor"].values())
    measured = {key: {"lines": (floor["floor"][key] + coverage_summary.MARGIN[key], 100), "files": files}
                for key, files in floor["files"].items()}
    assert floor_text(measured) == text
