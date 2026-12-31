"""Analysis 19, years in which the property register dates too many buildings to be believed.

The register planted here, by municipality:

- 35001, on Gran Canaria: 200 buildings of 1985, 200 of 1994, 450 of 1995, 200 of 1996, two from before 1900,
  which count as 1900, and three without a year;
- 38048, on Gran Canaria too: one of 1900;
- 35024, on Lanzarote: 4 of 1969, 8 of 1970, 4 of 1971.
"""

from __future__ import annotations

import pytest
from toy import make as plan
from toy import more

from sensisat.config import ISLAND_BBOX
from sensisat.datasets import wsf

SCRIPT = "analysis_19_cadastre_placeholder_years.py"
GC = "Gran Canaria"


def street(island: str, first_row: int, count: int, year: int | str) -> list[plan.Building]:
    """Houses of 34 m in rows of 50, one house every 4 squares of 10 m each way."""
    return [more.building(island, first_row + 4 * (i // 50) + 2, 4 * (i % 50) + 14, 34, year) for i in range(count)]


REGISTER = {
    "35001": [*street(GC, 9, 200, 1994), *street(GC, 30, 450, 1995), *street(GC, 72, 200, 1996),
              *street(GC, 96, 2, 1850), *street(GC, 102, 3, "--"),
              *street(GC, 120, 200, 1985)],
    "38048": street(GC, 108, 1, 1900),
    "35024": [*street("Lanzarote", 30, 4, 1969), *street("Lanzarote", 40, 8, 1970), *street("Lanzarote", 50, 4, 1971)],
}


@pytest.fixture
def register(toy):
    more.replace_register(toy, REGISTER)
    return toy


def see(toy, years: dict[plan.Patch, int]) -> None:
    """What WSF Evolution saw on Gran Canaria, instead of the towns of the toy."""
    wsf.fetch_tiles("wsf_evolution", ISLAND_BBOX[GC], quiet=True)
    for path in (toy.raw / "wsf_evolution").glob("*_-16_*.tif"):
        more.paint(path, GC, {plan.Patch(0, 225, 0, 225): 0, **years})


def test_a_year_with_three_times_its_neighbours_is_a_spike(register):
    """The mean of the three years on each side: for 1995, (200 + 200) / 6 = 66.7, and 450 is 6.7
    times that. For 1994, (450 + 200) / 6 = 108.3, and 200 is 1.8 times. 1900 and 1985 have no
    neighbour with any building, so no ratio, and are spikes."""
    run = more.run_main(register, SCRIPT)
    years = run.table("m0_cadastre_year_histogram.csv").set_index("year")
    assert years["buildings"].to_dict() == {1900: 3, 1969: 4, 1970: 8, 1971: 4, 1985: 200, 1994: 200, 1995: 450, 1996: 200}
    assert years["neighbour_mean"].tolist() == [0, 2, 1.3, 2, 0, 108.3, 66.7, 108.3]
    assert years["ratio"].fillna(-1).tolist() == pytest.approx([-1, 2, 6, 2, -1, 1.8, 6.75, 1.8], abs=.051)
    assert run.table("m0_cadastre_spike_years.csv")["year"].tolist() == [1995, 1985, 1970, 1900]      # by size
    assert "1,072 buildings, 1,069 dated" in run.said
    assert "4 spike years hold 661 buildings = 61.8 % of everything dated" in run.said


def test_the_share_of_each_island(register):
    """653 of Gran Canaria's 1053 and 8 of Lanzarote's 16. La Graciosa has none, and no row."""
    shares = more.run_main(register, SCRIPT).table("m0_cadastre_spike_by_island.csv")
    assert shares.to_dict("list") == {"island": [GC, "Lanzarote"], "dated": [1053, 16], "in_spike_year": [653, 8],
                                      "share_pct": [62.0, 50.0]}


def test_the_satellite_beside_the_register(register):
    """The houses of 1994 are seen in 1994 and those of 1996 in 1999. The spike of 1995 in 1998, but
    for its last four rows of nine, in 2008. 1985, the satellite's first year, holds all that was
    built before it, so it dates nothing and is not compared."""
    see(register, {plan.Patch(6, 27, 0, 225): 1994, plan.Patch(27, 51, 0, 225): 1998, plan.Patch(51, 69, 0, 225): 2008,
                   plan.Patch(69, 90, 0, 225): 1999, plan.Patch(117, 138, 0, 225): 1985})
    run = more.run_main(register, SCRIPT)
    seen = run.table("m0_cadastre_spike_vs_wsf.csv").set_index("year")
    assert seen["kind"].to_dict() == {1995: "spike", 1994: "control", 1996: "control"}
    assert seen["buildings"].tolist() == [450, 200, 200]
    assert seen["wsf_median_year"].tolist() == [1998, 1994, 1999] and seen["offset_years"].tolist() == [3, 0, 3]
    assert seen["within_3_years_pct"].tolist() == [pytest.approx(100 * 5 / 9, abs=4), 100, 100]
    assert more.row(run.said.split("mean by kind")[1], "control") == [100, 1.5]


def test_seen_before_its_year_counts_as_near_too(register):
    """Two years early is within three, as two years late is. Four is not."""
    see(register, {plan.Patch(27, 69, 0, 225): 1993, plan.Patch(6, 27, 0, 225): 1990, plan.Patch(69, 90, 0, 225): 1996})
    seen = more.run_main(register, SCRIPT).table("m0_cadastre_spike_vs_wsf.csv").set_index("year")
    assert seen["offset_years"].to_dict() == {1995: -2, 1994: -4, 1996: 0}
    assert seen["within_3_years_pct"].to_dict() == {1995: 100, 1994: 0, 1996: 100}


def test_a_municipality_that_cannot_be_read_stops_it(register):
    """Left out without a word, its buildings would be missing from the evidence."""
    more.run_main(register, SCRIPT)
    path = register.raw / "catastro" / "35024" / "A.ES.SDGC.BU.35024.building.gml"
    path.write_bytes(path.read_bytes()[:-300])
    with pytest.raises(FileNotFoundError, match="35024.building.gml is cut short"):
        more.run_main(register, SCRIPT)


def test_a_spike_is_not_the_control_of_another(register):
    agreement = more.load(SCRIPT).wsf_agreement
    see(register, {plan.Patch(6, 90, 0, 225): 1995})
    assert agreement([1995, 1996])[["kind", "year"]].to_numpy().tolist() == [["spike", 1995], ["spike", 1996], ["control", 1994]]


def test_too_few_squares_seen_is_no_comparison(register):
    """The towns of the toy are 76 squares of 30 m, and the script asks for 100 under each year."""
    run = more.run_main(register, SCRIPT)
    assert "not enough buildings in the testable range to compare" in run.said
    assert not (register.figures / "data" / "m0_cadastre_spike_vs_wsf.csv").exists()
