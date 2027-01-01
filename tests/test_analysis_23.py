"""Analysis 23, four explanations on the public page, each with a measurement behind it."""

from __future__ import annotations

import pytest
from toy import make as plan
from toy import more

from sensisat import encoding as enc
from sensisat.catalog import mosaic_path

SCRIPT = "analysis_23_testing_the_page.py"
GC = "Gran Canaria"


def houses(island: str, row: int, years: list[int | str]) -> list[plan.Building]:
    return [more.building(island, row, 30 + 4 * i, 20, year) for i, year in enumerate(years)]


#: Up to 1980: on Gran Canaria five round years of seven (1965 is not one), on Lanzarote one of two,
#: and on La Graciosa, in the same municipality, one of one. From 2004 to 2007 eight buildings, from
#: 2013 to 2022 ten, and many in 2008 and 2023.
REGISTER = {
    "35001": [*houses(GC, 40, [1970, 1970, 1970, 1965, 1965, 1980, 1981, "--"]),
              *houses(GC, 60, [2003, 2004, 2004, 2004, 2007, 2007, 2007, 2007, 2007, *[2008] * 7]),
              *houses(GC, 80, [2012, 2013, 2013, 2013, 2013, 2022, 2022, 2022, 2022, 2022, 2022, *[2023] * 10])],
    "38048": houses(GC, 100, [1930]),
    "35024": [*houses("Lanzarote", 60, [1950, 1951]), *houses("La Graciosa", 50, [1900])]}


@pytest.fixture
def page(toy, monkeypatch):
    """The older settlement layer has 76 squares of 30 m on Gran Canaria: a town of 36, a suburb of 24
    and 16 more. Under them and beside them, the newer one, in squares of 10 m, nine to one of those."""
    more.one_process(monkeypatch)
    more.replace_register(toy, REGISTER)
    town, suburb = (43, 61, 43, 61), (43, 61, 61, 73)
    more.evolution_in_place(toy, {GC: {plan.Patch(*town): 1990, plan.Patch(*suburb): 2005, plan.Patch(106, 118, 103, 115): 2015},
                                  "Lanzarote": {plan.Patch(61, 73, 61, 73): 1995}})
    one = {plan.Patch(r + 2, r + 3, c + 2, c + 3): 1 for r in range(43, 61, 3) for c in range(43, 61, 3)}
    corners = [(r, c) for r in range(43, 61, 3) for c in range(61, 73, 3)]
    some = {plan.Patch(r, r + 1, c, c + 3): 1 for r, c in corners}
    some |= {plan.Patch(r + 1, r + 2, c, c + (2 if n < 10 else 1)): 1 for n, (r, c) in enumerate(corners)}
    more.published(mosaic_path(toy.processed, "settlement-era-b"), {
        GC: {**one, **some, plan.Patch(151, 163, 43, 58): 1,             # 20 full squares in the open
             plan.Patch(166, 172, 43, 58): 5, plan.RAFT: 1},             # of 2018, and at sea
        "Lanzarote": {plan.Patch(61, 73, 61, 67): 1},                    # half of the town
        "La Graciosa": {plan.Patch(45, 51, 60, 66): 1}})                 # in Lanzarote's box, and not on it
    # The lava, in two streams: 20 x 30 squares of 10 m of it are built, a third of them without a year.
    more.add_place(toy, "Tajogaite", "bare_rock", more.outline(plan.Patch(100, 140, 100, 160))
                   | more.outline(plan.Patch(100, 140, 170, 180)))
    more.published(mosaic_path(toy.processed, "buildings-dated"), {
        GC: {plan.Patch(200, 240, 200, 240): 60, plan.Patch(200, 240, 240, 260): enc.UNDATED,
             plan.Patch(150, 200, 200, 240): 60,                         # just north of it
             plan.Patch(200, 240, 324, 336): 60}}, parts=2)              # and between the streams
    return toy


def test_round_years_among_the_old_buildings_of_each_island(page):
    table = page.run(SCRIPT).table("m0_round_years_to_1980.csv")
    assert table.to_numpy().tolist() == [["La Graciosa", 1, 100], [GC, 7, 71.4], ["Lanzarote", 2, 50]]


def test_buildings_a_year_before_and_after_the_crash(page):
    assert "2. buildings a year: 2 in 2004-2007, 1 in 2013-2022" in page.run(SCRIPT).said


def test_the_two_settlement_datasets_on_the_same_squares(page):
    """The newer one in squares of 10 m: one in each of the 36 of the town, five in 10 of the suburb's
    and four in the other 14, and 180 in the open. That is 322, as much ground as 35.8 squares of
    30 m. It touches 36 + 24 + 20 = 80 of those, and fills more than half of 10 + 20 = 30."""
    table = page.run(SCRIPT).table("m0_seam_same_squares.csv").set_index("island")
    square = plan.km2(GC, plan.Patch(99, 102, 0, 3))
    assert table.loc[GC].tolist()[:3] == pytest.approx([76 * square, 322 / 9 * square, 80 * square], abs=.0051)
    assert table.loc[GC].tolist()[3:] == pytest.approx(
        [100 * (322 / 9 / 76 - 1), 100 * (80 / 76 - 1), 100 * (30 / 76 - 1)], abs=.06)
    # Half of the 16 squares of Lanzarote's town, all of them full; La Graciosa has no row and adds nothing.
    assert table.loc["Lanzarote"].tolist()[3:] == [-50, -50, -50] and len(table) == 2


def test_what_is_still_drawn_inside_the_lava(page):
    """600 squares of 10 m, with a year or without."""
    assert more.after(page.run(SCRIPT).said, "4. buildings still drawn inside the lava:") == pytest.approx(
        [plan.km2(GC, plan.Patch(100, 120, 100, 130))], abs=.0006)
