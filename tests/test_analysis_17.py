"""Analysis 17, CORINE 2018: a European map of land use drawn as polygons, not pixels."""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import Polygon
from toy import make as plan
from toy import more

GC = "Gran Canaria"


@pytest.fixture
def corine(toy):
    """On Gran Canaria a town and a quarry (artificial, codes 1xx) and a wood (3xx). The town's
    outline runs on into the sea, as a port's does, and the quarry's crosses itself."""
    town = more.outline(plan.Patch(60, 120, 171, 231))              # its last 30 columns are sea
    west, south, east, north = plan.bounds(GC, plan.Patch(130, 160, 60, 90))
    quarry = Polygon([(west, south), (east, north), (east, south), (west, north)])       # two triangles
    assert not quarry.is_valid
    shapes = {"111": town, "131": quarry, "312": more.outline(plan.Patch(30, 50, 30, 150)),
              "112": more.outline(plan.Patch(60, 90, 60, 90), "Lanzarote")}
    folder = toy.raw / "corine" / "CLC2018"
    folder.mkdir(parents=True)
    gpd.GeoDataFrame({"CODE_18": list(shapes)}, geometry=list(shapes.values()), crs="EPSG:4326").to_crs(
        "EPSG:4083").to_file(folder / "CLC2018_ES.gpkg", layer="CLC18_ES_Canarias")
    recorded = toy.figures / "data" / "m0_corine_2018.csv"
    recorded.write_text("island,artificial_km2\nGran Canaria,0.10\nLanzarote,0.05\nLa Graciosa,0.0\n")
    return recorded


def test_artificial_land_is_cut_to_the_coast_and_compared_with_the_record(toy, corine):
    """Gran Canaria: 60 x 30 pixels of town and two triangles, half of 30 x 30, of quarry."""
    before = corine.read_text()
    said = toy.run("analysis_17_corine.py").said
    town, quarry = plan.km2(GC, plan.Patch(60, 120, 171, 201)), plan.km2(GC, plan.Patch(130, 160, 60, 90)) / 2
    lanzarote = plan.km2("Lanzarote", plan.Patch(60, 90, 60, 90))
    # The script measures on the true shape of the Earth, the toy on a simpler one: 0.2 % apart.
    assert more.row(said, GC) == pytest.approx([town + quarry, .10, town + quarry - .10], abs=.0055)
    assert more.row(said, "Lanzarote") == pytest.approx([lanzarote, .05, lanzarote - .05], abs=.0055)
    assert more.row(said, "La Graciosa") == [0, 0, 0]
    total = town + quarry + lanzarote
    assert more.row(said, "archipelago") == pytest.approx([total, .15, total - .15], abs=.0055)
    assert corine.read_text() == before                              # the record is history: only read


def test_a_newer_archive_that_nobody_unpacked_stops_the_script(toy, corine):
    (toy.raw / "corine" / "CLC2018_GPKG.zip").write_bytes(plan._zip({"CLC2018_ES.gpkg": b"another"}))
    with pytest.raises(ValueError, match="CLC2018 is not what is in .*CLC2018_GPKG.zip"):
        toy.run("analysis_17_corine.py")
