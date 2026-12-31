"""The crop map: which ground is under plastic, and in which year somebody looked."""

from __future__ import annotations

import pytest
from toy import make as plan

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
    shapefile = crops.fetch_island("gc")
    shapefile.rename(shapefile.with_name("GC_MCultivos.shp"))
    with pytest.raises(ValueError, match="no survey year in crop map filename 'GC_MCultivos.shp'"):
        crops.survey_year("Gran Canaria")


def test_a_survey_that_lost_the_field_is_an_error_and_not_an_island_without_greenhouses(toy, monkeypatch):
    monkeypatch.setattr(crops, "FIELD", "TECNICA")
    with pytest.raises(KeyError, match="TECNICA missing from the gc crop map"):
        crops.greenhouse_mask("Gran Canaria")


def test_an_archive_without_a_shapefile_is_an_error(toy):
    [url] = [u for u in toy.server.files if "_gc_shp" in u]
    toy.server.files[url] = plan._zip({"readme.txt": b"-"})
    with pytest.raises(FileNotFoundError, match="no shapefile inside .*gc_shp.zip"):
        crops.fetch_island("gc")
