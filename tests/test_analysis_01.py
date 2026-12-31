"""Analysis 01, how much is built by each product: the example for tests of the other analyses."""

from __future__ import annotations

import pytest
from toy import make as plan

GC = "Gran Canaria"


def test_the_table_holds_the_areas_that_were_planted(toy):
    run = toy.run("analysis_01_totals.py", "--islands", "Gran Canaria,Lanzarote")
    assert "failed" not in run.said and "skipping" not in run.said
    table = run.table("m0_totals.csv").set_index(["island", "dataset", "year"])["built_km2"]
    seen = {1985: (plan.ACROSS,), 1990: (plan.ACROSS, plan.TOWN), 2015: (plan.ACROSS, plan.TOWN, plan.SUBURB)}
    for year, patches in seen.items():
        assert table[GC, "WSF Evolution", year] == pytest.approx(plan.km2(GC, *patches), abs=6e-4)
    assert table[GC, "WSF 2019", 2019] == pytest.approx(plan.km2(GC, *seen[2015], plan.NEW_TOWN), abs=6e-4)
    # Surface, not extent: four cells of 900 m2 in 2020, on each of two islands.
    assert table[GC, "GHSL built surface", 2020] == table["Lanzarote", "GHSL built surface", 2020] == 0.004


def test_one_island_can_be_asked_for_and_a_missing_source_is_said(toy):
    toy.server.files = {url: f for url, f in toy.server.files.items() if "WSF2019" not in url}
    run = toy.run("analysis_01_totals.py", "--islands", "Lanzarote")
    assert run.table("m0_totals.csv")["island"].unique().tolist() == ["Lanzarote"]
    assert "! wsf2019 failed: FileNotFoundError" in run.said
