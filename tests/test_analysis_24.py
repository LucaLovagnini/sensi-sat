"""Analysis 24, the registered buildings that the building layer does not draw: a pixel is coloured
when a building covers its centre, and a small one can lie between the centres.

The pixels are of 5 m, so in rows and columns of the 10 m grid a centre is at .25 or .75, and a
building of 2 m around a whole number covers none: the nearest centre is 2.2 m away.
"""

from __future__ import annotations

import pytest
from toy import more

from sensisat import facts
from sensisat.catalog import mosaic_path
from sensisat.datasets import cadastre

SCRIPT = "analysis_24_buildings_not_drawn.py"
GC = "Gran Canaria"

REGISTER = {
    "35001": [more.building(GC, 50, 50, 20, 1970),
              more.building(GC, 60.25, 60.25, 2, 1970),                 # small, and right on a centre
              more.building(GC, 70, 70, 2, 1970),                       # between four centres: not drawn
              more.building(GC, 80.25, 80.75, 2, 1970),                 # two on one centre: each would be
              more.building(GC, 80.25, 80.75, 2, 1990),                 # drawn without the other
              more.building(GC, 90, 90, 20, 1990), more.building(GC, 90.25, 90.25, 2, 1960)],
    "38048": [more.building(GC, 100, 100, 2, 1930)],                    # not drawn, in another municipality
    "35024": [more.building("Lanzarote", 100, 100, 900, 1999), more.building("La Graciosa", 60, 60, 2, 1985)]}


@pytest.fixture
def layer(toy, monkeypatch):
    more.one_process(monkeypatch)
    more.replace_register(toy, REGISTER)
    more.published(mosaic_path(toy.processed, "buildings-dated"), {}, parts=2)        # only its grid is read
    monkeypatch.setattr(facts, "stats", lambda: {"buildings-dated": {GC: {"headline_km2": 1.25},
                                                                     "Lanzarote": {"headline_km2": .5}}})
    return toy


def test_a_building_between_the_centres_is_not_drawn(layer):
    run = layer.run(SCRIPT)
    assert run.table("m0_buildings_not_drawn_5m.csv").to_numpy().tolist() == [
        [GC, 8, 2, 25.0], ["La Graciosa", 1, 1, 100.0], ["Lanzarote", 1, 0, 0.0], ["archipelago", 10, 3, 30.0]]
    # Seven of 4 m2, two of 400 and one of 810,000: 0.8108 km2, and 2 % more would print as 0.83.
    assert more.after(run.said, "median outline", "outlines", "drawn") == [4, .81, 1.75]


def test_a_layer_of_larger_pixels_draws_fewer(layer):
    """On pixels of 10 m the centres are at .5: the three on a 5 m centre are missed too."""
    more.published(mosaic_path(layer.processed, "buildings-dated"), {}, parts=1)
    table = layer.run(SCRIPT).table("m0_buildings_not_drawn_5m.csv").set_index("island")
    assert table.loc[GC, "not_drawn"] == 6 and table.loc["archipelago", "not_drawn"] == 7


def test_a_municipality_without_an_outline_adds_nothing(layer, monkeypatch):
    whole = cadastre.buildings

    def buildings(code):
        found = whole(code)
        return found.assign(geometry=None) if code == "38048" else found
    monkeypatch.setattr(cadastre, "buildings", buildings)
    run = layer.run(SCRIPT)
    assert run.table("m0_buildings_not_drawn_5m.csv").set_index("island").loc[GC].tolist() == [7, 1, 14.3]
    # Six of 4 m2 now, of nine. It has no size, which is not a size of zero, and spoils no total.
    assert more.after(run.said, "median outline", "outlines", "drawn") == [4, .81, 1.75]
