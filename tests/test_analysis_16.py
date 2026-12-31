"""Analysis 16, the Copernicus maps of what is built in 2018, 2021 and 2024.

Squares are planted in metres, so their areas are known: 300 x 300 m is 0.09 km2.
"""

from __future__ import annotations

import hashlib

import pytest
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import box
from shapely.ops import transform as project
from shapely.ops import unary_union
from toy import make as plan
from toy import more

from sensisat.datasets import crops, wsf_tracker
from sensisat.evaluate import MINCOY

SCRIPT = "analysis_16_copernicus_status.py"
GC = "Gran Canaria"
TOWN, LAVA, PLASTIC = (51, 51), (183, 150), (159, 57)      # centres, in rows and columns of the 10 m grid


@pytest.fixture
def maps(toy, monkeypatch):
    """The toy's own files have the 300 m squares TOWN and LAVA in 2021 and in 2024. Added here:
    the map of 2018 on a grid of its own, a square on the greenhouses in 2021, the lava field
    almost empty in 2024, and what the producer's own comparison of 2021 with 2024 found."""
    folder = toy.raw / "hrl" / "110252"
    file = {key: next(folder.rglob(f"*{key}*E16N10*.tif")) for key in ("IBU_S2021", "IBU_S2024", "IBUC_C2021-2024")}
    with rasterio.open(file["IBU_S2021"]) as src:
        nothing, transform = src.read(1) * 0, src.transform * Affine.translation(.4, .4)
    nothing[:2] = 240                                         # its own number for "not mapped"
    file["2018"] = folder / "IBU_2018_010m_eu_03035_v011.tif"
    with rasterio.open(file["2018"], "w", driver="GTiff", height=nothing.shape[0], width=nothing.shape[1], count=1,
                       dtype="uint8", crs="EPSG:3035", transform=transform) as dst:
        dst.write(nothing, 1)
    more.stamp(file["2018"], TOWN, 200, 1)
    more.stamp(file["2018"], LAVA, 200, 1)
    more.stamp(file["IBU_S2024"], LAVA, 300, 0)
    more.stamp(file["IBU_S2024"], LAVA, 100, 1)
    more.stamp(file["IBUC_C2021-2024"], TOWN, 100, 1)         # new cover
    more.stamp(file["IBUC_C2021-2024"], LAVA, 200, 2)         # loss of cover
    built_2021 = unary_union([more.stamp(file["IBU_S2021"], place, side, 1)
                              for place, side in ((TOWN, 300), (LAVA, 300), (PLASTIC, 100))])
    more.bring_together(folder)

    # Three more islands, for the comparison with the register in squares of 100 m. Each is a
    # few of them: (row, column) counted from the corner of the town, as in plan.OLDEST.
    with rasterio.open(toy.raw / MINCOY.relative_to(MINCOY.parents[3]), "r+") as oldest:
        years, t = oldest.read(1), oldest.transform
        years[5 + 1, 5 + 1] = 2019                            # after the map of 2018
        years[5 + 11, 5 + 1] = 1950                           # under PLASTIC, seen in 2021 only
        oldest.write(years, 1)

    def squares(r0, r1, c0, c1):
        corner = t * (5 + c0, 5 + r0)
        far = t * (5 + c1, 5 + r1)
        return project(Transformer.from_crs("EPSG:4083", "EPSG:4326", always_xy=True).transform,
                       box(corner[0], far[1], far[0], corner[1]))
    more.add_islands(toy, La_Gomera=squares(0, 1, -1, 1), Tenerife=squares(0, 2, 0, 2), Fuerteventura=squares(11, 12, 1, 2))
    more.add_place(toy, "Tajogaite", "bare_rock", more.outline(plan.Patch(160, 206, 126, 174)))
    crops.fetch_island("gc")
    # In Tracker, something of January 2022 too, half a year after the map it is compared with.
    path = wsf_tracker.island_path(GC)
    more.paint(path, GC, {plan.FIELD: 12})
    with rasterio.open(path) as tracker:
        monkeypatch.setitem(wsf_tracker.VALUES_SHA256, GC, hashlib.sha256(tracker.read(1).tobytes()).hexdigest())
    monkeypatch.setattr(wsf_tracker, "M0_RELEASE", wsf_tracker.RELEASE)   # the toy's stands in for the deleted one
    return built_2021


def test_built_new_and_lost_per_island(toy, maps):
    """2018: 0.04 + 0.04. 2021: 0.09 + 0.09 + 0.01. 2024: 0.09 + 0.01. Lost in three years: 0.04,
    which is 7.0 % of 0.19 a year."""
    run = toy.run(SCRIPT)
    status = run.table("m0_copernicus_status.csv").set_index("island")
    assert status.loc[GC].tolist() == pytest.approx([.08, .19, .10], abs=.0051)
    assert status.loc["Lanzarote"].tolist() == [0, 0, 0]
    change = run.table("m0_copernicus_loss_2021_2024.csv").set_index("island")
    assert change.loc[GC].tolist() == pytest.approx([.19, .01, .04, 100 * .04 / .19 / 3], rel=.03)
    assert change["loss_pct_per_year"].isna()["Lanzarote"]              # nothing built: no rate, and not 0


def test_what_the_lava_buried(toy, maps):
    """Inside the flow: 0.04 km2 in 2018, 0.09 in 2021, one square of 100 m left in 2024, and 0.04 of
    loss in the producer's comparison."""
    run = toy.run(SCRIPT)
    lava = run.table("m0_copernicus_tajogaite.csv").iloc[0]
    assert lava.tolist()[1:] == pytest.approx([.04, .09, .01, .04], abs=.0006)
    assert "-> 89 % of the 2021 built-up inside the lava is GONE in 2024" in run.said


def test_beside_the_other_maps_of_gran_canaria(toy, maps):
    """In pixels of 10 m. Tracker by July 2021: TOWN 324, SUBURB 216, HAMLET 81, ACROSS 144, NEW_TOWN
    216 and GREENHOUSES 540, but not RAFT, at sea, nor FIELD, of 2022: 1521. WSF 2019 has the first two, ACROSS and
    NEW_TOWN: 900 of them, so the two share 900 / 1521 = 0.59 of what either calls built."""
    said = toy.run(SCRIPT).said.split("10 m footprints on Tracker's grid")[1]
    tracker = (plan.TOWN, plan.SUBURB, plan.HAMLET, plan.ACROSS, plan.NEW_TOWN, plan.GREENHOUSES)
    assert sum(p.pixels for p in tracker) == 1521
    assert more.after(said, "IBU 2018", "WSF 2019", "IBU 2021", "Tracker by 2021-07") == pytest.approx(
        [.08, plan.km2(GC, plan.TOWN, plan.SUBURB, plan.ACROSS, plan.NEW_TOWN), .19, plan.km2(GC, *tracker)], abs=.0051)
    ours, theirs = unary_union([more.in_europe(p) for p in tracker]), maps & more.in_europe(plan.LAND[GC])
    assert more.after(said, "IBU2021 vs Tracker-2021", "WSF2019 vs Tracker-2021") == pytest.approx(
        [(theirs & ours).area / (theirs | ours).area, .59], abs=.0051)
    assert more.after(said, "NOT in Copernicus 2021:", "NOT in Tracker:") == pytest.approx(
        [(ours - theirs).area / 1e6, (theirs - ours).area / 1e6], abs=.0051)


def test_radar_takes_greenhouses_for_buildings_and_copernicus_does_not(toy, maps):
    """The parcel is 540 pixels, 0.048 km2, and 0.01 of it was planted in Copernicus: 21 %."""
    said = toy.run(SCRIPT).said.split("Greenhouse parcels")[1]
    copernicus, tracker, wsf = more.after(said, "IBU 2021", "Tracker by 2021", "WSF 2019")
    assert (tracker, wsf) == (100, 0)
    assert copernicus == pytest.approx(100 * .01 / plan.km2(GC, plan.GREENHOUSES), abs=1)


def test_the_registers_squares_that_copernicus_sees(toy, maps):
    """Its square of 2018 is 200 m wide, on the corner of the town. "La Gomera" is a square
    with a building of 1980 and an empty one, and the map has both: all found, and half of what
    it says is right. "Tenerife" is four squares, all seen; that of 2019 is not asked for,
    because the map is of 2018. The one of "Fuerteventura" is seen only in 2021."""
    said = toy.run(SCRIPT).said.split("Cadastre cell test")[1]

    def shares(island):                                       # found of the built, built of the flagged
        return more.after(said[said.index(island):], "recall", "building)")
    assert shares("La Gomera") == [100, 50] and shares("Tenerife") == [100, 100]
    assert shares("Fuerteventura") == [0, 0]
    assert shares("Gran Canaria")[0] == 60                    # 3 of its 5


def test_on_todays_release_it_refuses_and_leaves_the_evidence_alone(toy, maps, monkeypatch):
    """Its numbers belong to a release of WSF Tracker that no longer exists (issue #58)."""
    monkeypatch.setattr(wsf_tracker, "M0_RELEASE", "World_WSF_20160701-20260101")
    with pytest.raises(LookupError, match="which its producer has deleted"):
        toy.run(SCRIPT)
    assert list((toy.figures / "data").iterdir()) == []
