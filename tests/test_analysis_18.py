"""Analysis 18, the Copernicus map of how much of each 10 m square is sealed, in percent."""

from __future__ import annotations

import pytest
import rasterio
from pyproj import Transformer
from shapely.geometry import box
from shapely.ops import transform as project
from toy import make as plan
from toy import more

from sensisat.datasets import crops, wsf_tracker
from sensisat.evaluate import MINCOY

SCRIPT = "analysis_18_imperviousness_density.py"
GC = "Gran Canaria"
PLASTIC = (159, 57)


@pytest.fixture
def maps(toy, monkeypatch):
    """The toy has two squares of 300 m, 80 % and 37 % sealed, measured with 90 % and 60 % confidence.
    Added, inside the greenhouses: one of 100 m, all sealed, and one of 40 m, 30 % sealed.
    Outside them, of 100 m: one just 30 % sealed, and one that was not mapped (255)."""
    file = next((toy.raw / "hrl" / "110281").rglob("*E16N10*.tif"))
    more.stamp(file, PLASTIC, 100, 100)
    more.stamp(file, (159, 66), 40, 30)
    more.stamp(file, (150, 110), 100, 30)
    more.stamp(file, (60, 110), 100, 255)
    for order in ("110281", "110282"):
        more.bring_together(toy.raw / "hrl" / order)
    with rasterio.open(toy.raw / MINCOY.relative_to(MINCOY.parents[3]), "r+") as oldest:
        years, t = oldest.read(1), oldest.transform
        years[5 + 1, 5 + 1] = 2022                            # after 2020, the last year asked for
        oldest.write(years, 1)

    def squares(r0, r1, c0, c1):                              # of 100 m, from the corner of the town
        (west, north), (east, south) = t * (5 + c0, 5 + r0), t * (5 + c1, 5 + r1)
        return project(Transformer.from_crs("EPSG:4083", "EPSG:4326", always_xy=True).transform,
                       box(west, south, east, north))
    more.add_islands(toy, La_Gomera=squares(0, 1, -1, 1), Tenerife=squares(0, 2, 0, 2), Fuerteventura=squares(8, 9, 7, 9))
    crops.fetch_island("gc")
    monkeypatch.setattr(wsf_tracker, "M0_RELEASE", wsf_tracker.RELEASE)   # the toy's stands in for the deleted one


def test_sealed_ground_extent_and_confidence_per_island(toy, maps):
    """Sealed: 0.09 x 0.80 + 0.09 x 0.37 + 0.01 + 0.0116 x 0.30 = 0.119 km2. At least 30 %
    sealed: all of it, 0.2016; at least 50 %: 0.10."""
    run = toy.run(SCRIPT)
    table = run.table("m0_imd_2024.csv").set_index("island")
    land = plan.km2(GC, plan.LAND[GC])
    sealed, over_30, over_50, confidence, low = table.loc[GC]
    assert (sealed, over_30, over_50) == pytest.approx((.119, .2016, .10), abs=.0051)
    # Confidence is 0 where the toy says nothing: a mean over all the land, sealed or not.
    assert confidence == pytest.approx((.09 * 90 + .09 * 60) / land, abs=.1)
    assert low == pytest.approx(100 * (1 - .09 / land), abs=.1)
    # Off the files there is no map: nothing sealed, and no confidence instead of one of 0.
    assert table.loc["Lanzarote"].fillna(-1).tolist() == [0, 0, 0, -1, -1]
    # The first two rows of each file are 255, "outside the mapped area", and not 255 %.
    assert more.after(run.said, "confidence: min", "max", "mean")[1] == 90
    everywhere = more.row(run.said, "archipelago")
    assert everywhere == pytest.approx(table[["sealed_km2", "extent_ge30_km2", "extent_ge50_km2"]].sum().tolist())


def test_how_sealed_the_greenhouses_are(toy, maps):
    """Of the parcel's 0.0476 km2, 0.0116 is 30 % sealed or more and 0.01 is 50 % or more. The mean:
    (0.01 x 100 + 0.0016 x 30) / 0.0476 = 22 %."""
    said = toy.run(SCRIPT).said.split("Greenhouse parcels")[1]
    parcel = plan.km2(GC, plan.GREENHOUSES)
    mean, over_30, over_50 = more.after(said, "mean sealing inside them:", "IMD >= 30 %:", ">= 50 %:")
    assert mean == pytest.approx((.01 * 100 + .0016 * 30) / parcel, abs=.3)
    # The squares are turned against our grid, so at an edge a pixel can fall on either side.
    assert (over_30, over_50) == pytest.approx((100 * .0116 / parcel, 100 * .01 / parcel), abs=1.5)


def test_the_registers_squares_that_are_sealed(toy, maps):
    """As in analysis 16: "La Gomera" is a square built in 1980 and an empty one, both sealed;
    "Tenerife" is four, and that of 2022 is not asked for; "Fuerteventura" is 800 m away."""
    said = toy.run(SCRIPT).said.split("Cadastre cell test")[1]

    def shares(island):
        return more.after(said[said.index(island):], "recall", "precision")
    assert shares("La Gomera") == [100, 50] and shares("Tenerife") == [100, 100]
    assert shares("Fuerteventura") == [0, 0] and shares("Gran Canaria")[0] == 75


def test_without_the_map_it_says_which_file_is_missing(toy, maps):
    for path in (toy.raw / "hrl").rglob("*IMDCL*.tif"):
        path.unlink()
    with pytest.raises(FileNotFoundError, match="IMDCL_S2024"):
        toy.run(SCRIPT)


def test_on_todays_release_it_refuses_and_leaves_the_evidence_alone(toy, maps, monkeypatch):
    monkeypatch.setattr(wsf_tracker, "M0_RELEASE", "World_WSF_20160701-20260101")
    with pytest.raises(LookupError, match="which its producer has deleted"):
        toy.run(SCRIPT)
    assert list((toy.figures / "data").iterdir()) == []
