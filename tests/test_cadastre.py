"""Counting registered buildings per island, and noticing a municipality that is not all there."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

from sensisat import zones
from sensisat.datasets import cadastre


@pytest.fixture
def two_islands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Teguise's case: one municipality, Lanzarote and La Graciosa."""
    land = gpd.GeoDataFrame({"name": ["La Graciosa", "Lanzarote"]}, crs="EPSG:4326",
                            geometry=[box(-13.54, 29.22, -13.46, 29.28), box(-13.80, 28.85, -13.42, 29.20)])
    monkeypatch.setattr(zones, "islands", lambda names=None: land)
    monkeypatch.setattr(cadastre, "codes_for", lambda name: {
        "Lanzarote": ["35024", "35004"], "La Graciosa": ["35024"]}.get(name, []))


def outlines(*centres: tuple[float, float]) -> gpd.GeoSeries:
    return gpd.GeoSeries([box(x - 5e-5, y - 5e-5, x + 5e-5, y + 5e-5) for x, y in centres], crs="EPSG:4326")


def test_a_building_counts_for_the_island_it_stands_on(two_islands) -> None:
    on_each = outlines((-13.50, 29.25), (-13.55, 29.05))
    assert cadastre.island_of_each("35024", on_each).tolist() == ["La Graciosa", "Lanzarote"]


def test_a_building_just_off_the_drawn_coast_goes_to_the_nearest_island(two_islands) -> None:
    pier = outlines((-13.50, 29.2195))                # 55 m south of La Graciosa, 2 km from Lanzarote
    assert cadastre.island_of_each("35024", pier).tolist() == ["La Graciosa"]


def test_a_municipality_on_one_island_needs_no_coastline(two_islands, monkeypatch) -> None:
    monkeypatch.setattr(zones, "islands", lambda names=None: pytest.fail("not needed"))
    assert cadastre.island_of_each("35004", outlines((-13.55, 29.05))).tolist() == ["Lanzarote"]


def test_a_missing_coastline_stops_the_count(two_islands, monkeypatch) -> None:
    """A failed lookup returns fewer islands, and every building would go to the one left."""
    one = zones.islands().iloc[:1]
    monkeypatch.setattr(zones, "islands", lambda names=None: one)
    with pytest.raises(RuntimeError, match="Lanzarote"):
        cadastre.island_of_each("35024", outlines((-13.55, 29.05)))


# ---------------------------------------------------------------------------
# A municipality that is missing or cut short (issue #70)
# ---------------------------------------------------------------------------

def _gml(*corners: tuple[float, float]) -> str:
    """A register file with one square building of 20 m at each corner, in metres of UTM 28N
    (the flat map of zone 28, in metres, that the cadastre uses here)."""
    buildings = "".join(f"""
  <gml:featureMember><bu-ext2d:Building gml:id="B{i}">
    <bu-core2d:beginning>1990-01-01T00:00:00</bu-core2d:beginning>
    <bu-ext2d:geometry><gml:Surface gml:id="S{i}" srsName="urn:ogc:def:crs:EPSG::32628"><gml:patches><gml:PolygonPatch>
      <gml:exterior><gml:LinearRing><gml:posList srsDimension="2">{x} {y} {x + 20} {y} {x + 20} {y + 20} {x} {y + 20} {x} {y}
      </gml:posList></gml:LinearRing></gml:exterior></gml:PolygonPatch></gml:patches></gml:Surface></bu-ext2d:geometry>
  </bu-ext2d:Building></gml:featureMember>""" for i, (x, y) in enumerate(corners))
    return f"""<?xml version="1.0" encoding="ISO-8859-1"?>
<gml:FeatureCollection gml:id="ES.SDGC.BU" xmlns:gml="http://www.opengis.net/gml/3.2"
  xmlns:bu-core2d="http://inspire.jrc.ec.europa.eu/schemas/bu-core2d/2.0"
  xmlns:bu-ext2d="http://inspire.jrc.ec.europa.eu/schemas/bu-ext2d/2.0">{buildings}
</gml:FeatureCollection>
"""


GRAN_CANARIA = [(450_000.0, 3_090_000.0), (451_000.0, 3_091_000.0)]
MADEIRA = [(320_000.0, 3_620_000.0)]


@pytest.fixture
def register(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A register of three municipalities, "downloaded" from `online`: {code: file content}."""
    online = {code: _gml(*GRAN_CANARIA) for code in ("35001", "35002", "35003")}
    monkeypatch.setattr(cadastre, "DEST", tmp_path)
    monkeypatch.setattr(cadastre, "INDEX", tmp_path / "index.json")
    monkeypatch.setattr(cadastre, "all_municipalities", lambda: [(code, f"https://x/{code}.zip") for code in online])

    def fetch(url, dest, quiet=True):
        content = online[Path(url).stem]
        if content is None:
            raise OSError("the connection was lost")
        if not dest.exists():
            with zipfile.ZipFile(dest, "w") as zf:
                zf.writestr(f"{dest.stem}.building.gml", content)
                zf.writestr(f"{dest.stem}.buildingpart.gml", "never unpacked")
        return type("Asset", (), {"path": dest})
    monkeypatch.setattr(cadastre, "fetch", fetch)
    return online


def test_a_complete_register_is_indexed_counted_and_read(register) -> None:
    index = cadastre.build_index()
    assert {code: entry["island"] for code, entry in index.items()} == dict.fromkeys(register, "Gran Canaria")
    assert cadastre.count_buildings("35001") == {"buildings": 2, "dated": 2}
    assert cadastre.buildings("35001")["year"].tolist() == [1990, 1990]
    assert [p.name for p in cadastre.DEST.rglob("*") if p.suffix == ".part" or "buildingpart" in p.name] == []


@pytest.mark.parametrize("content, why", [(None, "the connection was lost"), (_gml(), ".*holds no buildings"),
                                          (_gml(*MADEIRA), "it is on none of the islands")],
                         ids=["no download", "no buildings", "elsewhere"])
def test_a_municipality_that_cannot_be_used_stops_the_index_and_is_not_stored(register, content, why) -> None:
    good, register["35002"] = register["35002"], content
    with pytest.raises(RuntimeError, match=f"1 of 3 municipalities(.|\n)*35002: .*{why}"):
        cadastre.build_index()
    assert not cadastre.INDEX.exists()
    # And the next run tries it again.
    register["35002"] = good
    (cadastre.DEST / "A.ES.SDGC.BU.35002.zip").unlink(missing_ok=True)
    (cadastre._gml("35002")).unlink(missing_ok=True)
    assert set(cadastre.build_index()) == set(register)


def test_an_index_that_holds_an_old_failure_is_made_again(register) -> None:
    index = cadastre.build_index()
    cadastre.INDEX.write_text(json.dumps({**index, "35002": {"island": None, "bounds": None}}))
    assert cadastre.build_index() == index


def test_a_file_cut_short_is_an_error_and_is_unpacked_again(register) -> None:
    """Before, it was read as fewer buildings or none, and left as it was for ever."""
    index = cadastre.build_index()
    gml = cadastre._gml("35001")
    gml.write_text(gml.read_text()[:-200])
    for read in (cadastre.buildings, cadastre.count_buildings, cadastre._bounds_of):
        with pytest.raises(FileNotFoundError, match="cut short: run cadastre.build_index"):
            read("35001")
    assert cadastre.build_index(rebuild=True) == index
    assert cadastre.count_buildings("35001")["buildings"] == 2


def test_a_newer_archive_is_unpacked_again(register, monkeypatch) -> None:
    """The old file is whole, so nothing in it says that it is old. The build looks at the
    archives each time, without making the index again."""
    monkeypatch.setattr(cadastre, "RECORD", cadastre.DEST / "accepted.json")
    cadastre.build_index()
    assert cadastre.accept(["Gran Canaria"], []) == [] and cadastre.changes(["Gran Canaria"]) == []
    # Same length, other content: one of the two buildings has lost its year.
    newer = register["35001"].replace("1990-01-01", "--01-01---", 1)
    assert len(newer) == len(register["35001"])
    with zipfile.ZipFile(cadastre._archive("35001"), "w") as zf:
        zf.writestr("A.ES.SDGC.BU.35001.building.gml", newer)
    [change] = cadastre.changes(["Gran Canaria"])
    assert (change.code, change.now) == ("35001", {"buildings": 2, "dated": 1})
    assert cadastre._gml("35001").read_text() == newer


def test_an_archive_that_is_missing_is_downloaded_again(register, monkeypatch, capsys) -> None:
    """Or, if it cannot be, the whole file unpacked from it before is used, and that is said.
    Only for the island asked for."""
    monkeypatch.setattr(cadastre, "RECORD", cadastre.DEST / "accepted.json")
    cadastre.build_index()
    cadastre.accept(["Gran Canaria"], [])
    for code in register:
        cadastre._archive(code).unlink()
    assert cadastre.changes(["Tenerife"]) == []
    assert not any(cadastre._archive(code).exists() for code in register)

    register["35001"] = _gml(*GRAN_CANARIA, (452_000.0, 3_092_000.0))
    register["35002"] = None                                                          # no connection
    [change] = cadastre.changes(["Gran Canaria"])
    assert (change.code, change.now["buildings"]) == ("35001", 3)
    assert "WARNING: A.ES.SDGC.BU.35002.zip is missing and could not be downloaded" in capsys.readouterr().out

    cadastre._gml("35002").write_text("cut short")
    with pytest.raises(FileNotFoundError, match="cut short"):
        cadastre.changes(["Gran Canaria"])


def test_a_register_without_the_field_of_the_year_is_an_error(register) -> None:
    cadastre.build_index()
    gml = cadastre._gml("35001")
    gml.write_text(gml.read_text().replace("beginning", "begin"))
    with pytest.raises(ValueError, match="no year for any building"):
        cadastre.buildings("35001")


def test_unpacking_that_stops_halfway_leaves_no_file_to_trust(register, monkeypatch) -> None:
    def stopped(src, dst):
        dst.write(src.read(500))
        raise KeyboardInterrupt
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(cadastre.shutil, "copyfileobj", stopped)
        cadastre.build_index()
    assert not cadastre._gml("35001").exists()
    assert len(cadastre.build_index()) == 3


def test_a_damaged_archive_is_named(register) -> None:
    (cadastre.DEST / "A.ES.SDGC.BU.35003.zip").write_bytes(b"PK cut short")
    with pytest.raises(RuntimeError, match="35003.zip is damaged"):
        cadastre.build_index()


def test_the_accepted_reading_covers_every_island() -> None:
    """The file in git, against the number of municipalities the published statistics state."""
    from sensisat.config import ISLAND_BBOX, PROCESSED
    accepted = json.loads(cadastre.RECORD.read_text())
    published = json.loads((PROCESSED / "statistics" / "layers.json").read_text())["buildings-dated"]
    assert set(accepted) == set(ISLAND_BBOX)
    assert {i: len(codes) for i, codes in accepted.items()} == {
        i: entry["properties"]["municipalities"] for i, entry in published.items()}
    assert all(0 < n["dated"] <= n["buildings"] for codes in accepted.values() for n in codes.values())
