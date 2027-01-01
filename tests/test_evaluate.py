"""The test every product of years was put to: does it know the old buildings of the register?"""

from __future__ import annotations

import numpy as np
import pytest
from toy import make as plan

from sensisat import evaluate
from sensisat.datasets import wsf
from sensisat.grid import CRS, for_island


@pytest.fixture
def years(toy):
    """WSF Evolution on Gran Canaria: the town seen in 1990, the suburb in 2005, ACROSS in 1985."""
    transform, shape = for_island("Gran Canaria")
    return wsf.evolution_on_grid(transform, shape), transform


def test_the_extent_of_a_year_holds_what_was_seen_by_then(years):
    array, transform = years
    seen = evaluate.extent_by_year(array, transform, CRS, "Gran Canaria", [1984, 1985, 1990, 2015])
    km2 = {1984: 0, 1985: plan.km2("Gran Canaria", plan.ACROSS),
           1990: plan.km2("Gran Canaria", plan.ACROSS, plan.TOWN),
           2015: plan.km2("Gran Canaria", plan.ACROSS, plan.TOWN, plan.SUBURB)}
    assert seen == {year: round(area, 2) for year, area in km2.items()}


def test_the_share_of_old_cells_that_a_product_knows(years):
    """Cells of 100 m with a building of 1990 or before: 1980 and 1989 in the town, which was
    seen by 1990, and 1950 in the open, 800 m away, which never was. So 2 of 3 are known and
    1 of 3 never. The cell of 2003 is flagged too, and is not old: it lowers nothing, because
    precision asks only for some building."""
    array, transform = years
    found = evaluate.cadastre_cell_test(array, transform, CRS, "Gran Canaria", year=1990)
    assert found["cells_with_building"] == 3
    assert (found["recall_pct"], found["never_flagged_pct"]) == (66.7, 33.3)
    # The three cells with a building in the town, of all those the town and ACROSS touch.
    assert found["precision_any_building_pct"] == round(100 * 3 / found["flagged_cells"], 1)
    assert 6 <= found["flagged_cells"] <= 15


def test_with_no_building_that_old_there_is_no_share(years):
    array, transform = years
    found = evaluate.cadastre_cell_test(array, transform, CRS, "Gran Canaria", year=1940)
    assert found["cells_with_building"] == 0 and np.isnan(found["recall_pct"]) and np.isnan(found["never_flagged_pct"])


def test_the_report_gives_the_growth_between_the_first_and_the_last_year(years, capsys):
    """144 pixels in 1985 are 0.01 km2 as printed, and 684 in 2015 are 0.06."""
    array, transform = years
    row = evaluate.report("Evolution", array, transform, CRS)
    assert (row["km2_1985"], row["km2_2015"], row["growth_pct"]) == (0.01, 0.06, 500.0)
    assert "growth 1985->2015 +500 %" in capsys.readouterr().out


def test_a_newer_archive_that_nobody_unpacked_stops_the_test(years):
    """The register's map in squares of 100 m is unpacked by hand."""
    evaluate.HISDAC_ARCHIVE.write_bytes(plan._zip({"can_regcan_age/hisdac_es_age_mincoy_v1_100.tif": b"another"}))
    with pytest.raises(ValueError, match="canary is not what is in .*REGCAN_202308.zip"):
        evaluate.cadastre_cell_test(*years, CRS, "Gran Canaria")
