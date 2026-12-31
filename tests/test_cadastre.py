"""Counting registered buildings per island, and noticing a municipality that is not all there."""

from __future__ import annotations

import json
import os
import time
import zipfile
import zlib
from pathlib import Path
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import box

from sensisat import zones
from sensisat.datasets import cadastre
from sensisat.grid import for_island, split
from sensisat.raster import area_km2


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


def test_a_building_without_an_outline_is_on_no_island(two_islands) -> None:
    """It has no distance to either, and was counted on the first of the two."""
    with pytest.raises(ValueError, match="35024: 1 building without an outline"):
        cadastre.island_of_each("35024", outlines((-13.50, 29.25), (-13.55, 29.05)).where([True, False]))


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


ALL_MUNICIPALITIES = cadastre.all_municipalities           # the fixture below replaces it
GRAN_CANARIA = [(450_000.0, 3_090_000.0), (451_000.0, 3_091_000.0)]
MADEIRA = [(320_000.0, 3_620_000.0)]


@pytest.fixture
def register(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A register of three municipalities, "downloaded" from `online`: {code: file content}."""
    online = {code: _gml(*GRAN_CANARIA) for code in ("35001", "35002", "35003")}
    monkeypatch.setattr(cadastre, "DEST", tmp_path)
    monkeypatch.setattr(cadastre, "INDEX", tmp_path / "index.json")
    addresses = {code: f"https://x/{code}-A TOWN/A.ES.SDGC.BU.{code}.zip" for code in online}
    monkeypatch.setattr(cadastre, "all_municipalities", lambda: list(addresses.items()))
    manifest: dict[str, dict] = {}
    monkeypatch.setattr(cadastre, "_load_manifest", lambda: manifest)

    def fetch(url, dest, quiet=True):
        content = online[Path(url).stem[-5:]]
        if content is None:
            raise OSError("the connection was lost")
        if isinstance(content, bytes):
            dest.write_bytes(content)
        elif not dest.exists():
            with zipfile.ZipFile(dest, "w") as zf:
                zf.writestr(f"{dest.stem}.building.gml", content)
                zf.writestr(f"{dest.stem}.buildingpart.gml", "never unpacked")
        manifest[url] = {"sha256": cadastre._sha256(dest), "downloaded_at": "2026-09-19T23:06:14+0100"}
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
    """The old file is whole, so nothing in it says that it is old. A missing archive is
    downloaded, and only for the island asked for."""
    monkeypatch.setattr(cadastre, "RECORD", cadastre.DEST / "accepted.json")
    cadastre.build_index()
    assert cadastre.accept(["Gran Canaria"], []) == [] and cadastre.changes(["Gran Canaria"]) == []
    # Same length, other content: one of the two buildings has lost its year.
    register["35001"] = newer = register["35001"].replace("1990-01-01", "--01-01---", 1)
    assert len(newer) == len(register["35002"])
    cadastre._archive("35001").unlink()
    assert cadastre.changes(["Tenerife"]) == [] and not cadastre._archive("35001").exists()
    [change] = cadastre.changes(["Gran Canaria"])
    assert (change.code, change.now) == ("35001", {"buildings": 2, "dated": 1})
    assert cadastre._gml("35001").read_text() == newer


@pytest.mark.parametrize("trouble, said", [
    ("no connection", "is missing and could not be downloaded .*build again when"),
    ("off the list", "list no longer holds this municipality: run cadastre.build_index.*delete that one's archive too"),
    ("copied in by hand", "is not the file in data/raw/manifest.json: delete it"),
    ("never downloaded", "was never downloaded: run cadastre.build_index")])
def test_only_the_archive_that_was_downloaded_is_built(register, monkeypatch, trouble, said) -> None:
    """Whole files unpacked before are there each time, and are not used instead."""
    cadastre.build_index()
    if trouble == "copied in by hand":
        cadastre._archive("35002").write_bytes(cadastre._archive("35002").read_bytes() + b"x")
    else:
        cadastre._archive("35002").unlink()
        register["35002"] = None
    if trouble == "off the list":
        monkeypatch.setattr(cadastre, "all_municipalities", lambda: [("35001", "https://x/35001.zip")])
    if trouble == "never downloaded":
        cadastre._load_manifest().clear()
        cadastre._load_manifest()["https://x/A.ES.SDGC.BU.35001.zip"] = {
            "sha256": cadastre._sha256(cadastre._archive("35001")), "downloaded_at": "2026-09-19T23:06:14+0100"}
    name = "35002" if trouble == "never downloaded" else "35002-A TOWN"
    with pytest.raises((ConnectionError, ValueError, FileNotFoundError, LookupError), match=f"^{name}: .*{said}"):
        cadastre.changes(["Gran Canaria"])


@pytest.mark.parametrize("known", ["the old address", "both"])
def test_an_archive_that_moved_to_another_address_is_still_found(register, monkeypatch, known) -> None:
    """The manifest keeps the old address too, and first: its entry was taken for the archive on
    disk, so "delete it, and it is downloaded again" could be repeated for ever."""
    cadastre.build_index()
    manifest, archive = cadastre._load_manifest(), cadastre._archive("35002")
    new = "https://x/35002-A TOWN/A.ES.SDGC.BU.35002.zip"
    old = {"https://x/35002-OLD NAME/A.ES.SDGC.BU.35002.zip": {"sha256": "another", "downloaded_at": "2026-01-01T00:00:00+0000"}}
    recorded = {**old, **manifest}
    manifest.clear()
    manifest.update(recorded)
    cadastre._check_archive("35002")                                     # the one on disk is the latest

    if known == "the old address":
        del manifest[new]
    archive.unlink()
    download, asked = cadastre.fetch, []

    def fetch(url, dest, quiet=True):
        asked.append(url)
        if "OLD" in url:
            raise OSError("404 not found")
        return download(url, dest, quiet)
    monkeypatch.setattr(cadastre, "fetch", fetch)
    cadastre._check_archive("35002")
    assert archive.exists() and asked == ([*old, new] if known == "the old address" else [new])
    cadastre._check_archive("35002")


def test_making_the_index_does_not_accept_an_archive_copied_in_by_hand(register) -> None:
    """The download step wrote down whatever file was there as the one that was downloaded."""
    cadastre.build_index()
    cadastre.INDEX.unlink()
    recorded = json.dumps(cadastre._load_manifest())
    cadastre._archive("35002").write_bytes(cadastre._archive("35001").read_bytes() + b"x")
    with pytest.raises(RuntimeError, match="35002-A TOWN: .*is not the file in data/raw/manifest.json"):
        cadastre.codes_for("Gran Canaria")
    assert json.dumps(cadastre._load_manifest()) == recorded and not cadastre.INDEX.exists()


def test_no_position_of_the_old_file_is_left_beside_the_new_one(register, monkeypatch) -> None:
    """GDAL writes it down in a small file, which is read instead of the buildings."""
    cadastre.build_index()
    gml = cadastre._gml("35001")
    gml.write_text("an older reading")
    gml.with_suffix(".gfs").write_text("its position")
    replace = cadastre.os.replace

    def stopped_after(source, target):
        replace(source, target)
        if Path(target) == gml:
            raise KeyboardInterrupt
    monkeypatch.setattr(cadastre.os, "replace", stopped_after)
    with pytest.raises(KeyboardInterrupt):
        cadastre.unpack("35001")
    assert gml.read_text() == register["35001"] and not gml.with_suffix(".gfs").exists()


def test_a_file_that_changes_after_it_was_read_is_named(register) -> None:
    """The buildings of a municipality, or the index: without a town in it, or with a town moved
    to the other island, an island is drawn from other files than those that were counted."""
    index = json.dumps(cadastre.build_index())
    gml, name = cadastre._gml("35002"), "A.ES.SDGC.BU.35002.building.gml"
    whole = gml.read_text()

    def after(change) -> list[str]:
        cadastre.on_disk(["Gran Canaria"])
        assert cadastre.changed_since_read() == []
        time.sleep(0.02)                                            # some systems tell the time in steps of 4 ms
        change()
        return cadastre.changed_since_read()

    assert after(lambda: gml.write_text(whole.replace("1990", "1991"))) == [name]

    def edited_with_the_old_date() -> None:
        old = gml.stat()
        gml.write_text(whole.replace("1990", "1992"))
        os.utime(gml, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert after(edited_with_the_old_date) == [name]
    assert after(gml.unlink) == [name]
    assert after(lambda: (gml.write_text("other buildings"), gml.write_text(whole))) == [name], "put back"
    assert after(lambda: cadastre.INDEX.write_text(index.replace("35002", "35009"))) == ["index.json"]
    cadastre.INDEX.unlink()
    assert after(lambda: (cadastre.INDEX.unlink(), cadastre.build_index())) == ["index.json"], "made again"


def test_a_province_that_answers_without_municipalities_stops_the_index(register, monkeypatch) -> None:
    """A maintenance page comes with status 200, and the index would have lost a province."""
    import requests

    def get(url, **kwargs):
        text = "<html>En mantenimiento</html>" if "_38" in url else 'href="https://x/35001-A TOWN/A.ES.SDGC.BU.35001.zip"'
        return SimpleNamespace(url=url, text=text, raise_for_status=lambda: None)
    monkeypatch.setattr(requests, "get", get)
    assert [code for code, _ in cadastre.municipalities("35")] == ["35001"]
    monkeypatch.setattr(cadastre, "all_municipalities", ALL_MUNICIPALITIES)
    with pytest.raises(ConnectionError, match="atom_38.xml answered without a single municipality"):
        cadastre.build_index()
    assert not cadastre.INDEX.exists()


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
    register["35003"] = b"PK cut short"
    with pytest.raises(RuntimeError, match="35003-A TOWN: .*35003.zip is damaged .*delete it"):
        cadastre.build_index()


@pytest.mark.parametrize("error", [zlib.error("invalid block type"), EOFError()], ids=["bad data", "too short"])
def test_an_archive_damaged_inside_is_named_too(register, monkeypatch, error) -> None:
    """Its list of files can be read, and the error comes while a file is unpacked."""
    def broken(src, dst):
        raise error
    monkeypatch.setattr(cadastre.shutil, "copyfileobj", broken)
    with pytest.raises(RuntimeError, match="35001-A TOWN: .*35001.zip is damaged .*delete it"):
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


# ---------------------------------------------------------------------------
# Drawing the outlines, on the toy archipelago
# ---------------------------------------------------------------------------

def test_the_oldest_building_of_a_place_gives_its_year(toy, capsys) -> None:
    """Six outlines of 60 m, five places. 60 m are 6 rows of 9.98 m by 7 columns of 8.83 m,
    so 42 middles of pixels, or 1 row or column more or less where the edge falls.

    1: 1970, and another town hall has one of 1930 there: 1930 stays. 2: 1850, drawn as 1900.
    3 and 4: "--01-01" and "88-01-01", which could be 1888 or 1988: built, year unknown.
    5: 2010 and 1960, one over the other: 1960.
    """
    drawn, transform, crs = cadastre.year_first_built("Gran Canaria")
    assert drawn.shape == for_island("Gran Canaria")[1] and transform == for_island("Gran Canaria")[0]
    values, pixels = np.unique(drawn[drawn > 0], return_counts=True)
    assert [int(cadastre.decode_year(v)) for v in values] == [1900, 1930, 1960, -1]
    assert ((pixels[:3] >= 35) & (pixels[:3] <= 56)).all() and 70 <= pixels[3] <= 112
    assert "Gran Canaria: municipality   2/2  38048" in capsys.readouterr().out

    built = area_km2(cadastre.built_mask(drawn, 1930), transform)
    assert built == pytest.approx(2 * 0.060 ** 2, rel=0.15)
    # On the finer grid of the published layer, the same ground.
    fine, fine_transform = split(*for_island("Gran Canaria"), 2)
    finer, _, _ = cadastre.year_first_built("Gran Canaria", transform=fine, shape=fine_transform, progress=False)
    assert area_km2(finer > 0, fine) == pytest.approx(5 * 0.060 ** 2, rel=0.05)


def test_an_island_without_a_town_hall_of_its_own_has_its_buildings(toy) -> None:
    """La Graciosa belongs to Teguise, whose middle is on Lanzarote."""
    index = cadastre.build_index()
    assert index["35024"]["island"] == "Lanzarote"
    assert cadastre.codes_for("La Graciosa") == cadastre.codes_for("Lanzarote") == ["35024"]
    years = {i: set(cadastre.decode_year(np.unique(cadastre.year_first_built(i, progress=False)[0])).tolist()) - {0}
             for i in ("Lanzarote", "La Graciosa")}
    assert 1985 in years["La Graciosa"] and 1999 in years["Lanzarote"]


def test_an_island_without_municipalities_is_an_error_and_not_an_empty_map(toy) -> None:
    with pytest.raises(LookupError, match="no cadastral municipalities indexed for 'Gran Canaria'"):
        cadastre.year_first_built("Gran Canaria", codes=[])


def test_the_position_of_a_municipality_is_the_same_from_its_notes_and_from_its_outlines(toy) -> None:
    """GDAL writes notes beside a file it has read (.gfs), and they are read instead of 40 MB."""
    cadastre.build_index()
    notes = cadastre._gml("35001").with_suffix(".gfs")
    assert notes.exists()
    from_notes = cadastre._bounds_of("35001")
    notes.unlink()
    assert cadastre._bounds_of("35001") == pytest.approx(from_notes, abs=2e-5)
