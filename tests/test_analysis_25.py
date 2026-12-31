"""Analysis 25, why the areas moved when the building layer went from pixels of 10 m to 5 m."""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import pytest
from toy import make as plan
from toy import more

from sensisat import encoding as enc
from sensisat.datasets import cadastre
from sensisat.grid import for_island, split

SCRIPT = "analysis_25_finer_building_pixels.py"
GC = "Gran Canaria"
SQUARE = plan.km2(GC, plan.Patch(111, 114, 0, 3))              # one square of 30 m


@pytest.fixture
def register(toy, monkeypatch):
    more.one_process(monkeypatch)
    # The script keeps what it read in memory, in place of the package's own function.
    monkeypatch.setattr(cadastre, "buildings", cadastre.buildings)

    def write(buildings: list[plan.Building]):
        """These on Gran Canaria, one of 1950 at sea beside it, and one on each of the other two."""
        more.replace_register(toy, {
            "35001": buildings, "38048": [more.building(GC, 100, 214, 60, 1950)],
            "35024": [more.building("Lanzarote", 100, 100, 300, 1985), more.building("La Graciosa", 60, 60, 300, 1985)]})
        return toy
    return write


def test_a_square_that_a_building_only_just_enters(register):
    """A building of 32 m in the middle of a square of 30 m, which is 29.9 m high and 26.5 m wide,
    enters the squares on both sides by 2.7 m and those above and below by 1. The first centre of
    a pixel is 2.2 m from the edge at 5 m and 4.4 m at 10 m. So the outline enters 9 squares, the
    fine pixels find 3 of them and the coarse ones 1. Ten such buildings are of 1985, twenty of
    1991, and two have no part in it: one of 2016, and one without a year."""
    def at(n: int, year: int | str) -> plan.Building:
        return more.building(GC, 61.5 + 12 * (n // 10), 31.5 + 12 * (n % 10), 32, year)
    toy = register([*(at(n, 1985) for n in range(10)), *(at(n, 1991) for n in range(10, 30)), at(30, 2016), at(31, "--")])
    run = toy.run(SCRIPT, "--extent-only")
    table = run.table("m5_pixel_size_extent.csv").set_index("island")
    for name, found in (("10m", 1), ("5m", 3), ("outlines", 9)):
        assert table.loc[GC, f"{name}_1990"] == pytest.approx(10 * found * SQUARE, rel=1e-3, abs=6e-4)
        assert table.loc[GC, f"{name}_2015"] == pytest.approx(30 * found * SQUARE, rel=1e-3, abs=6e-4)
        assert table.loc[GC, f"{name}_growth_pct"] == pytest.approx(200, abs=.1)
        assert table.loc["archipelago", f"{name}_1990"] == pytest.approx(table[f"{name}_1990"][:3].sum(), abs=.002)
        # The archipelago's growth is that of its sums, and not the mean of three.
        first, last = table.loc["archipelago", [f"{name}_1990", f"{name}_2015"]]
        assert table.loc["archipelago", f"{name}_growth_pct"] == pytest.approx(100 * (last / first - 1), abs=1)
    assert not (toy.figures / "data" / "m5_pixel_size_area_by_island.csv").exists()


LARGE = [more.building(GC, 60, 60, 200, 1970), more.building(GC, 60, 71.32, 200, 1990),       # over half of it
         more.building(GC, 120, 201, 200, 2005),                                             # half of it at sea
         more.building(GC, 160, 100, 50, "--")]


@pytest.fixture
def analysis(register):
    """The script's functions, with these buildings: 200 m x 200 m of 1970 and a second one 100 m to
    the east of 1990, another on the coast and one of 50 m without a year."""
    register(LARGE)
    return more.load(SCRIPT)


def test_the_ground_that_the_outlines_cover(analysis):
    """0.04 + 0.02 + 0.02 + 0.0025 km2: twice covered counts once, and the sea not at all. The
    register measures on the true shape of the Earth, the layers on a simpler one, 0.2 % apart."""
    assert analysis.outline_km2(GC) == pytest.approx(.0825, rel=.004)
    assert analysis.outline_km2("Lanzarote") == pytest.approx(.09, rel=.004)


def test_the_ground_that_the_pixels_of_each_year_cover(analysis):
    """The oldest year wins where two overlap. A width can come out one pixel of 5 m too large or too
    small, which over 200 m is 0.001 km2."""
    km2 = analysis.km2_by_value(GC, *split(*for_island(GC), 2))
    years = {int(enc.encode_year(y)): area for y, area in ((1970, .04), (1990, .02), (2005, .02))} | {enc.UNDATED: .0025}
    assert set(np.flatnonzero(km2[1:]) + 1) == set(years)
    assert [km2[value] for value in years] == pytest.approx(list(years.values()), abs=.001)


def test_the_grids_that_are_moved_are_moved_at_random_and_always_the_same_way(analysis):
    found = analysis.measure((GC, 4))
    assert found["island"] == GC and found["outlines"] == pytest.approx(.0825, rel=.004)
    for size in (10, 5):
        moved = found[f"moved_{size}"][:, 1:].sum(axis=1)
        assert len(set(moved)) == 4 and found[size][1:].sum() not in moved
        assert moved == pytest.approx(.0825, abs=.001 * size / 5 * 2)           # one pixel over 200 m, twice
        assert (found[f"moved_{size}"] == analysis.measure((GC, 4))[f"moved_{size}"]).all()


def invented(job: tuple[str, int]) -> dict:
    """Answers of `measure` on which the statistics can be done by hand. In 20 moved grids an area is
    `spread` more in ten and less in ten, so its standard deviation is spread x sqrt(20 / 19)."""
    island, shifts = job
    sign = np.where(np.arange(shifts) % 2, 1, -1)[:, None]
    out = {"island": island, "outlines": 10.0}
    for size, area, spread in ((10, [6, 4.0, 0, 1], [.3, 0, 0, .1]), (5, [6.5, 4.0, 0, .8], [.4, .1, 0, .1])):
        values, shift = np.zeros(256), np.zeros(256)
        values[[71, 91, 100, enc.UNDATED]], shift[[71, 91, 100, enc.UNDATED]] = area, spread      # 1970, 1990, 1999
        values[0] = 500                                                                            # the empty land
        out[size], out[f"moved_{size}"] = values, values + sign * shift
    return out


@pytest.fixture
def statistics(analysis, monkeypatch, capsys, toy):
    def run(*arguments: str):
        monkeypatch.setattr(analysis, "measure", invented)
        monkeypatch.setattr(sys, "argv", [SCRIPT, *arguments])
        analysis.main()
        return capsys.readouterr().out
    return run


def test_a_difference_is_measured_in_what_chance_alone_gives(statistics, toy):
    """An island: from 11 to 11.3 km2. The spreads of the totals are 0.3 + 0.1 and 0.4 + 0.1 + 0.1,
    together sqrt(0.4^2 + 0.6^2) = 0.721, and times sqrt(20 / 19) it is 0.740. So z = 0.3 / 0.740."""
    said = statistics()
    chance = np.sqrt(20 / 19)
    tables = [pd.read_csv(toy.figures / "data" / f"m5_pixel_size_area_by_{by}.csv") for by in ("island", "year")]
    islands, years = (table.set_index(table.columns[0]) for table in tables)
    one = [10, 11, 11.3, .3, .4 * chance, .6 * chance, .3 / (np.hypot(.4, .6) * chance)]
    assert islands.loc[GC].tolist() == pytest.approx(one, abs=1e-4)
    # The three islands move together here, so sums and spreads are three times as large and z is the same.
    assert islands.loc["archipelago"].tolist() == pytest.approx([*(3 * v for v in one[:6]), one[6]], abs=1e-4)
    # By year, of the archipelago. 1999 has nothing in either and no row.
    assert years.index.tolist() == ["1970", "1990", "undated"]
    assert years.loc["1970"].tolist() == pytest.approx([18, 19.5, 1.5 * chance, 1.5 / (1.5 * chance)], abs=1e-4)
    assert years.loc["1990"].tolist() == pytest.approx([12, 12, .3 * chance, 0], abs=1e-4)
    spread = 3 * np.hypot(.1, .1) * chance
    assert years.loc["undated"].tolist() == pytest.approx([3, 2.4, spread, -.6 / spread], abs=1e-4)
    z = [1 / chance, 0, -.6 / spread]
    assert "3 years (the undated class counted as one): |z| above 2 in 0" in said
    assert more.after(said, "root mean square of z") == [pytest.approx(np.sqrt(np.mean(np.square(z))), abs=.0051)]


def test_another_number_of_positions_is_not_written_over_the_record(statistics, toy):
    assert "They record 20 positions, and this run used 4" in statistics("--shifts", "4")
    assert [path.name for path in (toy.figures / "data").iterdir()] == ["m5_pixel_size_extent.csv"]


def test_one_position_has_no_spread(statistics, capsys):
    with pytest.raises(SystemExit):
        statistics("--shifts", "1")
    assert "--shifts must be 2 or more" in capsys.readouterr().err


def test_the_whole_of_it(register):
    """From the register to the tables: the difference of the two sizes is of the kind that chance gives."""
    table = register(LARGE).run(SCRIPT).table("m5_pixel_size_area_by_island.csv").set_index("island")
    assert table["outlines_km2"].tolist() == pytest.approx([.0825, .09, .09, .2625], rel=.004)
    assert (table[["km2_10m", "km2_5m"]].sub(table["outlines_km2"], axis=0).abs() < .004).all(axis=None)
    assert (table["z"].abs() < 4).all()
