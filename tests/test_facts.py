"""The yearly area figures in `sensisat/facts.py`.

An island's `extent_by_year` is a running total (km² built by each year) that stops at
its last recorded construction, and the islands stop in different years. These tests
are about what the total is after that point (issue #44).
"""

from __future__ import annotations

import json
import sys

import pytest

from sensisat import facts
from sensisat.config import PROCESSED, ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from publish import archipelago_stats  # noqa: E402

CADASTRE = json.loads((PROCESSED / "statistics" / "layers.json").read_text())["buildings-dated"]


def _layer(**series) -> dict:
    return {"layer": {name: {"properties": {"extent_by_year": s}} for name, s in series.items()}}


@pytest.mark.parametrize("year, a, b, both", [
    (1999, 0.0, 0.0, 0.0),        # before either series starts
    (2000, 1.0, 0.0, 1.0),        # b has not started
    (2001, 2.0, 5.0, 7.0),
    (2002, 2.0, 6.0, 8.0),        # a has ended: its 2 km2 are still standing
    (2030, 2.0, 6.0, 8.0),        # both have ended
])
def test_an_island_keeps_its_last_total_after_its_series_ends(monkeypatch, year, a, b, both):
    published = _layer(a={"2000": 1.0, "2001": 2.0}, b={"2001": 5.0, "2002": 6.0})
    monkeypatch.setattr(facts, "stats", lambda: published)
    assert facts.area_by("layer", year, "a") == a
    assert facts.area_by("layer", year, "b") == b
    assert facts.area_by("layer", year) == both


def test_the_newest_year_holds_everything_the_register_dates():
    """By the last year every dated building is standing, so the archipelago total must
    equal the islands' "dated by the source" areas, which the build measures separately
    from the yearly series."""
    dated = sum(v["properties"]["dated by the source"] for v in CADASTRE.values())
    assert facts.area_by("buildings-dated", facts.last_year()) == pytest.approx(dated, abs=1e-3)
    # The case is a real one: some islands' series do end before the newest year.
    assert any(str(facts.last_year()) not in v["properties"]["extent_by_year"]
               for v in CADASTRE.values())


def test_the_documents_and_the_viewer_agree_on_every_year():
    """`facts.area_by` feeds the documents and `publish.archipelago_stats` feeds the
    viewer. `publish` rounds to six decimals, hence the tolerance."""
    viewer = archipelago_stats({i: {"stats": v["properties"]} for i, v in CADASTRE.items()})
    years = range(1900, facts.last_year() + 1)
    assert [facts.area_by("buildings-dated", y) for y in years] == pytest.approx(
        [viewer["extent_by_year"][str(y)] for y in years], abs=1e-6)


def test_an_island_whose_series_ended_does_not_count_as_demolished(monkeypatch):
    """`crash_pct` compares ground added per year in 2012-2019 with 2000-2007. Here `a`
    adds 1 km² every year, so the answer is 100 %. `b` adds nothing and its series ends
    in 2005; reading its missing 2006 as 0 would subtract its whole 10 km²."""
    published = _layer(a={str(y): float(y - 1998) for y in range(1999, 2020)},
                       b={str(y): 10.0 for y in range(1999, 2006)})
    monkeypatch.setattr(facts, "stats", lambda: published)
    assert facts.crash_pct("layer") == 100.0


def test_a_layer_without_a_yearly_series_is_an_error_not_zero():
    with pytest.raises(KeyError, match="extent_by_year"):
        facts.area_by("density-trend", 2020)
