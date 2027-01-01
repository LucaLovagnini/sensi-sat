"""Coastlines, protected ground, and the roads and buildings to cut out of it."""

from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pytest
import requests
from shapely.geometry import box, mapping
from toy import make as plan

from sensisat import qa, zones
from sensisat.grid import for_island
from sensisat.stats import zone_masks

OVERPASS = zones.OVERPASS


def on_grid(frame: gpd.GeoDataFrame, island: str = "Gran Canaria") -> np.ndarray:
    transform, shape = for_island(island)
    [mask] = zone_masks(frame, transform, shape, "EPSG:4326").values()
    return mask


def search(name: str) -> str:
    """The planted answer of the place-name search for one island."""
    return f"{zones.NOMINATIM}?q={name.replace(' ', '%20')}*"


# ---------------------------------------------------------------------------- the coastlines

def test_the_island_is_chosen_and_not_the_point_or_the_municipality_of_the_same_name(toy):
    land = zones.islands()
    assert land["name"].tolist() == list(plan.BOXES)
    assert (land["osm_id"] == 3).all()
    for island, patch in plan.LAND.items():
        mask = on_grid(land[land["name"] == island], island)
        assert mask.sum() == patch.pixels and mask[patch.cells].all()


def test_where_no_answer_is_called_an_island_the_first_outline_is_taken(toy):
    """So it is for five of the eight real ones, whose outline is of kind "political"."""
    [first, *rest] = [a for a in json.loads(toy.server.files[search("Lanzarote")]) if a["osm_id"] != 3]
    toy.server.files[search("Lanzarote")] = json.dumps([first, *rest]).encode()
    assert zones.islands(["Lanzarote"])["osm_id"].tolist() == [2]


def test_the_search_is_asked_once_and_at_most_once_a_second(toy):
    """The rule of the service. Three islands: no wait before the first."""
    zones.islands()
    assert toy.clock.slept == pytest.approx([1.1, 1.1])
    toy.server.down = True
    assert zones.islands()["name"].tolist() == list(plan.BOXES)
    assert zones.islands(["Lanzarote"])["name"].tolist() == ["Lanzarote"]
    assert len(toy.server.asked) == 3


def test_an_island_that_was_not_found_is_looked_up_again_the_next_time(toy, capsys):
    """The short list is kept, and must not answer for the whole archipelago."""
    answer = toy.server.files.pop(search("Lanzarote"))
    toy.server.files[search("Lanzarote")] = b"[]"
    assert zones.islands()["name"].tolist() == ["Gran Canaria", "La Graciosa"]
    assert "! Lanzarote: Nominatim found nothing" in capsys.readouterr().out
    toy.server.files[search("Lanzarote")] = answer
    assert zones.islands()["name"].tolist() == list(plan.BOXES)


def test_a_place_without_an_outline_is_an_error(toy):
    point = {"type": "Point", "coordinates": [-13.7, 29.0]}
    toy.server.files[f"{zones.NOMINATIM}?q=Parque*"] = json.dumps([{"geojson": point}, {"type": "x"}]).encode()
    with pytest.raises(LookupError, match="no polygon geometry for 'Parque Nacional de Timanfaya'"):
        zones.timanfaya()


# ----------------------------------------------------------- ground where nobody may build

def test_the_strictest_protection_an_island_has_is_its_check(toy):
    """On Gran Canaria the reserve, and neither the park where people live nor the monument.
    Lanzarote has only a monument. What lies at sea is cut off."""
    label, ground = zones.control_areas_for("Gran Canaria")
    assert label == "1 protected areas (tier 1)"
    mask = on_grid(ground)
    assert mask[plan.RESERVE.r0:plan.RESERVE.r1, plan.RESERVE.c0:plan.LAND["Gran Canaria"].c1].all()
    assert mask.sum() == 60 * (201 - 129)

    label, ground = zones.control_areas_for("Lanzarote")
    assert label == "1 protected areas (tier 1+2)"
    assert on_grid(ground, "Lanzarote").sum() == plan.MONUMENT.pixels
    with pytest.raises(LookupError, match="'La Graciosa'"):
        zones.control_areas_for("La Graciosa")
    assert len([url for url in toy.server.downloads() if "eennpp" in url]) == 1


def test_a_newer_register_of_protected_areas_is_used(toy, tmp_path):
    """Its archive lies in the folder that it is unpacked into, and stays there."""
    assert len(zones.protected_areas()) == 4
    frame = gpd.GeoDataFrame({"categoria": ["Parque Rural"]}, geometry=[box(-15.6, 28, -15.5, 28.1)], crs="EPSG:4326")
    archive = toy.raw / "enp" / "eennpp.zip"
    archive.write_bytes(newer := plan._shapefile(frame, "eennpp", tmp_path / "newer"))
    assert zones.protected_areas()["categoria"].tolist() == ["Parque Rural"]
    assert archive.read_bytes() == newer


def test_without_its_archive_the_register_on_disk_is_used_and_kept(toy, tmp_path):
    """It was downloaded again, and the register of that day took the place of the only copy."""
    zones.protected_areas()
    (toy.raw / "enp" / "eennpp.zip").unlink()
    frame = gpd.GeoDataFrame({"categoria": ["Parque Rural"]}, geometry=[box(-15.6, 28, -15.5, 28.1)], crs="EPSG:4326")
    toy.server.files[zones.ENP_URL] = plan._shapefile(frame, "eennpp", tmp_path / "newer")
    assert len(zones.protected_areas()) == 4 and not (toy.raw / "enp" / "eennpp.zip").exists()


def test_protected_areas_without_a_map_are_an_error(toy):
    toy.server.files[zones.ENP_URL] = plan._zip({"readme.txt": b"-"})
    with pytest.raises(FileNotFoundError, match="no shapefile inside .*eennpp.zip"):
        zones.protected_areas()


def test_thirty_metres_around_every_road_and_building_are_left_out(toy):
    """The road runs along the edge between two rows. A row is 9.98 m, so the middles of three
    rows on each side are within 30 m (the third is at 24.95 m): 6 rows of 72 pixels. Around
    the hut, one pixel, are the pixels up to three away in each direction (24.95 m, and 22.06 m
    across), but not the four corners, at 33.3 m: 7 x 7 - 4 = 45."""
    label, control = zones.negative_control_for("Gran Canaria")
    mask = on_grid(control)
    road = slice(plan.ROAD_ROW - 3, plan.ROAD_ROW + 3)
    assert not mask[road].any() and mask[plan.ROAD_ROW - 4, 129:201].all() and mask[plan.ROAD_ROW + 3, 129:201].all()
    assert not mask[plan.HUT.r0 - 3:plan.HUT.r1 + 3, plan.HUT.c0].any()
    assert mask.sum() == (60 - 6) * 72 - 45

    toy.server.down = True                                             # kept on disk
    assert on_grid(zones.negative_control_for("Gran Canaria")[1]).sum() == mask.sum()


def test_what_is_kept_ends_with_the_protected_ground(toy):
    """The road goes on for 200 m on both sides. Tenerife's roads, kept whole, were 80 MB."""
    _, ground = zones.control_areas_for("Gran Canaria")
    polygon = ground.geometry.iloc[0]
    clipped = zones.infrastructure_in(polygon, key="clipped").geometry.iloc[0]
    whole = zones.infrastructure_in(polygon, key="whole", clip=False).geometry.iloc[0]
    assert clipped.difference(polygon.buffer(1e-9)).is_empty and not whole.difference(polygon).is_empty
    west, south, east, north = polygon.bounds
    assert f"({south},{west},{north},{east})" in toy.server.sent["data"]


def test_ground_without_roads_or_buildings_is_kept_whole(toy):
    toy.server.files[OVERPASS] = b'{"elements": []}'
    assert on_grid(zones.negative_control_for("Lanzarote")[1], "Lanzarote").sum() == plan.MONUMENT.pixels
    toy.server.down = True
    assert on_grid(zones.negative_control_for("Lanzarote")[1], "Lanzarote").sum() == plan.MONUMENT.pixels


def test_a_refusal_by_the_map_service_is_not_kept_as_no_roads(toy):
    del toy.server.files[OVERPASS]
    with pytest.raises(requests.HTTPError):
        zones.negative_control_for("Gran Canaria")
    assert not list(toy.zones.glob("*infra*"))


@pytest.mark.parametrize("trouble", ["the column has another name", "the coastline is missing", "no server"])
def test_a_check_that_cannot_be_made_fails_and_is_not_called_unnecessary(toy, monkeypatch, trouble):
    """Each of these was reported as "no protected area qualifies on this island", a skip: a
    KeyError is a LookupError to Python, and without its coastline an island touches nothing."""
    if trouble == "the column has another name":
        real = zones.protected_areas()
        monkeypatch.setattr(zones, "protected_areas", lambda: real.rename(columns={"categoria": "category"}))
    elif trouble == "the coastline is missing":
        toy.server.files[search("Gran Canaria")] = b"[]"
    else:
        toy.server.down = True
    transform, shape = for_island("Gran Canaria")
    gate = qa.negative_control("settlement-era-b", "Gran Canaria", np.zeros(shape), transform)
    assert not gate.skipped and not gate.passed
    assert qa.negative_control("settlement-era-b", "La Graciosa", np.zeros(shape), transform).skipped


# ------------------------------------------------------------------------ outlines by hand

def test_an_outline_given_by_hand_is_kept_and_listed(toy, tmp_path):
    outline = box(-17.9, 28.6, -17.8, 28.7)
    assert zones.summary() == "no zones cached yet"
    zones.save_manual("lava", mapping(outline))
    (toy.zones / "broken.geojson").write_text("{")
    listed = zones.summary().splitlines()
    assert listed[0].split()[:2] == ["broken", "unreadable"] and listed[1].split() == ["lava", "1", "feature(s)"]

    metres = gpd.GeoDataFrame({"id": [1]}, geometry=[outline], crs="EPSG:4326").to_crs("EPSG:32628")
    metres.to_file(tmp_path / "by_hand.gpkg")
    read = zones.load_geojson(tmp_path / "by_hand.gpkg", "lava")
    assert read["name"].tolist() == ["lava"] and read.crs.to_epsg() == 4326
    assert zones._geojson_dict(read)["features"][0]["properties"]["name"] == "lava"
