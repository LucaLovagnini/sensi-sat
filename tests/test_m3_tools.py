"""The scripts around the accuracy figures: why map and photographs disagreed, the second reading,
the sheet to look at, and the check without anybody's judgements."""

from __future__ import annotations

import itertools
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.ndimage import uniform_filter
from toy import m3
from toy import make as plan

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import m3_recheck  # noqa: E402
import m3_review  # noqa: E402
import m3_score  # noqa: E402

GC = m3.GC


def middle(row: int, column: int) -> dict[str, float]:
    west, south, east, north = plan.bounds(GC, plan.Patch(row, row + 1, column, column + 1))
    return {"lon": (west + east) / 2, "lat": (south + north) / 2}


def top(patch) -> int:
    """The first row of a patch."""
    return patch.cells[0].start


def write_sample(folder, points: dict[str, tuple]) -> None:
    """The two files of a sample: {id: (row, column, class of the map)}."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "points.json").write_text(json.dumps(
        {"pixel_m": 30, "points": [{"id": i, **middle(r, c)} for i, (r, c, _) in points.items()]}))
    (folder / "map_claims.json").write_text(json.dumps(
        {"strata": {}, "claims": [{"id": i, "island": GC, "stratum": s} for i, (_, _, s) in points.items()]}))


def write_labels(path, answers: dict[str, tuple], points: dict[str, tuple] | None = None) -> str:
    """{id: (what 2015 shows, what 2024 shows)}."""
    path.write_text(json.dumps({"labels": [
        {"id": i, "label_2015": a, "label_2024": b, **(middle(*points[i][:2]) if points else {})}
        for i, (a, b) in answers.items()]}))
    return str(path)


# ------------------------------------------------------------------ the map that was judged

def test_the_old_map_is_the_register_on_the_10_m_grid_inside_the_coast(toy, monkeypatch):
    m3.build(toy, more=[(m3.outline(plan.Patch(3, 9, 42, 48)), "1990-01-01")])                 # one at sea
    import m3_old_map

    with m3_old_map.ten_metre_map(GC) as src:
        years = src.read(1)
        assert src.transform.a == pytest.approx(plan.PIXEL) and years.shape == plan.corner(GC)[2:]
    expected = np.zeros_like(years)
    for patch, code in ((m3.OLD, 71), (m3.NEW, 119), (m3.UNDATED, 255), (m3.FUTURE, 127), (m3.MIXED_OLD, 81),
                        (m3.MIXED_NEW, 121)):                                                   # year - 1899
        expected[patch.cells] = code
    assert np.array_equal(years, expected)


# ------------------------------------------------------------------- why they disagreed

POINTS = {"a": (50, 50, "built_before_2015"), "b": (45, 95, "new_2015_2024"), "c": (46, 96, "new_2015_2024"),
          "d": (47, 97, "new_2015_2024"), "e": (44, 122, "undated"), "f": (45, 123, "undated"),
          "g": (62, 50, "not_built"), "h": (180, 60, "not_built"), "i": (50, 55, "built_before_2015")}
ANSWERS = {"a": ("built", "built"), "b": ("not", "built"), "c": ("built", "built"), "d": ("not", "not"),
           "e": ("built", "built"), "f": ("not", "not"), "g": ("not", "built"), "h": ("built", "built"),
           "i": ("unsure", "built")}


def other_ids(labels: str, folder) -> tuple[str, str, str]:
    """The same answers as a second reader gives them back, and the option that names their table."""
    rows = json.loads(Path(labels).read_text())["labels"]
    squares = [{"id": f"s{n:04d}", "real": r["id"], "lon": r["lon"], "lat": r["lat"]} for n, r in enumerate(rows, 1)]
    (folder / "b.json").write_text(json.dumps({"interpreter": "B", "sample": "1a2b", "labels": [
        {**r, "id": s["id"]} for r, s in zip(rows, squares, strict=True)]}))
    (folder / "elsewhere.json").write_text(json.dumps({"reader": "B", "sample": "1a2b", "points": squares}))
    return str(folder / "b.json"), "--table", str(folder / "elsewhere.json")


@pytest.fixture
def diagnosis(toy, tmp_path):
    from sensisat import layers
    from sensisat.catalog import _slug
    from sensisat.raster import write_cog

    m3.build(toy)

    def run(points=None, answers=None, percent=None, *options: str, second_reader=False) -> str:
        """With more points than those above, their answers, more ground that is sealed, and options."""
        points, answers = {**POINTS, **(points or {})}, {**ANSWERS, **(answers or {})}
        write_sample(tmp_path / "sample", points)
        labels = write_labels(tmp_path / "labels.json", answers, points)
        if second_reader:
            labels, *table = other_ids(labels, tmp_path)
            options = (*options, *table)
        # The ground around "e" is sealed for 90 %, "f" lies in the open, inside a greenhouse parcel.
        transform, shape = layers.for_island(GC)
        sealed, glass = np.zeros(shape, "uint8"), np.zeros(shape, "uint8")
        for place, value in {(44, 122): 90, **(percent or {})}.items():
            sealed[place] = value
        glass[45, 123] = 1
        for name, values in (("density-current", sealed), ("covered-agriculture", glass)):
            write_cog(toy.processed / name / f"{_slug(GC)}.tif", values, transform, "EPSG:4326")
        return toy.run("m3_diagnose.py", "--labels", labels,
                       "--sample", str(tmp_path / "sample" / "map_claims.json"), *options).said
    return run


def test_a_disagreement_is_measured_from_the_nearest_building(diagnosis):
    """A point on a building is 0 m from one. "g" is in the third row below the old town: 3 rows of
    9.93 m (a pixel is 8.98315e-5 degrees, and the script takes 110,540 m for one) are 29.8 m.
    Around "h" there is nothing for 200 m, which is no distance and enters no median."""
    said = diagnosis()
    assert re.search(r"built_before_2015 -> built_before_2015 +n=  1  median +0\.0 m$", said, re.M)
    assert re.search(r"not_built -> new_2015_2024 +n=  1  median +29\.8 m   <-- DISAGREES$", said, re.M)
    assert re.search(r"not_built -> built_before_2015 +n=  1  median +— m  \(1 beyond 200 m, excluded\)   <-- DIS", said)
    assert re.search(r"^ +h  nothing within 200 m$", said, re.M) and re.search(r"^ +g +29\.8 m$", said, re.M)
    assert "n=  2" not in said.split("2. INDEPENDENT")[0], "the unsure point was counted"


def test_an_undated_building_that_is_there_is_no_disagreement(diagnosis):
    """ "Undated" says only that a building is there, and the photographs show one of some age."""
    said = diagnosis({"e2": (44, 123, "undated")}, {"e2": ("not", "built")})
    for seen, disagrees in (("built_before_2015", False), ("new_2015_2024", False), ("not_built", True)):
        line = re.search(rf"^ +undated -> {seen} .*$", said, re.M)[0]
        assert ("DISAGREES" in line) == disagrees, line


def test_a_square_is_read_whole_when_it_is_larger_than_a_pixel(diagnosis):
    """The question of the 30 m run is "anywhere in the square". The middle pixel of "n" and of "u" lies
    one row above a building, which is in the square: a new one, and an undated one where the ground is
    sealed for 70 %. "g" is three rows from the old town, and its square's edge two."""
    points = {"n": (top(m3.NEW) - 1, 95, "new_2015_2024"), "u": (top(m3.UNDATED) - 1, 122, "undated")}
    answers, percent = {"n": ("built", "built"), "u": ("built", "built")}, {(top(m3.UNDATED), 123): 70, (44, 122): 0}

    def read(*options):
        said = diagnosis(points, answers, percent, *options)
        distances, rest = said.split("2. INDEPENDENT")
        return (float(re.search(r"new_2015_2024 -> built_before_2015 +n=  2  median +([\d.]+) m", distances)[1]),
                float(re.search(r"not_built -> new_2015_2024 +n=  1  median +([\d.]+) m", distances)[1]),
                re.findall(r"median Copernicus sealing +: (\d+) %", rest)[0],
                re.search(r"ALREADY BUILT in 2015 \(n=(\d)\)", rest)[1])

    assert read() == (pytest.approx(9.93 / 2, abs=.1), 29.8, "0", "1")
    assert read("--unit-px", "3") == (0, 19.9, "70", "2")


def test_the_undated_points_are_compared_with_other_products(diagnosis):
    said = diagnosis().split("2. INDEPENDENT")[1]
    built, nothing = said.split("undated, photos show NOTHING built")
    assert re.search(r"median Copernicus sealing +: 90 %\n +inside a mapped greenhouse +: 0 / 1", built)
    assert re.search(r"median Copernicus sealing +: 0 %\n +inside a mapped greenhouse +: 1 / 1", nothing)


def test_the_answers_of_a_second_reader_are_diagnosed_through_their_table(diagnosis):
    assert diagnosis(second_reader=True) == diagnosis()


def test_a_sheet_of_a_second_readers_answers_is_made_through_their_table(toy, tmp_path):
    points = {i: p for i, p in SECOND.items() if p[2] == "undated"}
    write_sample(toy.processed / "m3_30m", points)
    labels = write_labels(tmp_path / "labels.json", {i: ("not", "not") for i in points}, points)
    sheets = []
    for given in ([labels], other_ids(labels, tmp_path)):
        toy.run("m3_review.py", "--labels", *given, "--out", str(tmp_path / "sheet.html"))
        sheets.append((tmp_path / "sheet.html").read_text())
    assert sheets[0] == sheets[1] and "you said not / not" in sheets[0]


def test_a_median_is_the_one_in_the_middle(diagnosis):
    """Of several points, and not their mean, the first or the largest. Three below the old town are 3, 4
    and 11 rows of 9.93 m from it; three undated ones are sealed for 90, 35 and 40 %, and
    three without a building for 0, 60 and 5 %."""
    more = {"g2": (63, 50, "not_built"), "g3": (70, 50, "not_built"),
            "e2": (44, 123, "undated"), "e3": (44, 124, "undated"),
            "f2": (46, 123, "undated"), "f3": (46, 124, "undated")}
    said = diagnosis(more, {"g2": ("not", "built"), "g3": ("not", "built"), "e2": ("built", "built"), "e3": ("built", "built"),
                            "f2": ("not", "not"), "f3": ("not", "not")},
                     {(44, 123): 35, (44, 124): 40, (46, 123): 60, (46, 124): 5})
    assert re.search(r"not_built -> new_2015_2024 +n=  3  median +39\.7 m ", said)
    assert re.findall(r"median Copernicus sealing +: (\d+) %", said) == ["40", "5"]


def test_the_year_of_the_map_is_given_for_each_outcome(diagnosis):
    said = diagnosis().split("3. YEAR")[1]
    for outcome in ("photos AGREE", "photos show it ALREADY BUILT in 2015", "photos show NOTHING at either date"):
        assert re.search(rf"{outcome} \(n=1\):\n +{{2018: 1}}", said), outcome


# ---------------------------------------------------------------------- the second reading

SECOND = {f"n{i}": (45, 90 + i, "new_2015_2024") for i in range(6)} | {
    f"u{i}": (44 + i, 121, "undated") for i in range(4)} | {"z": (180, 60, "not_built")}


def test_the_second_reading_gets_every_judged_point_of_its_classes_and_no_mark(toy, tmp_path):
    write_sample(toy.processed / "m3_30m", SECOND)
    answers = {i: ("not", "built") for i in SECOND if i != "n5"}                     # n5 was never reached
    labels = write_labels(tmp_path / "labels.json", answers)
    said = toy.run("m3_recheck.py", "--labels", labels).said
    out = toy.processed / "m3_30m_recheck"
    points = json.loads((out / "points.json").read_text())
    assert {p["id"] for p in points["points"]} == set(SECOND) - {"z", "n5"} and points["pixel_m"] == 30
    assert all(set(p) == {"id", "lon", "lat"} for p in points["points"])
    order = [p["id"] for p in points["points"]]
    assert order != sorted(order) and "9 points" in said
    toy.run("m3_recheck.py", "--labels", labels, "--out", "again")
    assert (toy.processed / "again" / "points.json").read_text() == (out / "points.json").read_text()


#: As m3_sample.py numbers them: class after class, so that the number alone tells the class.
BLOCKS = [("built_before_2015", 40), ("new_2015_2024", 20), ("undated", 20), ("not_built", 160)]


@pytest.fixture
def second(tmp_path, monkeypatch, capsys):
    """Make the file for reader B from a sample numbered in blocks. Returns how, and what was there."""
    classes = [name for name, n in BLOCKS for _ in range(n)]
    claims = [{"id": f"p{n:05d}", "stratum": c, "stratum_km2": 1.0, "island": GC} for n, c in enumerate(classes, 1)]
    points = [{"id": c["id"], "lon": round(-15.9 + n * .0012345, 7), "lat": round(27.7 + (n * 37 % 240) * .0023456, 7)}
              for n, c in enumerate(claims)]
    np.random.default_rng(1).shuffle(points)
    folder = tmp_path / "processed" / "m3_30m"
    folder.mkdir(parents=True)
    (folder / "points.json").write_text(json.dumps({"island": "Canary Islands", "pixel_m": 30, "points": points}))
    (folder / "map_claims.json").write_text(json.dumps({"strata": {}, "claims": claims}))
    first = tmp_path / "first.json"
    first.write_text(json.dumps({"labels": [{**p, "label_2015": "built", "label_2024": "not", "note": "my secret"} for p in points]}))
    for module in (m3_recheck, m3_score):
        monkeypatch.setattr(module, "INTERIM", tmp_path / "interim")
    monkeypatch.setattr(m3_recheck, "PROCESSED", tmp_path / "processed")

    def run(*options: str, strata=("not_built", "built_before_2015")) -> SimpleNamespace:
        monkeypatch.setattr(sys, "argv", ["m3_recheck.py", "--labels", str(first), "--strata", *strata, "--reader", "B", *options])
        m3_recheck.main()
        page = (tmp_path / "interim" / "judge-B.html").read_text()
        return SimpleNamespace(page=page, said=capsys.readouterr().out, first=first, folder=tmp_path / "interim", claims=folder / "map_claims.json",
                               data=json.loads(re.search(r"window\.M3 = (.*);</script>", page)[1]),
                               table=json.loads((tmp_path / "interim" / "judge-B-table.json").read_text()),
                               stratum={c["id"]: c["stratum"] for c in claims}, place={(p["lon"], p["lat"]): p["id"] for p in points})
    return run


def answers_of(made, path, answer=lambda stratum: ("not", "not"), **head) -> str:
    """What reader B downloads: the ids of their file, and an answer for each square by its class."""
    real = {p["id"]: p["real"] for p in made.table["points"]}
    rows = [{**p, **dict(zip(("label_2015", "label_2024"), answer(made.stratum[real[p["id"]]]), strict=True))} for p in made.data["points"]]
    path.write_text(json.dumps({"interpreter": "B", "sample": made.data["sample"], "labels": rows, **head}))
    return str(path)


def test_nothing_in_the_file_for_a_second_reader_tells_the_class(second):
    """Neither the class nor an answer, and no id of the sample, whose number gives the class away.
    The new ids are the places in the file, and a class is not earlier in it than the other."""
    made = second()
    assert set(made.data) == {"reader", "sample", "island", "points"} and made.data["reader"] == "B"
    assert all(set(p) == {"id", "lon", "lat"} for p in made.data["points"])
    assert not re.search(r"\bp\d{5}\b", made.page) and "secret" not in made.page
    squares = made.data["points"]
    assert [p["id"] for p in squares] == [f"s{n:04d}" for n in range(1, 201)]
    is_built = np.array([made.stratum[made.place[p["lon"], p["lat"]]] == "built_before_2015" for p in squares])
    assert is_built.sum() == 40
    # The mean place of 40 out of 200 is 99.5, with a standard error of sqrt((200² - 1) / 12 x 160 / 199 / 40) = 8.2.
    # In blocks it would be 19.5 or 179.5. Chance goes beyond 5 standard errors about once in two million.
    assert abs(np.flatnonzero(is_built).mean() - 99.5) < 5 * 8.2
    assert np.array_equal(is_built, [made.stratum[p["real"]] == "built_before_2015" for p in made.table["points"]])


def test_the_order_for_a_second_reader_cannot_be_drawn_again_from_the_public_seed(second, tmp_path):
    """Undone with the seed in the script, the order would give back the classes, one after the other."""
    made = second()
    (tmp_path / "interim" / "judge-B-table.json").unlink()
    again = second()
    assert [p["lon"] for p in again.data["points"]] != [p["lon"] for p in made.data["points"]]
    assert again.data["sample"] != made.data["sample"]


def test_the_table_stays_with_the_owner_and_is_never_replaced(second):
    import subprocess
    made = second()
    assert "judge-B-table.json" in made.said and "do not send it" in made.said
    assert made.table["sample"] not in made.page.replace(json.dumps(made.data["sample"]), "")
    assert subprocess.run(["git", "check-ignore", "-q", "data/interim/judge-B-table.json"], cwd=ROOT).returncode == 0
    assert second().page == made.page, "the same squares again are the same file"
    with pytest.raises(SystemExit, match="other squares or another reader"):
        second(strata=("undated",))
    assert json.loads((made.folder / "judge-B-table.json").read_text()) == made.table
    assert (made.folder / "judge-B.html").read_text() == made.page


def test_the_answers_of_a_second_reader_are_scored_through_the_table(second, tmp_path, monkeypatch, capsys):
    """Right about every building, and one building seen on every square that the map calls empty."""
    made = second()
    path = answers_of(made, tmp_path / "b.json", lambda s: ("built", "built") if s == "built_before_2015" else ("not", "built"))
    monkeypatch.setattr(sys, "argv", ["m3_score.py", "--labels", path, "--claims", str(made.claims)])
    m3_score.main()
    said = capsys.readouterr().out
    assert "200 points judged, 200 usable" in said
    assert re.search(r"built_before_2015 +40 +40 +0$", said, re.M) and re.search(r"not_built +160 +0 +160$", said, re.M)
    monkeypatch.setattr(sys, "argv", ["m3_recheck.py", "--compare", "--sample", "m3_30m", "--pass1", str(made.first), "--pass2", path])
    m3_recheck.main()
    assert "200 points judged in both passes" in capsys.readouterr().out


def test_answers_without_their_table_or_with_another_one_are_refused(second, tmp_path):
    made = second()
    good = made.folder / "judge-B-table.json"
    path = answers_of(made, tmp_path / "b.json")
    assert set(m3_score.read_labels(path)) == {p["real"] for p in made.table["points"]}

    other = tmp_path / "other.json"
    swapped = [{**p, "lon": q["lon"], "lat": q["lat"], "real": q["real"]}
               for p, q in zip(made.table["points"], reversed(made.table["points"]), strict=True)]
    for wrong in ({"sample": "00000000"}, {"points": made.table["points"][1:]}, {"points": swapped}):
        other.write_text(json.dumps({**made.table, **wrong}))
        with pytest.raises(SystemExit, match="other squares"):
            m3_score.read_labels(path, other)
    good.rename(tmp_path / "moved.json")
    with pytest.raises(SystemExit, match="give its place with --table"):
        m3_score.read_labels(path)
    assert m3_score.read_labels(path, tmp_path / "moved.json")
    with pytest.raises(SystemExit, match="names no sample"):
        m3_score.read_labels(made.first, tmp_path / "moved.json")


def test_answers_whose_ids_are_not_in_the_sample_are_not_scored_as_unanswered(second, tmp_path, monkeypatch):
    made = second()
    path = answers_of(made, tmp_path / "b.json", sample=None)
    monkeypatch.setattr(sys, "argv", ["m3_score.py", "--labels", path, "--claims", str(made.claims)])
    with pytest.raises(SystemExit, match="no square of"):
        m3_score.main()


def test_a_word_in_the_sample_cannot_end_the_script_of_the_file():
    page = m3_recheck.one_file({"island": "</script><b>", "sample": "1", "points": []}, "B")
    assert "</script><b>" not in page and json.loads(re.search(r"window\.M3 = (.*);</script>", page)[1])["island"] == "</script><b>"


def test_the_reader_is_a_short_label_and_not_a_full_name():
    import argparse
    assert m3_recheck.reader_label("B") == "B"
    for name in ("Ana Perez", "", "a" * 21, "../B"):
        with pytest.raises(argparse.ArgumentTypeError):
            m3_recheck.reader_label(name)


def test_another_sample_does_not_take_the_place_of_one_that_was_answered(toy, tmp_path):
    write_sample(toy.processed / "m3_30m", SECOND)
    labels = write_labels(tmp_path / "labels.json", {i: ("not", "built") for i in SECOND})
    toy.run("m3_recheck.py", "--labels", labels)
    files = {p: p.read_bytes() for p in (toy.processed / "m3_30m_recheck").iterdir()}
    with pytest.raises(SystemExit, match="holds another sample"):
        toy.run("m3_recheck.py", "--labels", labels, "--strata", "not_built")
    assert {p: p.read_bytes() for p in files} == files
    toy.run("m3_recheck.py", "--labels", labels)                                       # the same one again is fine


@pytest.fixture
def compared(toy, tmp_path):
    """Compare two readings: {id: (first answer, second answer)}."""
    write_sample(toy.processed / "m3_30m", SECOND)

    def run(answers: dict[str, tuple], *more: str) -> str:
        passes = [write_labels(tmp_path / f"{k}.json", {i: a[k] for i, a in answers.items()}) for k in (0, 1)]
        return toy.run("m3_recheck.py", "--compare", "--pass1", passes[0], "--pass2", passes[1], *more).said
    return run


OLDER, NEWER, NONE, UNSURE = ("built", "built"), ("not", "built"), ("not", "not"), ("unsure", "unsure")


def test_the_share_of_changed_answers_is_given_for_each_class(compared):
    said = compared({"n0": (NEWER, NEWER), "n1": (OLDER, NEWER), "n2": (NEWER, NEWER), "u0": (OLDER, OLDER),
                     "n3": ((None, None), NEWER)}, "--verbose")
    assert "4 points judged in both passes" in said
    assert re.search(r"identical in both passes : +3  \(75\.0 %\)", said) and re.search(r"changed +: +1  \(25\.0 %\)", said)
    assert re.search(r"new_2015_2024 +1 of +3 changed \(33\.3 %\)", said)
    assert re.search(r"n1  new_2015_2024 +built/built  ->  not/built", said)
    assert "nothing to compare" in compared({"n3": ((None, None), NEWER)})


def direction(said: str) -> tuple[int, int]:
    return tuple(int(re.search(rf"{words} +: (\d+)", said)[1]) for words in ("toward what the map claims", "away from it"))


def test_a_change_towards_the_map_is_one_that_makes_its_claim_true(compared):
    """A new building: the claim is true when the photographs show none in 2015 and one in 2024.
    An undated one: true when they show a building of any age, so old to new is no direction."""
    assert direction(compared({"n0": (OLDER, NEWER), "n1": (NONE, NEWER), "n2": (NEWER, OLDER), "n3": (OLDER, NONE),
                               "u0": (NONE, OLDER), "u1": (NONE, NEWER), "u2": (OLDER, NONE), "u3": (OLDER, NEWER),
                               })) == (4, 2)


def test_to_doubt_is_no_direction(compared):
    """From "a building of before 2015" to "I cannot tell" counted as a step towards the map's "new"."""
    said = compared({"n0": (OLDER, UNSURE), "n1": (UNSURE, OLDER), "u0": (OLDER, UNSURE), "u1": (UNSURE, NONE)})
    assert direction(said) == (0, 0) and "4 with an unsure answer" in said


def doubts(said: str, name: str) -> list[int]:
    """[decided for the map, against it, was for it, was against it], of the answers with one doubt."""
    table = said[said.index("The answers with a doubt"):]
    return [int(n) for n in re.findall(r"(\d+) (?:for|against)", next(r for r in table.splitlines() if name in r))]


def test_the_doubts_are_told_apart_by_where_they_went(compared):
    """New: two doubts became a new building and one an old one, and one new building became a doubt.
    Undated: a building of any age is on the map's side."""
    said = compared({"n0": (UNSURE, NEWER), "n1": (UNSURE, NEWER), "n2": (UNSURE, OLDER), "n3": (NEWER, UNSURE),
                     "u0": (UNSURE, OLDER), "u1": (UNSURE, NEWER), "u2": (NONE, UNSURE), "u3": (OLDER, NONE)})
    assert doubts(said, "new_2015_2024") == [2, 1, 1, 0]
    assert doubts(said, "undated") == [2, 0, 0, 1]


def test_the_two_real_readings_are_as_the_document_says(monkeypatch, tmp_path, capsys):
    """docs/validation.md, section 7: 228 squares read twice, 173 the same, 10 flat contradictions.
    Of the new class 17 doubts were decided, 16 on the map's side; of the undated one 6 with nothing
    built, 4 with an old building and 3 with a new one."""
    data = ROOT / "docs" / "figures" / "data"
    first, second = (json.loads((data / f"m3_labels_30m{n}.json").read_text())["labels"] for n in ("", "_pass2"))
    monkeypatch.setattr(m3_recheck, "PROCESSED", tmp_path)
    (tmp_path / "m3_30m").mkdir()
    # Which class each square was of is not in git. The draw numbered them class by class, 114 of
    # each: 115 to 228 are the new ones, and 229 to 342 the undated.
    (tmp_path / "m3_30m" / "map_claims.json").write_text(json.dumps(
        {"claims": [{"id": r["id"], "stratum": "new_2015_2024" if int(r["id"][1:]) <= 228 else "undated"}
                    for r in second]}))
    monkeypatch.setattr(sys, "argv", ["m3_recheck.py", "--compare", "--pass1", str(data / "m3_labels_30m.json"),
                                      "--pass2", str(data / "m3_labels_30m_pass2.json")])
    m3_recheck.main()
    said = capsys.readouterr().out
    assert "228 points judged in both passes" in said and re.search(r"changed +: +55  \(24\.1 %\)", said)
    assert "45 with an unsure answer" in said and direction(said) == (6, 2)
    assert doubts(said, "new_2015_2024")[:2] == [16, 1] and doubts(said, "undated")[:2] == [4 + 3, 6]
    answer = {r["id"]: (r["label_2015"], r["label_2024"]) for r in first}
    pairs = [(answer[r["id"]], (r["label_2015"], r["label_2024"])) for r in second]
    assert sum(a != b and "unsure" not in a + b for a, b in pairs) == 10


# ------------------------------------------------------------------- the sheet to look at

def test_a_picture_is_asked_for_with_the_latitude_first(monkeypatch):
    """The map service takes south, west, north, east for this kind of coordinate. The other way
    round it answers with a picture of another place. 150 m around the point: 75 m are
    75 / 110,540 = 0.000678 degrees north and south, and at 28 N 0.000763 east and west."""
    for recent, words in ((False, "PNOA2015"), (True, "OI.OrthoimageCoverage")):
        url = m3_review.chip_url(-15.5, 28.0, recent)
        box = [float(v) for v in re.search(r"bbox=([^&]+)&", url)[1].split(",")]
        assert box == pytest.approx([28 - 0.000678, -15.5 - 0.000763, 28 + 0.000678, -15.5 + 0.000763], abs=1e-6)
        assert f"layers={words}&" in url


def test_the_sheet_hides_the_answers_and_colours_them_by_the_claim(toy, tmp_path):
    """Undated: any building makes the claim true. Unsure is neither right nor wrong. A building
    that was there and is gone bears out no claim of the map of today."""
    answers = {"u0": OLDER, "u1": NEWER, "u2": NONE, "u3": UNSURE, "n0": OLDER, "z": ("built", "not")}
    write_sample(toy.processed / "m3_30m", SECOND)
    labels, out = write_labels(tmp_path / "labels.json", answers), tmp_path / "sheet.html"
    said = toy.run("m3_review.py", "--labels", labels, "--out", str(out)).said
    sheet = out.read_text()
    assert "4 points" in said
    # Each answer in a fold of its own, closed, and nothing that opens them all.
    assert len(re.findall(r'<details class="answer \w*"><summary>Show the answer</summary>', sheet)) == 4
    assert "<button" not in sheet and "<script" not in sheet and "<details open" not in sheet
    colours = {pid: colour for pid, colour in re.findall(
        r'class="id">(\w+) .*?class="answer (\w*)"', sheet, re.S)}
    assert colours == {"u0": "agree", "u1": "agree", "u2": "disagree", "u3": ""}

    toy.run("m3_review.py", "--labels", labels, "--out", str(out), "--only", "disputed")
    assert re.findall(r'class="id">(\w+) ', out.read_text()) == ["u2"]
    toy.run("m3_review.py", "--labels", labels, "--out", str(out), "--stratum", "new_2015_2024")
    assert re.findall(r'class="id">(\w+) .*?class="answer (\w*)"', out.read_text(), re.S) == [("n0", "disagree")]
    toy.run("m3_review.py", "--labels", labels, "--out", str(out), "--stratum", "not_built")
    assert re.findall(r'class="id">(\w+) .*?class="answer (\w*)"', out.read_text(), re.S) == [("z", "disagree")]


# ------------------------------------------------------- the check without the interpreter

@pytest.fixture
def dating(toy):
    """Imported here and not at the top, so that it goes with the toy, and the maps it keeps open."""
    import m3_dating_independent
    return m3_dating_independent


def test_the_share_that_was_there_already_is_read_between_two_anchors(dating, monkeypatch, capsys):
    """In every band of density, the share of old buildings in the 7 x 7 pixels around: how often WSF
    2015, a satellite map, sees something on the new buildings, against how often on old ones and on
    empty ground. Made up here, and not the same in the country as in the town:

    under 20 %: 6 in ten of the old, 2 of the empty, 3 of the new. From 2 to 6, 3 is a quarter.
    from 20 % on: 9 in ten of the old, 1 of the empty, 7 of the new. From 1 to 9, 7 is three quarters.
    """
    rows, columns = plan.LAND[GC].cells
    years, seen = (np.zeros(plan.corner(GC)[2:], kind) for kind in ("uint8", bool))
    # Scattered by chance: in regular rows, the old and the new ones would each have a density of
    # their own, and only the edges would be compared.
    chance = np.random.default_rng(3)
    height, width = years[rows, columns].shape
    country = chance.choice([71, 119, 0, 255], (height, width // 2), p=[.10, .44, .45, .01])
    town = chance.choice([71, 119, 0, 255], (height, width - width // 2), p=[.40, .39, .20, .01])
    years[rows, columns] = np.hstack([country, town])
    density = uniform_filter((years == 71).astype("float32"), size=7, mode="constant")
    edges, land = dating.BINS, np.zeros_like(seen)
    land[rows, columns] = True
    shares = {}
    for low, high in itertools.pairwise(edges):
        old, empty, new = (.6, .2, .3) if high <= .20 else (.9, .1, .7)
        for code, share in ((71, old), (0, empty), (119, new)):
            places = np.flatnonzero((years == code) & land & (density >= low) & (density < high))
            seen.flat[chance.permutation(places)[:round(share * places.size)]] = True
            shares[low, code] = places.size

    from sensisat.grid import CRS, for_island
    transform, shape = for_island(GC)

    class Map:
        def read(self, band):
            return years
    Map.transform, Map.shape, Map.crs = transform, shape, CRS
    monkeypatch.setattr(dating, "ISLANDS", [GC])
    monkeypatch.setattr(dating, "ten_metre_map", lambda island: Map())
    monkeypatch.setattr(dating, "wsf2015_on_grid", lambda *grid: seen)
    dating.main()
    said = capsys.readouterr().out
    bands = {int(low) / 100: (int(count.replace(",", "")), float(share)) for low, count, share in re.findall(
        r"^ +(\d+)%-\d+% +([\d,]+) .* ([\d.]+)%$", said, re.M)}
    assert {.05, .10, .20, .35} <= set(bands), "too few places in a band for the script to use it"
    for low, (count, share) in bands.items():
        assert count == shares[low, 119] and share == pytest.approx(25 if low < .20 else 75, abs=4)
    pooled = float(re.search(r"weighted by pixel count: ([\d.]+)%", said)[1])
    whole = sum(count for count, _ in bands.values())
    assert pooled == pytest.approx(sum(count * (25 if low < .20 else 75) for low, (count, _) in bands.items()) / whole, abs=1.5)


def test_the_satellite_map_is_put_on_our_grid_from_every_tile(dating):
    """ACROSS lies over the edge of two tiles."""
    from sensisat.datasets import wsf
    from sensisat.grid import CRS, for_island

    wsf.fetch_tiles("wsf2015", plan.BOXES[GC], quiet=True)
    seen = dating.wsf2015_on_grid(*for_island(GC), CRS)
    assert all(seen[patch.cells].all() for patch in plan.EVOLUTION[GC])
    assert seen.sum() == sum(patch.pixels for patch in plan.EVOLUTION[GC])
