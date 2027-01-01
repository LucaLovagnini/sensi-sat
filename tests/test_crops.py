"""The crop map: which ground is under plastic, and in which year somebody looked."""

from __future__ import annotations

import geopandas as gpd
import pytest
from shapely.geometry import box
from toy import make as plan
from toy import more

from sensisat.datasets import crops
from sensisat.grid import for_island


def test_only_the_covered_parcels_are_greenhouses(toy):
    """One parcel is under plastic and one is an open field."""
    mask, transform, _ = crops.greenhouse_mask("Gran Canaria")
    assert mask.shape == for_island("Gran Canaria")[1] and transform == for_island("Gran Canaria")[0]
    assert (mask[plan.GREENHOUSES.cells] == 1).all() and mask.sum() == plan.GREENHOUSES.pixels
    assert len(crops.parcels("Gran Canaria", greenhouse_only=False)) == 2


def test_an_island_without_greenhouses_has_an_empty_map_and_not_an_error(toy):
    mask, _, _ = crops.greenhouse_mask("Lanzarote")
    assert mask.shape == for_island("Lanzarote")[1] and not mask.any()


def test_the_survey_year_is_the_one_in_the_name_of_the_file(toy):
    """La Graciosa has no survey of its own: Lanzarote's covers it."""
    assert {i: crops.survey_year(i) for i in plan.BOXES} == {"Gran Canaria": 2024, "Lanzarote": 2025,
                                                              "La Graciosa": 2025}
    assert len(toy.server.downloads()) == 2


def test_a_file_without_a_year_in_its_name_is_an_error(toy):
    [url] = [u for u in toy.server.files if "_gc_shp" in u]
    toy.server.files[url] = more.renamed(toy.server.files[url], "GC_MCultivos_2024", "GC_MCultivos")
    with pytest.raises(ValueError, match="no survey year in crop map filename 'GC_MCultivos.shp'"):
        crops.survey_year("Gran Canaria")


def test_a_survey_that_lost_the_field_is_an_error_and_not_an_island_without_greenhouses(toy, monkeypatch):
    monkeypatch.setattr(crops, "FIELD", "TECNICA")
    with pytest.raises(KeyError, match="TECNICA missing from the gc crop map"):
        crops.greenhouse_mask("Gran Canaria")


def test_an_archive_without_a_shapefile_is_an_error(toy):
    [url] = [u for u in toy.server.files if "_gc_shp" in u]
    toy.server.files[url] = plan._zip({"readme.txt": b"-"})
    with pytest.raises(ValueError, match="gc_shp.zip holds no map.* or delete it, and it is downloaded"):
        crops.fetch_island("gc")


def newer_survey(folder, name: str) -> bytes:
    """Another survey of Gran Canaria: everything that was an open field is under plastic now."""
    frame = gpd.GeoDataFrame({"TECNICA_NA": ["Invernadero"], "AREA_M2": [1.0]}, crs="EPSG:4326",
                             geometry=[box(*plan.bounds("Gran Canaria", plan.FIELD))]).to_crs("EPSG:32628")
    return plan._shapefile(frame, name, folder)


@pytest.mark.parametrize("name", ["GC_MCultivos_2024", "GC_MCultivos_2026"])
def test_a_newer_survey_put_in_the_place_of_the_old_one_is_used(toy, tmp_path, capsys, name):
    """With the name of the old one or with another: the old file stays in the folder then, and its
    name comes first."""
    assert crops.greenhouse_mask("Gran Canaria")[0].sum() == plan.GREENHOUSES.pixels
    assert "unpacking it again" not in capsys.readouterr().out
    (crops.DEST / "gc_shp.zip").write_bytes(newer_survey(tmp_path / "newer", name))

    mask = crops.greenhouse_mask("Gran Canaria")[0]
    assert mask[plan.FIELD.cells].all() and mask.sum() == plan.FIELD.pixels
    assert crops.survey_year("Gran Canaria") == int(name[-4:])
    assert ("gc_shp.zip: unpacking it again" in capsys.readouterr().out) == name.endswith("2024")


def test_without_the_archive_the_survey_on_disk_is_used_and_kept(toy, tmp_path):
    """The producer has another survey under the same address by now, with the same file name."""
    before = crops.greenhouse_mask("Gran Canaria")[0]
    (crops.DEST / "gc_shp.zip").unlink()
    [url] = [u for u in toy.server.files if "_gc_shp" in u]
    toy.server.files[url] = newer_survey(tmp_path / "newer", "GC_MCultivos_2024")
    assert (crops.greenhouse_mask("Gran Canaria")[0] == before).all() and len(toy.server.downloads()) == 1
