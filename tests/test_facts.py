"""The yearly area figures in `sensisat/facts.py`.

An island's `extent_by_year` is a running total (km² built by each year) that stops at
its last recorded construction, and the islands stop in different years. These tests
are about what the total is after that point (issue #44).
"""

from __future__ import annotations

import csv
import json
import sys

import pytest

from sensisat import facts, layers
from sensisat.catalog import mosaic_path
from sensisat.config import FIGURES, PROCESSED, ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from publish import archipelago_stats  # noqa: E402

CADASTRE = json.loads((PROCESSED / "statistics" / "layers.json").read_text())["buildings-dated"]


def _layer(**series) -> dict:
    return {"layer": {name: {"properties": {"extent_by_year": s}} for name, s in series.items()}}


@pytest.mark.parametrize("year, a, b, both", [
    (1999, 0.0, 0.0, 0.0),        # before either series starts
    (2000, 1.0, 0.0, 1.0),        # b has not started
    (2001, 2.0, 5.0, 7.0),
    (2002, 2.0, 6.0, 8.0),        # a has ended: its 2 km2 are still standing
])
def test_an_island_keeps_its_last_total_after_its_series_ends(monkeypatch, year, a, b, both):
    published = _layer(a={"2000": 1.0, "2001": 2.0}, b={"2001": 5.0, "2002": 6.0})
    monkeypatch.setattr(facts, "stats", lambda: published)
    assert facts.area_by("layer", year, "a") == a
    assert facts.area_by("layer", year, "b") == b
    assert facts.area_by("layer", year) == both


@pytest.mark.parametrize("island", [None, "a", "b"])
def test_a_year_after_the_whole_layer_ends_is_an_error(monkeypatch, island):
    """Nothing was measured there, for either island, so no total can be stated."""
    published = _layer(a={"2000": 1.0, "2001": 2.0}, b={"2001": 5.0, "2002": 6.0})
    monkeypatch.setattr(facts, "stats", lambda: published)
    with pytest.raises(ValueError, match="layer ends in 2002: it cannot say what was built by 2003"):
        facts.area_by("layer", 2003, island)


def test_the_satellite_era_is_not_carried_past_the_product_that_dates_it():
    """Its years end in 2015 with the satellite product. Carried forward, 2020 read as
    a believable area on the far side of the 2015/2016 change of method."""
    assert facts.area_by("settlement-era-a", 2015) > 0
    with pytest.raises(ValueError, match="ends in 2015"):
        facts.area_by("settlement-era-a", 2016)


def test_the_newest_year_holds_everything_the_register_dates():
    """By the last year every dated building is standing, so the archipelago total must
    equal the islands' "dated by the source" areas, which the build measures separately
    from the yearly series."""
    dated = sum(v["properties"]["dated by the source"] for v in CADASTRE.values())
    assert facts.area_by("buildings-dated", facts.last_year()) == pytest.approx(dated, abs=1e-3)
    # The case is a real one: some islands' series do end before the newest year.
    assert any(str(facts.last_year()) not in v["properties"]["extent_by_year"]
               for v in CADASTRE.values())


def test_the_documents_and_the_viewer_agree_on_every_year():
    """`facts.area_by` feeds the documents and `publish.archipelago_stats` feeds the
    viewer. `publish` rounds to six decimals, hence the tolerance."""
    viewer = archipelago_stats({i: {"stats": v["properties"]} for i, v in CADASTRE.items()})
    years = range(1900, facts.last_year() + 1)
    assert [facts.area_by("buildings-dated", y) for y in years] == pytest.approx(
        [viewer["extent_by_year"][str(y)] for y in years], abs=1e-6)


def test_an_island_whose_series_ended_does_not_count_as_demolished(monkeypatch):
    """`crash_pct` compares ground added per year in 2012-2019 with 2000-2007. Here `a`
    adds 1 km² every year, so the answer is 100 %. `b` adds nothing and its series ends
    in 2005; reading its missing 2006 as 0 would subtract its whole 10 km²."""
    published = _layer(a={str(y): float(y - 1998) for y in range(1999, 2020)},
                       b={str(y): 10.0 for y in range(1999, 2006)})
    monkeypatch.setattr(facts, "stats", lambda: published)
    assert facts.crash_pct("layer") == 100.0


def test_the_catalogue_states_the_same_crash_figure_as_the_documents(monkeypatch):
    """The STAC description of `density-trend` quotes it too. It had its own copy of the
    sum, which on these uneven series still gave -400 after `facts` was corrected."""
    from sensisat import layers
    from sensisat.catalog import _description_values

    uneven = {"buildings-dated": _layer(a={str(y): float(y - 1998) for y in range(1999, 2020)},
                                        b={str(y): 10.0 for y in range(1999, 2006)})["layer"]}
    monkeypatch.setattr(facts, "stats", lambda: uneven)
    stated = _description_values(layers.LAYERS["density-trend"], {}, uneven)["crash_pct"]
    assert stated == "100" == f"{facts.crash_pct():.0f}"


def test_a_series_that_ends_before_the_crash_years_gives_no_crash_figure():
    """`settlement-era-a` ends in 2015: 2016 to 2019 would read as nothing built."""
    with pytest.raises(ValueError, match="no yearly series covering"):
        facts.crash_pct("settlement-era-a")


def test_a_layer_without_a_yearly_series_is_an_error_not_zero():
    with pytest.raises(ValueError, match="extent_by_year"):
        facts.area_by("density-trend", 2020)


# --- "Get the data": what a pixel's value means -------------------------------

def test_every_layer_says_what_its_pixels_mean():
    """A layer added to LAYERS without a sentence would leave its row out of the page."""
    from sensisat.layers import LAYERS
    for layer in LAYERS:
        assert facts.pixel_meaning(layer).endswith("."), layer
    with pytest.raises(KeyError):
        facts.pixel_meaning("no-such-layer")


def test_the_stated_offset_decodes_to_the_stated_years():
    """Follow the sentence as a reader would, against the encoder itself."""
    import re

    from sensisat import encoding as enc
    for layer in ("buildings-dated", "settlement-era-a"):
        text = facts.pixel_meaning(layer)
        lo, hi = map(int, re.search(r"(\d+) to (\d+) =", text).groups())
        offset = int(re.search(r"add (\d+)", text).group(1))
        first, last = (int(re.search(rf"\b{v} is (\d{{4}})", text).group(1)) for v in (lo, hi))
        assert (lo + offset, hi + offset) == (first, last)
        assert [int(enc.encode_year(y)) for y in (first, last)] == [lo, hi]
        assert f"{enc.UNDATED} = " in text


def test_each_sentence_states_the_codes_its_source_defines():
    """Every code, date, unit and size a reader would act on, read back out of the
    sentence and compared with the module that defines it, not with the statistics the
    sentence was built from. Swapping two codes or two periods must fail here."""
    import re

    from sensisat import encoding as enc
    from sensisat import layers
    from sensisat.datasets import copernicus, ghsl
    from sensisat.datasets.wsf_tracker import N_EPOCHS, epoch_to_label
    said = {layer: facts.pixel_meaning(layer) for layer in layers.LAYERS}

    for layer, text in said.items():
        size = re.search(r"(?:Pixel|Cell) size: about (\d+) m\.$", text)
        assert int(size.group(1)) == layers.LAYERS[layer].resolution_m, layer

    flag = re.search(r"whether the year is known: (\d) = yes, (\d) = no, (\d) = no [\w ]+\.", said["settlement-era-a"])
    assert tuple(map(int, flag.groups())) == (enc.P_DATED, enc.P_UNDATED, enc.P_NOT_BUILT)
    assert [layer for layer, text in said.items() if "second band" in text] == ["settlement-era-a"]
    for layer in ("buildings-dated", "settlement-era-a"):
        assert said[layer].startswith(f"{enc.NOT_BUILT} = no ")

    epochs = dict(re.findall(r"\b(\d+)(?: is|, which is) (\d{4}-\d\d)", said["settlement-era-b"]))
    assert epochs == {str(e): epoch_to_label(e) for e in (1, 2, N_EPOCHS)}

    assert said["covered-agriculture"].startswith("1 = greenhouse parcel. 0 = anything else.")
    assert said["density-current"].startswith("0 to 100 = the percentage of the pixel that is sealed")

    trend = said["density-trend"]
    assert trend.startswith("Square metres of built surface")
    n, first, step, band, last = map(int, re.search(
        r"(\d+) bands, .* band 1 is (\d+), then every (\d+) years to band (\d+), (\d+)\.", trend).groups())
    assert list(range(first, last + 1, step)) == layers.TREND_EPOCHS and n == band == len(layers.TREND_EPOCHS)
    observed = re.search(r"Only (.+) were observed", trend).group(1)
    assert set(map(int, re.findall(r"\d+", observed))) == ghsl.OBSERVED_EPOCHS

    loss = said["loss-events"]
    assert re.findall(r"band (\d) covers (\d{4}-\d{4})", loss) == [
        (str(i), label) for i, (_, label) in enumerate(layers.LOSS_PERIODS, 1)]
    codes = re.findall(r"(\d+) = ([^,.]+)", loss)
    assert {int(c): name for c, name in codes} == copernicus.CHANGE_CLASSES


def test_the_spanish_sentences_state_the_same_codes():
    """The Spanish page's sentences are written apart, so a code or a year could be right in
    one and wrong in the other. Every number must be the same, in the same order, and every
    class of the change layer must have its own name."""
    from sensisat import layers, translation
    from sensisat.datasets import copernicus
    for layer in layers.LAYERS:
        english, spanish = facts.pixel_meaning(layer), facts.pixel_meaning(layer, language="es")
        assert translation._figures(spanish, spanish=True) == translation._figures(english, spanish=False), layer
        assert not translation._ENGLISH & set(translation._words(spanish)), layer
    names = facts.CHANGE_CLASSES_ES
    assert set(names) == set(copernicus.CHANGE_CLASSES.values()) and len(set(names.values())) == len(names)
    loss = facts.pixel_meaning("loss-events", language="es")
    assert all(f"{code} = {names[name]}" in loss for code, name in copernicus.CHANGE_CLASSES.items())
    assert facts.data_version("es").split(" ")[-1] == facts.data_version().split(" ")[-1]


@pytest.mark.needs_rasters
def test_the_stated_codes_are_the_ones_in_the_files():
    """The sentences come from constants and statistics; this reads the files people
    download. Every value found must be one the page explains, and the ends of each
    stated range must occur."""
    import re

    import numpy as np
    import rasterio
    from rasterio.windows import Window

    from sensisat.config import PROCESSED
    from sensisat.datasets.wsf_tracker import N_EPOCHS
    stated = {
        "buildings-dated": {0, *range(1, facts.last_year() - 1899 + 1), 255},
        "settlement-era-a": {0, *range(86, 117), 255},
        "settlement-era-b": set(range(N_EPOCHS + 1)),
        "covered-agriculture": {0, 1},
        "density-current": set(range(101)),
        "loss-events": {0, 1, 2, 10, 11, 12},
    }
    for layer, expected in stated.items():
        # The change layer holds the same codes in each band, one band a period. A second
        # band elsewhere says something else, and is checked at the end.
        with rasterio.open(mosaic_path(PROCESSED, layer), NUM_THREADS="ALL_CPUS") as src:
            for band in src.indexes if layer == "loss-events" else (1,):
                # A billion pixels a band: read in strips, so that memory stays small.
                counts = np.zeros(256, dtype=np.int64)
                for top in range(0, src.height, 1024):
                    strip = src.read(band, window=Window(0, top, src.width, min(1024, src.height - top)))
                    built = strip[strip > 0]        # most of the file is sea: only count it
                    counts += np.bincount(built, minlength=256)
                    counts[0] += strip.size - built.size
                found, where = set(np.flatnonzero(counts).tolist()), f"{layer} band {band}"
                assert found <= expected, f"{where}: the page does not explain {sorted(found - expected)}"
                assert {min(expected), max(expected)} <= found, where
    # What the bands hold is written in each file, by the build.
    said = {}
    for layer in stated.keys() | {"density-trend"}:
        with rasterio.open(mosaic_path(PROCESSED, layer)) as src:
            said[layer] = src.descriptions
    assert said["density-trend"][0].startswith("built surface m2 per cell, 1975 ")
    assert [re.search(r"\d{4} \((.+)\)", d).group(1) == "observed" for d in said["density-trend"]] == [
        str(y) in "1975 1990 2000" for y in range(1975, 2021, 5)]
    assert said["loss-events"] == ("built-up change 2018-2021", "built-up change 2021-2024")
    assert "1 = greenhouse parcel" in said["covered-agriculture"][0]
    # Only one of the two year layers has a second band, and it repeats the first: checked
    # over the part of the file that holds Tenerife.
    assert len(said["buildings-dated"]) == 1
    with rasterio.open(PROCESSED / "settlement-era-a" / "tenerife.tif") as src:
        year, known = src.read()
    assert (known == np.where(year == 0, 0, np.where(year == 255, 2, 1))).all()


@pytest.mark.needs_rasters
def test_the_layers_named_as_marking_no_data_are_the_ones_that_do():
    """The page tells readers which files hide their empty pixels from a program that
    honours "no data", and to fill them before a share. A wrong list is a wrong share."""
    import re

    import rasterio

    from sensisat.layers import LAYERS

    js, page = ((ROOT / "viewer" / n).read_text() for n in ("text.en.js", "about-the-data.html"))
    menu = dict(re.findall(r"^    '([a-z0-9-]+)': \{\n(?:      \.\.\.\w+,\n)?      title: '([^']+)'", js, re.M))
    assert set(menu) == set(LAYERS), "the titles are no longer found in viewer/text.en.js"
    named = re.search(r'id="nodata-layers">(.*?)</span>', page, re.S).group(1)
    named = [" ".join(n.split()) for n in named.split(";")]
    marked = []
    for layer, title in menu.items():
        with rasterio.open(mosaic_path(PROCESSED, layer)) as src:
            assert src.nodata in (None, 0), layer
            if src.nodata == 0:
                marked.append(title)
    assert sorted(named) == sorted(marked)


def test_the_zoomed_out_copies_are_refused_when_the_layer_has_changed(monkeypatch):
    """The page sets them beside the layer's area, which is generated."""
    for place in ("all islands", "Gran Canaria", "El Hierro"):
        areas = [facts.zoomed_out(n, place)[0] for n in (1, 2, 4, 8, 16, 32)]
        assert areas == sorted(areas) and areas[-1] > 10 * areas[0]
        assert facts.zoomed_out(1, place)[1] == 1.0
    before = facts.zoomed_out(8, "Gran Canaria")
    with (FIGURES / "data" / "zoomed_out_copies.csv").open() as f:
        row = next((float(r["km2"]), float(r["times_the_real_area"])) for r in csv.DictReader(f)
                   if (r["place"], r["times_smaller"]) == ("Gran Canaria", "8"))
    changed = json.loads(json.dumps(facts.stats()))
    changed["settlement-era-b"]["El Hierro"]["headline_km2"] += 0.01
    monkeypatch.setattr(facts, "stats", lambda: changed)
    assert facts.zoomed_out(8, "Gran Canaria") == before == row
    for place in ("all islands", "El Hierro"):
        with pytest.raises(ValueError, match="run scripts/analysis_26_zoomed_out_copies.py"):
            facts.zoomed_out(8, place)


def test_the_small_counts_of_the_accuracy_check_come_from_its_file():
    """Table 5's row is 57 + 21 + 3 = 81 squares, and an unknown pair is an error, not 0."""
    new = "new_2015_2024"
    parts = [facts.judged_squares(new, new, answer) for answer in (new, "built_before_2015", "not_built")]
    assert parts == [57, 21, 3] and sum(parts) == 81
    assert facts.judged_squares("not_built", "built_before_2015") == 6
    with pytest.raises(KeyError):
        facts.judged_squares("not_built", "no_such_class")


def test_the_judged_squares_are_added_up_from_the_file(tmp_path, monkeypatch):
    """Counts that are not the published ones, so that a remembered number cannot pass; and
    the second reading, which judged some squares again, stays out of the sum."""
    from sensisat import config
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "m3_rescore_counts.csv").write_text(
        "reading,old,new,photographs,squares\n"
        "first,a,b,a,10\n" "first,a,b,b,4\n" "first,a,a,a,100\n" "second,a,b,b,1000\n")
    monkeypatch.setattr(config, "FIGURES", tmp_path)
    assert facts.judged_squares("a", "b") == 14
    assert facts.judged_squares("a", "b", "b") == 4


def test_greenhouses_are_the_whole_difference_between_the_tracker_and_our_layer():
    """The page says so under Table 2: the layer has less than the table's row for WSF Tracker
    "because we take out" the greenhouses. With a typed row that stayed true only until the
    layer moved to another release of the dataset (issue #58), and nothing could notice."""
    import re

    from sensisat.config import ROOT
    from sensisat.facts import km2

    row, layer = facts.tracker_with_greenhouses(), facts.area("settlement-era-b")
    removed = facts.prop_sum("settlement-era-b", "greenhouse_removed_km2")
    assert abs(row - layer - removed) < 1e-9
    # Printed with one decimal each, the three can still differ by a tenth to a reader who adds.
    assert abs(float(km2(row, 1)) - float(km2(layer, 1)) - float(km2(removed, 1))) < 0.11
    for page, until in (("about-the-data.html", facts.tracker_until()),
                        ("es/about-the-data.html", facts.tracker_until("es"))):
        text = (ROOT / "viewer" / page).read_text()
        found = re.search(r'WSF Tracker \(sat[^\n]*(?:\n(?!\s*<tr)[^\n]*)*', text).group(0)
        assert "f.tracker_with_greenhouses()" in found and "f.tracker_until(" in found, page
        assert until in found, f"{page} does not say {until}: run scripts/sync_docs.py"
    assert f"| {km2(row, 1)} |" in (ROOT / "README.md").read_text()


def test_the_newest_map_has_its_month_in_both_languages(monkeypatch):
    for label, english, spanish in (("2026-01", "January 2026", "enero de 2026"), ("2026-07", "July 2026", "julio de 2026")):
        monkeypatch.setattr(facts, "_epoch_labels", lambda label=label: {1: "2016-07", 2: label})
        assert (facts.tracker_until(), facts.tracker_until("es")) == (english, spanish)


def test_the_area_lost_is_that_of_the_period_asked_for(monkeypatch):
    """The page's sentence is about 2021 to 2024. The other period, or both, has another number."""
    island = lambda a, b: {"properties": {"change_km2": {                                  # noqa: E731
        "2018-2021": {"new_cover_km2": 9.0, "loss_of_cover_km2": a},
        "2021-2024": {"new_cover_km2": 9.0, "loss_of_cover_km2": b}}}}
    monkeypatch.setattr(facts, "stats", lambda: {"loss-events": {"La Palma": island(0.5, 0.06), "Tenerife": island(0.25, 0.03)}})
    assert abs(facts.lost_cover() - 0.09) < 1e-9
    assert abs(facts.lost_cover("2018-2021") - 0.75) < 1e-9


@pytest.mark.parametrize("name, says", [("STATS", "it is in git: restore it"), ("SIZES", "--catalog-only")])
def test_a_missing_file_of_figures_says_how_to_get_it_back(tmp_path, monkeypatch, name, says):
    monkeypatch.setattr(facts, name, tmp_path / "gone.json")
    facts.reload()
    try:
        with pytest.raises(FileNotFoundError, match=says):
            facts.stats() if name == "STATS" else facts.sizes()
    finally:
        facts.reload()


def test_a_layer_nobody_wrote_a_sentence_for_is_an_error_in_both_languages(monkeypatch):
    roads = {**facts.stats(), "roads": facts.stats()["loss-events"]}
    monkeypatch.setattr(facts, "stats", lambda: roads)
    monkeypatch.setitem(layers.LAYERS, "roads", layers.LAYERS["loss-events"])
    for language in ("en", "es"):
        with pytest.raises(ValueError, match="no pixel meaning written .*'roads'"):
            facts.pixel_meaning("roads", language)


def test_a_sentence_about_even_steps_needs_even_steps(monkeypatch):
    """"Then every 5 years" would be wrong of 1975, 1980 and 1990."""
    published = json.loads(json.dumps(facts.stats()))
    for island in published["density-trend"].values():
        island["properties"]["epochs"].remove(1985)
    monkeypatch.setattr(facts, "stats", lambda: published)
    for language in ("en", "es"):
        with pytest.raises(ValueError, match="not evenly spaced"):
            facts.pixel_meaning("density-trend", language)


def test_the_factor_of_an_island_is_the_one_in_the_record(monkeypatch):
    monkeypatch.setattr(facts, "seam", lambda: [{"island": "a", "resolution_factor": 2.0},
                                                {"island": "b", "resolution_factor": 3.0}])
    assert facts.seam_factor("b", "resolution_factor") == 3.0
