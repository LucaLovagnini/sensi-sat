"""The layer registry's contract, checked without touching any data."""

from __future__ import annotations

import inspect
import json
from datetime import datetime

import pytest

from sensisat import layers
from sensisat.config import ISLAND_BBOX, PROCESSED


def test_every_layer_declares_what_it_measures():
    for name, spec in layers.LAYERS.items():
        assert spec.name == name
        assert spec.measure in {"extent", "surface", "change"}, name
        assert spec.encoding in layers_encodings(), name
        assert spec.sources and all(spec.sources), name
        assert spec.description.strip(), name
        assert spec.resolution_m > 0, name


def layers_encodings() -> set[str]:
    from sensisat.catalog import UNITS
    return set(UNITS) | {"classes"}


def _published_per_island() -> dict[str, dict[str, dict]]:
    """{layer: {island: properties}} from the statistics file — tracked in git, so
    this reads no build output and runs in every checkout."""
    stats = json.loads((PROCESSED / "statistics" / "layers.json").read_text())
    return {layer: {island: entry["properties"] for island, entry in islands.items()}
            for layer, islands in stats.items()}


def test_temporal_extents_are_ordered_and_parseable():
    per_island = _published_per_island()
    for name, spec in layers.LAYERS.items():
        start = datetime.fromisoformat(spec.start)
        end = datetime.fromisoformat(layers.temporal_end(spec, per_island.get(name)))
        assert start < end, name


def test_a_read_date_caps_the_time_span_only_when_it_comes_first():
    """CodeRabbit on #35: the cadastre copy was read in September 2026, so a span
    ending 2026-12-31 claimed months no data could cover. The read date caps the
    end in the read year, and leaves an earlier year's 31 December alone."""
    from dataclasses import replace

    spec = replace(layers.LAYERS["buildings-dated"], read="2026-09-19")
    series = {"a": {"extent_by_year": {"2025": 1.0, "2026": 1.1}}}
    assert layers.temporal_end(spec, series) == "2026-09-19"
    older = {"a": {"extent_by_year": {"2024": 1.0, "2025": 1.1}}}
    assert layers.temporal_end(spec, older) == "2025-12-31"
    assert layers.temporal_end(replace(spec, read=None), series) == "2026-12-31"


def test_the_cadastre_time_span_ends_where_its_data_does():
    """Issue #31. The cadastre's range was typed as 1900-2020 — in its STAC
    description and temporal extent, the viewer's note, docs/pipeline.md — while
    the published layer held years to 2026, so a catalogue search for anything
    after 2020 missed it. Its end is now read from the build, by one function that
    both the catalogue and the viewer's generated facts use."""
    from sensisat import facts
    from sensisat.catalog import _description_values, _fill

    spec = layers.LAYERS["buildings-dated"]
    assert spec.end is None, "the cadastre's end is typed again"
    islands = _published_per_island()["buildings-dated"]
    newest = max(int(y) for props in islands.values() for y in props["extent_by_year"])
    # The span ends on the day the register was read when that came before the
    # newest year's 31 December: no data covers the months after the read.
    assert layers.temporal_end(spec, islands) == min(f"{newest}-12-31", spec.read)
    assert facts.last_year("buildings-dated") == newest

    stats = {"buildings-dated": {i: {"properties": p} for i, p in islands.items()}}
    text = _fill(spec.description, **_description_values(spec, {}, stats))
    assert f"1900-{newest}" in text, text
    with pytest.raises(ValueError, match="no statistics"):
        layers.temporal_end(spec, {})


def test_the_ten_metre_layers_are_the_ones_that_stack():
    """Only layers with the shared grid's own pixels can be compared pixel by pixel."""
    assert set(layers.TEN_METRE_LAYERS) == {
        "settlement-era-a", "settlement-era-b", "covered-agriculture", "density-current",
    }
    assert {n: s.parts for n, s in layers.LAYERS.items()} == {
        **dict.fromkeys(layers.TEN_METRE_LAYERS, 1),
        "buildings-dated": 2, "density-trend": None, "loss-events": None}


def test_the_building_layer_cuts_each_shared_pixel_in_four_and_ships_one_band(monkeypatch, tiny_transform):
    """5 m pixels, two by two in each shared one, from the outlines and not from a 10 m
    raster: a building that covers the centre of one small pixel is drawn there alone."""
    import numpy as np

    from sensisat import derive, grid, qa
    from sensisat.datasets import cadastre

    shape = (3, 4)
    monkeypatch.setattr(layers, "for_island", lambda island: (tiny_transform, shape))
    monkeypatch.setattr(derive, "island_mask", lambda island, t, s, crs: np.ones(s, bool))
    monkeypatch.setattr(cadastre, "codes_for", lambda island: ["35001"])

    def drawn(island, *, transform, shape):
        years = np.zeros(shape, "uint8")
        years[1, 1], years[4, 5] = 116, 255             # 2015, and an outline without a year
        return years, transform, "EPSG:4326"
    monkeypatch.setattr(cadastre, "year_first_built", drawn)
    built = layers.build("buildings-dated", "Gran Canaria")

    assert built.data.shape == (6, 8) and built.data.dtype == "uint8"
    assert len(built.band_descriptions) == 1
    assert qa.grid_nesting("buildings-dated", "Gran Canaria", (built.transform, built.data.shape),
                           (tiny_transform, shape), 2).passed
    assert built.transform.a == pytest.approx(grid.PIXEL_DEG / 2)
    quarter = built.properties["footprint_km2"], built.properties["undated_km2"]
    assert quarter == (0.0, 0.0), "two pixels of 22 m2 are under the third decimal of a km2"
    assert set(built.properties["extent_by_year"]) == {2015}


def test_the_yearly_series_is_the_area_of_each_year_added_up():
    """The series is computed by counting values row by row. Held against the plain
    definition, on rows whose pixels differ in area: the area of everything dated so far."""
    import numpy as np

    from sensisat import encoding as enc
    from sensisat.raster import area_km2

    rng = np.random.default_rng(5)
    years = rng.choice(np.array([0, 0, 0, 1, 90, 91, 116, 127, 255], "uint8"), (400, 300))
    from rasterio.transform import from_origin
    transform = from_origin(-15.5, 28.1, 5e-3, 5e-3)        # two degrees tall, so the area varies
    series = layers.extent_by_year(years, transform)
    assert list(series) == list(range(1900, 2027))
    for year in (1900, 1950, 1989, 2015, 2026):
        assert series[year] == round(area_km2(enc.built_by(years, year), transform), 3)
    assert layers.extent_by_year(np.full((3, 3), 255, "uint8"), transform) == {}


def test_density_trend_stays_on_its_own_grid():
    """GHSL holds m2 per cell, so resampling it would require rescaling every value."""
    assert layers.LAYERS["density-trend"].resolution_m != 10


def test_unknown_layer_is_rejected_by_name():
    with pytest.raises(ValueError, match="unknown layer"):
        layers.build("no-such-layer", "Tenerife")


def test_greenhouse_masking_applies_to_exactly_the_agreed_layers():
    """M1.2: masked out of the urban and sealing layers, published on its own."""
    masked = {"settlement-era-a", "settlement-era-b", "density-current"}
    for name in masked:
        assert "Mapa de Cultivos" in layers.LAYERS[name].sources or name == "density-current", name
    assert layers.LAYERS["covered-agriculture"].measure == "extent"
    assert "buildings-dated" not in masked   # a cadastral building is not a greenhouse


def test_every_island_has_a_box():
    assert len(ISLAND_BBOX) == 8


def test_only_the_cadastre_calls_its_year_a_rebuild():
    """CLAUDE.md §11: a *reforma integral* — a comprehensive renovation — resets the
    year the Catastro holds, so `buildings-dated` means "built OR comprehensively
    rebuilt". That is a property of a legal register, not of the layer's shape. WSF
    Evolution's year is the epoch a satellite first saw settlement on that pixel, and
    nothing resets when a building is renovated. So the correction belongs to the
    cadastre alone: copying it onto `settlement-era-a` would publish a cadastral
    semantic on a radar product, and dropping it from `buildings-dated` restores the
    mislabel that M3 measured the cost of (24–33 % of "new construction" already
    standing in 2015)."""
    cadastre = inspect.getsource(layers._buildings_dated)
    era_a = inspect.getsource(layers._settlement_era_a)
    assert "year built or comprehensively rebuilt" in cadastre
    assert "year first built" not in cadastre, "the wording this replaced is back"
    assert "year first built" in era_a
    assert "rebuilt" not in era_a, "a cadastral semantic has spread to WSF Evolution"


def test_the_encoding_key_is_dispatch_and_must_not_be_corrected():
    """`spec.encoding` reads like a description and is not one. It is the key that
    selects the QA gate (`build.py` -> `qa.growth_only`), the zonal kind, the
    catalogue's units and `PROVENANCE_CLASSES` — and it is published verbatim as
    `sensisat:encoding`. The two year layers share it deliberately: they have the same
    SHAPE (a uint8 year plus a provenance band), which is what the dispatch asks
    about, even though they do not mean the same thing. So "or comprehensively
    rebuilt" goes in the band description, which is prose, and NOT here: changing this
    for one layer breaks dispatch, and changing it for both applies the cadastre's
    semantics to a satellite product. This test is the note that the shared value is
    intended, so a later reader does not "fix" it."""
    from sensisat.catalog import UNITS
    assert layers.LAYERS["buildings-dated"].encoding == "year first built"
    assert layers.LAYERS["settlement-era-a"].encoding == "year first built"
    assert "year first built" in UNITS, "the encoding key is looked up, not read"


def _fake_density_sources(monkeypatch, tiny_transform, imd):
    """Stand-ins for the Copernicus, crop-survey and island-outline adapters, so the
    real `_density_current` runs on a few hand-made pixels."""
    import numpy as np

    from sensisat import derive
    from sensisat.datasets import copernicus, crops

    shape = imd.shape
    greenhouse = np.zeros(shape, bool)
    greenhouse[0, 0] = True
    conf = np.full(shape, 90, "uint8")

    monkeypatch.setattr(layers, "for_island", lambda island: (tiny_transform, shape))
    monkeypatch.setattr(copernicus, "on_grid", lambda product, island, **kw: (
        (imd if product == "imd_2024" else conf), tiny_transform, "EPSG:4326"))
    monkeypatch.setattr(crops, "greenhouse_mask", lambda island, **kw: (
        greenhouse, tiny_transform, "EPSG:4326"))
    monkeypatch.setattr(derive, "island_mask", lambda *a, **kw: np.ones(shape, bool))


def test_density_current_rounds_the_bilinear_percentage(monkeypatch, tiny_transform):
    """Issue #33. Bilinear resampling hands the layer fractional percentages, and a
    bare astype("uint8") TRUNCATES them: 37.9 became 37 and 0.9 became 0, so every
    pixel lost half a percent (0.5 %) on average and the published sealed surface was about
    1 % low. Each must round to the nearest whole percent, and the published
    figures must be measured on the rounded layer that a reader downloads."""
    import numpy as np

    from sensisat.raster import weighted_km2

    pattern = np.array([[37.9, 0.9, 0.4],
                        [99.6, 255.0, 12.1]], dtype="float32")   # 255: IMD's "not measured"
    # Tiled to 60,000 pixels (about 5 km2), so the areas show at three decimals.
    imd = np.tile(pattern, (100, 100))
    _fake_density_sources(monkeypatch, tiny_transform, imd)
    built = layers.build("density-current", "Gran Canaria")

    # [0, 0] is a greenhouse parcel, removed from this layer (decision M1.2)
    assert built.data[:2, :3].tolist() == [[0, 1, 0], [100, 0, 12]]
    assert built.data[2:4, 3:6].tolist() == [[38, 1, 0], [100, 0, 12]]
    sealed = built.properties["sealed_km2"]
    assert sealed == round(weighted_km2(built.data / 100.0, tiny_transform), 3), \
        "the published figure must be the one a reader gets by summing the file"
    truncated = np.where(imd > 100, 0, imd).astype("uint8")
    truncated[0, 0] = 0
    assert sealed > round(weighted_km2(truncated / 100.0, tiny_transform), 3)
    with_greenhouses = np.tile(np.array([[38, 1, 0], [100, 0, 12]], "uint8"), (100, 100))
    assert built.properties["sealed_km2_including_greenhouses"] == round(
        weighted_km2(with_greenhouses / 100.0, tiny_transform), 3)


def test_the_density_layers_declare_no_nodata(monkeypatch, tiny_transform):
    """Issue #18. In both density layers 0 is a measurement (0 % sealed, 0 m2 built).
    Declared as nodata, every empty pixel dropped out of the averaged overviews and
    the zoomed-out map drew about twice (2.15x) the real sealing. The confidence companion
    keeps nodata 0: there, 0 means no confidence value at all."""
    import numpy as np

    from sensisat import derive
    from sensisat.datasets import ghsl

    _fake_density_sources(monkeypatch, tiny_transform, np.zeros((2, 3), "float32"))
    current = layers.build("density-current", "Gran Canaria")
    assert current.nodata is None
    assert [c.nodata for c in current.companions] == [0]

    monkeypatch.setattr(ghsl, "load", lambda epoch, bbox: (
        np.zeros((2, 3), "uint16"), tiny_transform, "EPSG:4326"))
    monkeypatch.setattr(derive, "island_mask", lambda *a, **kw: np.ones((2, 3), bool))
    assert layers.build("density-trend", "Gran Canaria").nodata is None

    # Every other layer keeps the default, nodata 0, which MODE overviews depend on:
    # leaving 0 out is what lets a lone building survive zooming out.
    assert inspect.signature(layers.Built).parameters["nodata"].default == 0
    for name, spec in layers.LAYERS.items():
        if name not in ("density-current", "density-trend"):
            assert "nodata" not in inspect.getsource(spec.build), name


def test_the_layers_checked_against_empty_ground_do_not_depend_on_what_they_measure():
    """The build looks for buildings on ground where none may stand. That check used to
    ask for measure "extent", so naming the building layer's measure correctly would
    have switched it off without a word (issue #71)."""
    checked = {n for n, s in layers.LAYERS.items() if s.says_built_or_not and s.commission_risk}
    assert checked == {"buildings-dated", "settlement-era-a", "settlement-era-b"}
    assert layers.LAYERS["buildings-dated"].measure == "surface"
