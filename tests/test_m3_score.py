"""The accuracy figures, against a table of 40 judged squares worked out by hand, and against what
is published, from the real judgements.

The estimator is that of Olofsson and others (2014): the sample has as many squares of a rare class
as of a common one, so each row of the table counts by the land its class covers.
"""

from __future__ import annotations

import json
import sys

import pandas as pd
import pytest
from toy import m3

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import m3_rescore  # noqa: E402
import m3_score  # noqa: E402

#: What the two photographs show, as the labelling tool writes it.
SEEN = {"built_before_2015": ("built", "built"), "new_2015_2024": ("not", "built"), "not_built": ("not", "not"),
        "lost_2015_2024": ("built", "not"), "unsure": ("unsure", "built")}


@pytest.fixture
def score(tmp_path, monkeypatch, capsys):
    """Run the script on `table`, {map class: {what the photographs show: squares}}."""
    def run(table: dict, areas: dict, *more: str, not_reached: int = 0, design: dict | None = None) -> str:
        claims, labels = [], []
        for stratum, row in table.items():
            for seen, squares in [*row.items(), ("", not_reached)]:
                for _ in range(squares):
                    pid = f"p{len(claims):05d}"
                    claims.append({"id": pid, "island": "x", "stratum": stratum, "stratum_km2": areas[stratum]})
                    if seen:
                        a, b = SEEN[seen]
                        labels.append({"id": pid, "label_2015": a, "label_2024": b})
        (tmp_path / "claims.json").write_text(json.dumps({"design": {"usable": design or {}}, "claims": claims}))
        (tmp_path / "labels.json").write_text(json.dumps({"labels": labels}))
        monkeypatch.setattr(sys, "argv", ["m3_score.py", "--labels", str(tmp_path / "labels.json"),
                                          "--claims", str(tmp_path / "claims.json"), *more])
        capsys.readouterr()
        assert m3_score.main() == 0
        return capsys.readouterr().out
    return run


def line(said: str, begins: str, after: str = "") -> str:
    """The first line that begins so, in the part of the text after `after`."""
    return next(row for row in said[said.index(after):].splitlines() if row.strip().startswith(begins))


TABLE = {"built_before_2015": {"built_before_2015": 9, "not_built": 1},
         "new_2015_2024": {"new_2015_2024": 6, "built_before_2015": 3, "not_built": 1, "unsure": 2},
         "undated": {"built_before_2015": 7, "new_2015_2024": 1, "not_built": 2},
         "not_built": {"not_built": 9, "new_2015_2024": 1}}
AREAS = {"built_before_2015": 10.0, "new_2015_2024": 2.0, "undated": 1.0, "not_built": 87.0}


@pytest.mark.parametrize("pair, holds", [(pair, name) for name, pair in SEEN.items()] + [
    (("built", "unsure"), "unsure"), (("not", None), "unsure"), ((None, None), "unsure"), (("maybe", "built"), "unsure")])
def test_two_photographs_give_one_class_or_none(pair, holds):
    assert m3_score.reference_class(*pair) == (None if holds == "unsure" else holds)


@pytest.mark.parametrize("stratum, answers", [
    # built twice, only later, never, gone, unsure
    ("built_before_2015", [True, False, False, False, None]), ("new_2015_2024", [False, True, False, False, None]),
    ("not_built", [False, False, True, False, None]), ("undated", [True, True, False, False, None])])
def test_one_rule_says_whether_the_photographs_bear_out_a_claim(stratum, answers):
    pairs = [("built", "built"), ("not", "built"), ("not", "not"), ("built", "not"), ("unsure", "built")]
    assert [m3_score.claim_holds(stratum, *pair) for pair in pairs] == answers


def test_the_accuracy_of_a_table_worked_by_hand(score):
    """100 km2 in all, so a class's share is its area / 100.

    Overall: .10 x .9 + .02 x .6 + .01 x 0 + .87 x .9 = .885. ("Undated" is no answer a photograph
    can give, so its share is never right here.)

    Old buildings. The map is right 9 of 10 times: 90 % +- 1.96 x sqrt(.9 x .1 / 9) = 19.6. In truth
    they cover .10 x .9 + .02 x .3 + .01 x .7 = .103, 10.30 km2, with a variance of (.10^2 x .09
    + .02^2 x .21 + .01^2 x .21) / 9 = 1.11667e-4: +- 1.96 x 1.05672 = 2.07. Found by the map:
    .09 / .103 = 87.4 %, and by his equation 7 the variance is (10^2 x .1262^2 x .09 / 9 + .8738^2 x
    (2^2 x .21 + 1^2 x .21) / 9) / 10.3^2 = .00098970: +- 1.96 x .031460 = 6.2.

    New buildings. 60 % +- 1.96 x sqrt(.24 / 9) = 32.0. In truth .02 x .6 + .01 x .1 + .87 x .1 =
    .100, 10.00 km2, five times the map's 2.00, because one square in ten of the empty land had one.
    Found: .012 / .100 = 12.0 %, with a variance of (2^2 x .88^2 x .24 / 9
    + .12^2 x (1^2 + 87^2) x .09 / 9) / 10^2 = .0117268: +- 1.96 x .108290 = 21.2.
    """
    said = score(TABLE, AREAS)
    assert "Overall accuracy (area-weighted): 88.5 %" in said
    results = "users % 95%CI"

    def numbers(name: str) -> list[str]:
        return line(said, name, results).replace("±", " ").split()[1:]
    assert numbers("built_before_2015") == ["90.0", "19.6", "87.4", "6.2", "10.00", "10.30", "2.07"]
    assert numbers("new_2015_2024")[:6] == ["60.0", "32.0", "12.0", "21.2", "2.00", "10.00"]


def test_the_table_is_printed_as_the_photographs_showed_it(score):
    said = score(TABLE, AREAS)
    assert "columns what the PHOTOS show" in said and "TOLERANCE" not in said
    # Usable squares; then old buildings, new ones, none.
    rows = {name: [int(n) for n in line(said, name, "Confusion matrix").split()[1:]] for name in TABLE}
    assert line(said, "map class").split()[3:] == ["built_before_2", "new_2015_2024", "not_built"]
    assert rows == {"built_before_2015": [10, 9, 0, 1], "new_2015_2024": [10, 3, 6, 1],
                    "undated": [10, 7, 1, 2], "not_built": [10, 0, 1, 9]}


def test_what_could_not_be_judged_is_left_out_and_bounds_the_figure(score):
    """Two of twelve new squares: 6 of 12 if both were wrong, 8 of 12 if both were right. And an
    undated square is right with a building of any age: 7 + 1 of 10."""
    said = score(TABLE, AREAS, not_reached=3)
    assert "Reference: 42 points judged, 40 usable, 2 unsure; 12 not reached yet" in said
    assert "Unsure rate among judged points: 4.8 %" in said
    assert "new_2015_2024            2 of  12 judged (16.7 %)" in said
    shares = "What each map class holds"
    assert "with its 2 unsure points counted all against / all for the claim: 50.0 % / 66.7 %" in said
    undated = said[said.index("\n  undated", said.index(shares)):]
    assert line(undated, "the map's claim holds").split()[4:] == ["8", "of", "10", "80.0", "%", "±", "26.1"]


def test_a_sample_that_is_not_finished_says_so_for_each_class(score):
    """Half of the 80 planned: the interval would be the square root of 2 narrower."""
    said = score(TABLE, AREAS, design={"built_before_2015": 10, "new_2015_2024": 50, "undated": 10, "not_built": 10})
    assert "40/80 usable (50 %)" in said
    assert line(said, "built_before_2015").endswith("fine") and line(said, "new_2015_2024").endswith("TOO FEW to say anything")
    assert "narrow these intervals by roughly 1.4x" in said and "remaining 40 usable points" in said


def test_a_building_that_disappeared_is_a_class_of_its_own(score):
    """No map class claims it, so nothing can be said of the map's accuracy for it, only its area."""
    said = score({**TABLE, "built_before_2015": {"built_before_2015": 9, "lost_2015_2024": 1}}, AREAS)
    assert line(said, "lost_2015_2024", "users % 95%CI").split()[1:5] == ["—", "—", "0.00", "1.00"]


def test_the_real_judgements_give_the_published_figures(score):
    """docs/validation.md, sections 3, 4 and 7. From the two tables that git tracks: how many squares
    of each class the photographs showed to be what, and the land each class covered."""
    counts, areas = pd.read_csv(m3_rescore.COUNTS), pd.read_csv(m3_rescore.AREAS)
    first = counts[counts["reading"] == "first"].groupby(["old", "photographs"])["squares"].sum()
    table = {old: first[old].to_dict() for old in m3_rescore.CLASSES}
    said = score(table, areas.groupby("old")["km2"].sum().to_dict())
    assert "Reference: 911 points judged, 838 usable, 73 unsure" in said
    results = "users % 95%CI"
    for name, users in (("built_before_2015", "98.1 ± 2.7"), ("new_2015_2024", "64.1 ± 9.9"), ("not_built", "98.0 ± 1.2")):
        assert " ".join(line(said, name, results).replace("±", "± ").split()[1:4]) == users
    old = line(said, "built_before_2015", results).split()
    assert old[-3:] == ["324.41", "462.65", "±82.74"]
    shares = said[said.index("What each map class holds"):]
    bounds = {"built_before_2015": "89.5 % / 98.2 %", "new_2015_2024": "51.8 % / 71.1 %",
              "undated": "53.5 % / 78.9 %", "not_built": "96.0 % / 98.1 %"}
    for name, bound in bounds.items():
        assert line(shares[shares.index(f"\n  {name}\n"):], "with its").endswith(bound)
    assert "71.8 % ± 9.6" in line(shares[shares.index("\n  undated\n"):], "the map's claim holds")


def test_answers_about_another_sample_are_refused(tmp_path, capsys):
    """Every sample numbers its squares from p00001, so the ids fit each of them."""
    where = {"p00001": {"lon": -15.5, "lat": 28.0}, "p00002": {"lon": -15.6, "lat": 28.1}}
    for name, points in (("asked", where), ("other", {**where, "p00002": {"lon": -16.5, "lat": 28.3}})):
        (tmp_path / name).mkdir()
        (tmp_path / name / "points.json").write_text(json.dumps({"points": [{"id": i, **p} for i, p in points.items()]}))
    m3_score.same_squares(where, tmp_path / "asked" / "map_claims.json")
    assert capsys.readouterr().out == ""
    with pytest.raises(SystemExit, match="1 of the 2 answers are about other squares"):
        m3_score.same_squares(where, tmp_path / "other" / "map_claims.json")
    # A recheck holds only a part of the squares, under the same names.
    (tmp_path / "part").mkdir()
    (tmp_path / "part" / "points.json").write_text(json.dumps({"points": [{"id": "p00001", **where["p00001"]}]}))
    m3_score.same_squares(where, tmp_path / "part" / "map_claims.json")
    assert capsys.readouterr().out == ""
    # What could not be looked at is said, and does not read as right.
    m3_score.same_squares({**where, "p00002": {}}, tmp_path / "asked" / "map_claims.json")
    assert "NOT CHECKED" in (said := capsys.readouterr().out) and "1 answers" in said
    m3_score.same_squares(where, tmp_path / "gone" / "map_claims.json")
    assert "NOT CHECKED" in capsys.readouterr().out


def test_the_real_answers_fit_their_own_sample_and_the_older_scripts_default_stops(capsys, monkeypatch):
    """The judgements that git tracks, against the sample that git tracks."""
    labels = str(ROOT / "docs/figures/data/m3_labels_30m.json")
    claims = ROOT / "data/processed/m3_30m/map_claims.json"
    monkeypatch.setattr(sys, "argv", ["m3_score.py", "--labels", labels, "--claims", str(claims)])
    assert m3_score.main() == 0
    assert "NOT CHECKED" not in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["m3_score.py", "--labels", str(ROOT / "docs/figures/data/m3_labels.json"), "--claims", str(claims)])
    with pytest.raises(SystemExit, match="500 of the 500 answers are about other squares"):
        m3_score.main()


@pytest.mark.parametrize("more", [("--compare", "--pass1", "m3_labels", "--pass2", "m3_labels_30m"),
                                  ("--labels", "m3_labels", "--strata", "not_built", "--reader", "Z")],
                         ids=["compared with another reading", "to choose the squares of a second reader"])
def test_answers_about_another_sample_are_refused_by_the_recheck_too(monkeypatch, more):
    import m3_recheck

    files = [str(ROOT / f"docs/figures/data/{a}.json") if a.startswith("m3_labels") else a for a in more]
    monkeypatch.setattr(sys, "argv", ["m3_recheck.py", "--sample", "m3_30m", *files])
    with pytest.raises(SystemExit, match="500 of the 500 answers are about other squares"):
        m3_recheck.main()


# --------------------------------------------------------------- the one-pixel tolerance

def test_with_a_tolerance_the_next_pixel_counts_and_the_heading_says_so(toy, tmp_path):
    """Two points on the first new building, called old by the photographs. Beside one stands an old
    building, one pixel away: right thing, wrong place. Beside the other there is none. And an
    undated point, with an old building at one pixel too, stays what the photographs said: nobody
    can photograph "undated"."""
    m3.build(toy, more=[(m3.outline(m3.Patch(42, 45, 126, 129)), "1970-01-01")])
    beside, alone = m3.Patch(90, 91, 44, 45), m3.Patch(46, 47, 94, 95)
    undated = m3.Patch(43, 44, 125, 126)
    points = {"beside": beside, "alone": alone, "undated": undated}
    folder = tmp_path / "sample"
    folder.mkdir()

    def middle(patch):
        west, south, east, north = m3.bounds(m3.GC, patch)
        return {"lon": (west + east) / 2, "lat": (south + north) / 2}
    (folder / "points.json").write_text(json.dumps({"points": [{"id": i, **middle(p)} for i, p in points.items()]}))
    claims = [{"id": i, "island": m3.GC, "stratum_km2": 1.0, "stratum": "undated" if i == "undated" else "new_2015_2024"}
              for i in points]
    (folder / "map_claims.json").write_text(json.dumps({"claims": claims}))
    (tmp_path / "labels.json").write_text(json.dumps(
        {"labels": [{"id": i, "label_2015": "built", "label_2024": "built"} for i in points]}))

    def rows(*more):
        said = toy.run("m3_score.py", "--labels", str(tmp_path / "labels.json"),
                       "--claims", str(folder / "map_claims.json"), *more).said
        return said, {n: line(said, n, "Confusion matrix").split()[1:] for n in ("new_2015_2024", "undated")}
    said, strict = rows()
    assert "TOLERANCE-ADJUSTED" not in said and strict == {"new_2015_2024": ["2", "2"], "undated": ["1", "1"]}
    said, tolerant = rows("--tolerance-px", "1")
    assert "TOLERANCE-ADJUSTED agreement, not what the photos show" in said and "counted as" in said
    assert "photos show " not in said[said.index("What each map class holds"):].split("\n", 1)[1]
    assert tolerant == {"new_2015_2024": ["2", "1", "1"], "undated": ["1", "1", "0"]}
