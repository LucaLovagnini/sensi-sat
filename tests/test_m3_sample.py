"""Which squares are drawn for the accuracy assessment: the right ground, enough of each class,
and nothing in the interpreter's list that gives the map's answer away."""

from __future__ import annotations

import json
import sys

import numpy as np
import pytest
from toy import m3
from toy import make as plan

from sensisat import encoding as enc
from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import m3_sample  # noqa: E402

GC = m3.GC


def year(calendar: int) -> int:
    return calendar - enc.YEAR_OFFSET


# ------------------------------------------------------------------------- the classes

def test_a_square_takes_its_oldest_year_and_is_land_when_most_of_it_is():
    """Worked by hand, squares of 2 x 2. First: 2018 beside 1990, so 1990. Second: 2020 beside a
    building without a year, and the known year wins. Third, half a square at the edge, filled
    up with nothing: no year at all, so undated; one pixel of land in four is not most of it."""
    U = enc.UNDATED
    years = np.array([[year(2018), 0, 0, year(2020), U], [year(1990), 0, U, 0, 0]], "uint8")
    land = np.array([[1, 1, 1, 0, 1], [1, 0, 1, 0, 0]], bool)
    oldest, mostly_land = m3_sample.coarsen(years, land, 2)
    assert oldest.tolist() == [[year(1990), year(2020), U]]
    assert mostly_land.tolist() == [[True, False, False]]


def test_every_year_is_in_one_class_and_the_newest_in_none():
    """The photographs are of 2015 and 2024, so a building of 2025 cannot be judged. Sea is no class."""
    years = np.array([[0, year(1900), year(2015), year(2016), year(2024), year(2025), enc.UNDATED]], "uint8")
    masks = m3_sample.strata_masks(years, np.ones_like(years, bool))
    assert {name: np.flatnonzero(mask[0]).tolist() for name, mask in masks.items()} == {
        "not_built": [0], "built_before_2015": [1, 2], "new_2015_2024": [3, 4], "undated": [6]}
    assert not any(mask.any() for mask in m3_sample.strata_masks(years, np.zeros_like(years, bool)).values())


# --------------------------------------------------------------------- how many of each

def test_the_number_of_points_is_that_of_the_formula():
    """Olofsson's equation 13, by hand. Shares .98, .01, .005 and .005, expected accuracies .99,
    .90, .70 and .60, so S is .0994987, .3, .4582576 and .4898979, and the sum of share x S is
    .0975087 + .003 + .0022913 + .0024495 = .1052495. For 2 % at 95 % the standard error is
    .02 / 1.96 = .0102041. The square of their quotient, 10.31445, is 106.39: 107 points."""
    areas = {"not_built": 98.0, "built_before_2015": 1.0, "new_2015_2024": 0.5, "undated": 0.5}
    plan_ = m3_sample.design(areas, 2.0)
    assert plan_["sigma"] == pytest.approx(0.1052495, abs=1e-6)
    assert plan_["n_formula"] == 107
    # 105 of them would go to the empty land, 1 to the old buildings: each class gets 100 at least.
    assert plan_["usable"] == {"not_built": 105, "built_before_2015": 100, "new_2015_2024": 100, "undated": 100}
    # A fifth may turn out impossible to judge: 100 / 0.8 = 125, 105 / 0.8 = 131.25.
    assert plan_["draw"] == {"not_built": 132, "built_before_2015": 125, "new_2015_2024": 125, "undated": 125}


def test_more_points_can_be_asked_for_on_the_empty_land_alone():
    areas = {"not_built": 98.0, "built_before_2015": 1.0, "new_2015_2024": 0.5, "undated": 0.5}
    more = m3_sample.design(areas, 2.0, not_built_usable=500, unsure_allowance=0.0)
    assert more["draw"] == {"not_built": 500, "built_before_2015": 100, "new_2015_2024": 100, "undated": 100}


# ------------------------------------------------------------------ the draw, on the toy

@pytest.fixture
def drawn(toy, tmp_path):
    """The sample of the assessment, squares of 30 m, from the 5 m layer: the two files and what was said."""
    m3.build(toy)

    def draw(*more: str, out: str = "sample"):
        folder = tmp_path / out
        said = toy.run("m3_sample.py", "--islands", GC, "--unit-px", "3", "--out", str(folder), *more).said
        if not folder.exists():
            return said, None, None
        return said, json.loads((folder / "points.json").read_text()), json.loads((folder / "map_claims.json").read_text())
    return draw


def square_of(point: dict) -> tuple[int, int]:
    """Row and column of the 10 m pixel in the middle of the point's square."""
    west, _, _, north = plan.bounds(GC, plan.Patch(0, 1, 0, 1))
    return int((north - point["lat"]) / plan.PIXEL), int((point["lon"] - west) / plan.PIXEL)


def inside(patch: plan.Patch, at: tuple[int, int]) -> bool:
    return patch.r0 <= at[0] < patch.r1 and patch.c0 <= at[1] < patch.c1


def test_each_class_is_measured_and_drawn_from_its_own_ground(drawn):
    """125 squares are wanted of each class built on, which have 37, 9 and 4: all come in, and the
    script says how many are missing. Of the empty land, 98.6 % of the island, the formula wants
    102 x 0.986 = 101 to judge, so 101 / 0.8 = 127 to draw."""
    said, points, claims = drawn()
    where = {p["id"]: square_of(p) for p in points["points"]}
    of = {name: [c for c in claims["claims"] if c["stratum"] == name] for name in m3.SQUARES}
    assert {name: len(found) for name, found in of.items()} == {
        "built_before_2015": 37, "new_2015_2024": 9, "undated": 4, "not_built": 127}
    for lost, name in ((88, "built_before_2015"), (116, "new_2015_2024"), (121, "undated")):
        assert f"! {name}: {lost} of 125 points lost" in said

    old = [where[c["id"]] for c in of["built_before_2015"]]
    assert sum(inside(m3.OLD, at) for at in old) == 36 and sum(inside(plan.Patch(90, 93, 42, 45), at) for at in old) == 1
    assert all(inside(m3.NEW, where[c["id"]]) and c["map_year"] == 2018 for c in of["new_2015_2024"])
    assert all(inside(m3.UNDATED, where[c["id"]]) and c["map_year"] == -1 for c in of["undated"])
    built = [patch for patch, _ in m3.BUILDINGS]
    for c in of["not_built"]:
        assert c["map_year"] == 0 and inside(plan.LAND[GC], where[c["id"]])
        assert not any(inside(patch, where[c["id"]]) for patch in built)
    assert len(set(where.values())) == len(where), "a square was drawn twice"

    areas = {name: found[0]["stratum_km2"] for name, found in of.items()}
    assert areas["new_2015_2024"] == round(plan.km2(GC, m3.NEW), 3)
    assert areas["built_before_2015"] == round(plan.km2(GC, m3.OLD, plan.Patch(90, 93, 42, 45)), 3)
    whole = plan.km2(GC, plan.LAND[GC]) - plan.km2(GC, m3.FUTURE)
    assert sum(areas.values()) == pytest.approx(whole, abs=0.002)


def test_the_list_for_the_interpreter_does_not_tell_what_the_map_says(drawn):
    """Not in a field, and not by the order: the claims are written class by class."""
    _, points, claims = drawn()
    assert all(set(p) == {"id", "lon", "lat"} for p in points["points"])
    assert points["pixel_m"] == 30 and points["imagery_years"] == [2015, 2024]
    order = [p["id"] for p in points["points"]]
    assert sorted(order) == [c["id"] for c in claims["claims"]] != order


def test_the_same_seed_draws_the_same_squares_and_another_seed_others(drawn):
    first, again, other = drawn(out="a"), drawn(out="b"), drawn("--seed", "1", out="c")
    assert first[1:] == again[1:]
    assert first[1]["points"] != other[1]["points"]


def test_the_plan_alone_draws_nothing(drawn):
    said, points, _ = drawn("--plan")
    assert points is None and "to draw" in said
    [line] = [row for row in said.splitlines() if row.startswith("new_2015_2024")]
    assert line.split()[-3:] == ["9", "100", "125"]
