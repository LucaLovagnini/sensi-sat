"""The old judgements put to the new map, from the maps on: which squares changed their class, how
much land that is, and why. (The arithmetic after it is in tests/test_m3_rescore.py.)"""

from __future__ import annotations

import json

import numpy as np
import pytest
from toy import m3
from toy import make as plan

from sensisat.catalog import _slug
from sensisat.config import ISLAND_BBOX
from sensisat.raster import write_cog

GC = m3.GC
Patch = plan.Patch

#: Three buildings that a map of 5 m draws otherwise than one of 10 m.
#: 3 m wide, over the middle of a small pixel and of no large one: the old map lost it.
LOST = Patch(100.1, 100.4, 50.1, 50.4)
#: It ends 0.3 pixels inside the next square, over the middles of small pixels there.
EDGE = Patch(150, 153, 90, 93.3)
#: The same as LOST, of 1970, in a square of the new town of 2018.
OLDER = Patch(43.1, 43.4, 91.1, 91.4)
MORE = [(m3.outline(p), "1970-01-01") for p in (LOST, EDGE, OLDER)]


@pytest.fixture
def assessed(toy):
    """The sample drawn from the 10 m maps, judged twice, and then the 5 m layer of today."""
    import m3_old_map
    import m3_sample

    m3.register(toy, MORE)
    for island in ISLAND_BBOX:
        src = m3_old_map.ten_metre_map(island)
        write_cog(toy.processed / "buildings-dated" / f"{_slug(island)}.tif", src.read(1), src.transform, src.crs)
    areas, pools = m3_sample.survey(list(ISLAND_BBOX), 3)
    folder = toy.processed / "m3_30m"
    toy.run("m3_sample.py", "--unit-px", "3", "--out", str(folder))
    claims = json.loads((folder / "map_claims.json").read_text())["claims"]

    # The photographs show what the map said, but for a building of before 2015 in every new square.
    shown = {"built_before_2015": ("built", "built"), "new_2015_2024": ("built", "built"),
             "undated": ("built", "built"), "not_built": ("not", "not")}
    for reading, strata in (("", set(shown)), ("_pass2", {"new_2015_2024", "undated"})):
        labels = [{"id": c["id"], "label_2015": shown[c["stratum"]][0], "label_2024": shown[c["stratum"]][1]}
                  for c in claims if c["stratum"] in strata]
        (toy.figures / "data" / f"m3_labels_30m{reading}.json").write_text(json.dumps({"labels": labels}))
    for island in ISLAND_BBOX:
        m3.publish(toy, island)
    return toy, areas


@pytest.fixture(autouse=True)
def scripts_on_the_path(monkeypatch):
    from sensisat.config import ROOT
    monkeypatch.syspath_prepend(ROOT / "scripts")


def test_the_squares_that_changed_are_found_measured_and_explained(assessed):
    """LOST and the end of EDGE are each a square that was empty and now holds a building of
    before 2015. OLDER makes one of the nine new squares an old one. Nothing else moves."""
    toy, drawn = assessed
    run = toy.run("m3_rescore.py")
    assert "gives back all" in run.said

    squares = run.table("m3_rescore_areas.csv").set_index(["old", "new"])
    old_town = 36 + 1 + 1 + 4 + 4                  # the town, the mixed square, EDGE's own, four on each other island
    moved = {("built_before_2015", "built_before_2015"): old_town, ("new_2015_2024", "new_2015_2024"): 8,
             ("new_2015_2024", "built_before_2015"): 1, ("undated", "undated"): 4, ("not_built", "built_before_2015"): 2}
    others = squares["squares"].drop(index=[("not_built", "not_built")])
    assert others[others > 0].to_dict() == moved
    gained = plan.km2(GC, Patch(99, 102, 48, 51), Patch(150, 153, 93, 96))
    assert squares.loc[("not_built", "built_before_2015"), "km2"] == pytest.approx(gained, abs=1e-4)
    for name, km2 in drawn.items():
        assert squares.loc[name, "km2"].sum() == pytest.approx(km2, abs=4e-4)

    why = run.table("m3_rescore_reasons.csv").set_index(["what", "how"])["squares"]
    edge, lost, both = ("only the edge of a building the old map draws", "only a building the old map lost", "both")
    now, judged = "no building before, a building now", "judged: new before, older now, and older in the photographs"
    assert [why[now, k] for k in (edge, lost, both)] == [1, 1, 0]
    assert [why[judged, k] for k in (edge, lost, both)] == [0, 1, 0]
    # LOST covers one small pixel. EDGE's end is 6 small rows high and one small column wide.
    pixels = "no building before: 5 m pixels now drawn in the square"
    assert [why[pixels, k] for k in ("1", "2", "3 or more")] == [1, 0, 1]

    counts = run.table("m3_rescore_counts.csv")
    first = counts[(counts["reading"] == "first") & (counts["old"] == "new_2015_2024")]
    assert first.set_index("new")["squares"].to_dict() == {"new_2015_2024": 8, "built_before_2015": 1}
    assert set(first["photographs"]) == {"built_before_2015"}
    assert set(counts.loc[counts["reading"] == "second", "old"]) == {"new_2015_2024", "undated"}

    again = toy.run("m3_rescore.py", "--from-counts").said
    assert again in run.said and "Why squares changed" in again


def test_another_old_map_than_the_judged_one_stops_the_scoring(assessed):
    """One claim changed, as if the sample had been drawn from another reading of the register."""
    toy, _ = assessed
    path = toy.processed / "m3_30m" / "map_claims.json"
    sample = json.loads(path.read_text())
    next(c for c in sample["claims"] if c["stratum"] == "undated")["stratum"] = "not_built"
    path.write_text(json.dumps(sample))
    with pytest.raises(SystemExit, match="not the one the sample was drawn from: 1 claims differ"):
        toy.run("m3_rescore.py")
    assert not (toy.figures / "data" / "m3_rescore_areas.csv").exists()


def test_an_outline_is_drawn_when_it_covers_the_middle_of_a_pixel():
    """Also where another outline, drawn after it, lies over it and keeps the pixel."""
    from affine import Affine
    from m3_rescore import covers_a_centre
    from shapely.geometry import box

    shapes = np.array([box(1.2, 1.2, 1.8, 1.8), box(0, 0, 3, 3), box(1.6, 1.6, 1.9, 1.9), box(5.4, 0.4, 5.6, 0.6)])
    drawn = covers_a_centre(shapes, Affine(1, 0, 0, 0, -1, 4), (4, 8))
    assert drawn.tolist() == [True, True, False, True]
