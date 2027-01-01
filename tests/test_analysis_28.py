"""Analysis 28, a new release of WSF Tracker against the old one, and the join of 2015/2016 again.

The settlement layer holds the half-year in which each square of 10 m was first seen: 1 is July
2016, 11 July 2021, 20 January 2026, where the old release ends, and 21 July 2026.
"""

from __future__ import annotations

import shutil

import numpy as np
import pandas as pd
import pytest
import rasterio
import test_documented_numbers as gate  # here, before the toy moves its folders
from affine import Affine
from shapely.ops import unary_union
from toy import make as plan
from toy import more

from sensisat import derive
from sensisat.catalog import mosaic_path
from sensisat.config import ISLAND_BBOX
from sensisat.datasets import wsf

SCRIPT = "analysis_28_tracker_2607.py"
GC = "Gran Canaria"
LAST, NEWEST = plan.Patch(66, 72, 42, 48), plan.Patch(120, 132, 63, 69)      # 36 and 72 squares
YEAR_BEFORE = plan.Patch(75, 78, 42, 48)                                     # 18
JULY_2021 = plan.Patch(177, 189, 144, 156)                                   # 144, under Copernicus' second square


@pytest.fixture
def sources(toy):
    """The satellites' tiles on disk. The southern one of Gran Canaria is made to reach 12 rows further
    north, over the other and over the settlement ACROSS, as the real ones overlap a little."""
    for product in ("wsf_evolution", "wsf2015"):
        for island in ISLAND_BBOX:
            wsf.fetch_tiles(product, ISLAND_BBOX[island], quiet=True)
        folder, size = toy.raw / product, 3 if product == "wsf_evolution" else 1
        north, south = (next(folder.glob(f"*_-16_{lat}.tif")) for lat in (28, 26))
        with rasterio.open(north) as file:
            strip = file.read(1)[-12 // size:]
        with rasterio.open(south) as file:
            data, transform, dtype = np.vstack([strip, file.read(1)]), file.transform, file.dtypes[0]
        with rasterio.open(south, "w", driver="GTiff", height=data.shape[0], width=data.shape[1], count=1, dtype=dtype,
                           crs="EPSG:4326", transform=transform * Affine.translation(0, -len(strip))) as file:
            file.write(data, 1)
        # La Graciosa's village, which the toy's satellites never saw: 36 squares, 9 of them later than 2015.
        harbour = {plan.Patch(45, 51, 60, 66): 2012, plan.Patch(48, 51, 63, 66): 2016} if size == 3 else {
            plan.Patch(45, 51, 60, 66): 255, plan.Patch(45, 48, 60, 66): 1}               # 1 is not "settled" there
        more.paint(next(folder.glob("*_-14_28.tif")), "La Graciosa", harbour)
        more.paint(north, GC, {plan.RAFT: 1990 if size == 3 else 255})                      # at sea
    return toy


@pytest.fixture
def releases(sources):
    """Both releases, and the two layers that say what stands on the land the new one dropped."""
    era_b = sources.processed / "settlement-era-b"
    old = {plan.TOWN: 1, plan.HAMLET: 1, plan.SUBURB: 5, plan.ACROSS: 3, YEAR_BEFORE: 19, LAST: 20, JULY_2021: 11, plan.RAFT: 1}
    new = {plan.TOWN: 1, plan.ACROSS: 12, plan.NEW_TOWN: 20, NEWEST: 21, YEAR_BEFORE: 19, LAST: 20, JULY_2021: 11, plan.RAFT: 2}
    village = {"Lanzarote": {plan.Patch(60, 72, 60, 72): 1}, "La Graciosa": {plan.Patch(45, 51, 60, 66): 1}}
    more.published(era_b / "archipelago.tif", {GC: old, **village})
    more.published(mosaic_path(sources.processed, "settlement-era-b"), {GC: new, **village})
    more.published(mosaic_path(sources.processed, "density-current"), {
        GC: {plan.TOWN: 80, plan.HAMLET: 11, plan.NEW_TOWN: 50, NEWEST: 25, plan.FIELD: 90}})
    # One small pixel of the four is enough: in half of TOWN and in a third of HAMLET.
    small = {plan.Patch(2 * r + 1, 2 * r + 2, 2 * c, 2 * c + 1): 70
             for rows, columns in ((range(42, 51), range(42, 60)), (range(99, 102), range(42, 51)))
             for r in rows for c in columns}
    more.published(mosaic_path(sources.processed, "buildings-dated"), {GC: small}, parts=2)
    return sources


def test_what_the_new_release_changed(releases):
    """Gran Canaria. The old one: TOWN, HAMLET, SUBURB, ACROSS, JULY_2021 and the two late ones, 324 +
    81 + 216 + 144 + 144 + 18 + 36. The new one has HAMLET and SUBURB no more, NEW_TOWN with a date that the old one had
    too, 72 squares with the new date, and ACROSS with another date. The raft is at sea."""
    table = releases.run(SCRIPT).table("wsf_tracker_releases.csv").set_index("island")

    def km2(squares: int):
        return pytest.approx(squares * plan.km2(GC, plan.Patch(90, 91, 0, 1)), abs=6e-4, rel=1e-3)
    assert table.loc[GC].to_dict() == {
        "old_km2": km2(963), "new_km2": km2(954), "dropped_km2": km2(297), "dropped_from_first_map_km2": km2(81),
        "added_to_the_same_dates_km2": km2(216), "newer_half_years_km2": km2(72), "another_date_km2": km2(144),
        "first_map_old_km2": km2(405), "first_map_new_km2": km2(324)}
    assert table.loc["Lanzarote", ["old_km2", "new_km2", "first_map_new_km2"]].tolist() == [km2(144)] * 3
    assert table.loc["archipelago", "old_km2"] == km2(963 + 144 + 36) and table.loc["archipelago", "dropped_km2"] == km2(297)


def test_what_stands_on_the_land_that_was_dropped(releases):
    """Kept: TOWN, 80 % sealed and half of it with a building, ACROSS, JULY_2021, the two late ones, and
    the villages of the other islands, 846 squares in all. Dropped: HAMLET, 11 % sealed and a third with a building,
    and SUBURB with neither."""
    table = releases.run(SCRIPT).table("wsf_tracker_dropped.csv").set_index("land")
    expected = {"kept": (846, 162, 324 * 80), "dropped": (297, 27, 81 * 11), "added": (216, 0, 216 * 50),
                "newer half-years": (72, 0, 72 * 25)}
    assert list(table.index) == list(expected)
    for land, (squares, built, sealed) in expected.items():
        km2, *percent = table.loc[land].tolist()
        assert km2 == pytest.approx(squares * plan.km2(GC, plan.Patch(90, 91, 0, 1)), abs=.0051), land
        assert percent == pytest.approx([100 * built / squares, sealed / squares], abs=.15), land


def test_each_release_beside_the_map_of_another_producer(releases):
    """Up to July 2021 the old release has TOWN, HAMLET, SUBURB, ACROSS and JULY_2021 itself; the new one says
    that ACROSS is of January 2022, so TOWN and JULY_2021 are left. Copernicus has two squares of 300 m, one around TOWN."""
    table = releases.run(SCRIPT).table("wsf_tracker_checks.csv").set_index("release")
    land = more.in_europe(plan.LAND[GC])
    file = next((releases.raw / "hrl" / "110252").rglob("*IBU_S2021*E16N10*.tif"))
    theirs = unary_union([more.stamp(file, place, 300, 1) for place in plan.SEALED]) & land      # as they were
    others = 180 * plan.km2(GC, plan.Patch(90, 91, 0, 1)) * 1e6                 # the two villages, not in theirs
    for release, patches in (("up to January 2026", (plan.TOWN, plan.HAMLET, plan.SUBURB, plan.ACROSS, JULY_2021)),
                             ("World_WSF_2607", (plan.TOWN, JULY_2021))):
        ours = unary_union([more.in_europe(p) for p in patches])
        assert table.loc[release, "agreement_with_copernicus_2021"] == pytest.approx(
            (ours & theirs).area / ((ours | theirs).area + others), abs=.006)
    square = plan.km2(GC, plan.Patch(90, 91, 0, 1))
    assert table["first_seen_in_2025-07_km2"].tolist() == pytest.approx([18 * square] * 2, abs=6e-4)
    assert table["first_seen_in_2026-01_km2"].tolist() == pytest.approx([36 * square, 252 * square], abs=6e-4)


def test_the_next_release_is_compared_before_it_is_built(releases):
    """From our two copies. 2701 is 2607 without HAMLET, 81 squares of July 2016, and with 72 squares of its own
    half-year. It gives the greenhouses that date too, and they are taken out of both."""
    folder = releases.raw / "wsf_tracker"
    shutil.copytree(folder / "World_WSF_2607", folder / "World_WSF_2701")
    with rasterio.open(folder / "World_WSF_2701" / "gran-canaria.tif", "r+") as file:
        data = file.read(1)
        data[plan.HAMLET.cells], data[NEWEST.cells] = 0, 22
        data[plan.GREENHOUSES.cells] = 22
        file.write(data, 1)
    interim = releases.raw.parent / "interim"
    assert f"The tables are in {interim}" in releases.run(SCRIPT, "--releases", "World_WSF_2607", "World_WSF_2701").said
    square = plan.km2(GC, plan.Patch(90, 91, 0, 1))
    row = pd.read_csv(interim / "wsf_tracker_releases_2607_2701.csv").set_index("island").loc[GC]
    assert row["dropped_km2"] == row["dropped_from_first_map_km2"] == pytest.approx(81 * square, abs=6e-4)
    assert row["newer_half_years_km2"] == pytest.approx(72 * square, abs=6e-4)
    # 765 squares of the first map and NEW_TOWN's 216; then 81 fewer and 72 more. Rounded to three
    # decimals the two areas are the same.
    assert row[["old_km2", "new_km2"]].tolist() == pytest.approx([981 * square, 972 * square], abs=6e-4)
    assert row[["first_map_old_km2", "first_map_new_km2"]].tolist() == pytest.approx(
        [765 * square, 684 * square], abs=6e-4)
    assert row["added_to_the_same_dates_km2"] == row["another_date_km2"] == 0
    checks = pd.read_csv(interim / "wsf_tracker_checks_2607_2701.csv")
    assert list(checks["release"]) == ["World_WSF_2607", "World_WSF_2701"]
    assert list(checks.columns[2:]) == ["first_seen_in_2026-01_km2", "first_seen_in_2026-07_km2"]
    # The join is that of the new one, and the evidence of an earlier choice is not touched.
    assert len(list(interim.iterdir())) == 4 and not list((releases.figures / "data").iterdir())
    seam = pd.read_csv(interim / ("seam_" + "2701.csv"))     # in one piece, the gate would find it here
    seam = seam.set_index("island").loc[GC]
    assert seam["trk_e1_nogh"] == pytest.approx((765 - 81) * square, abs=6e-4)


def test_the_tables_of_2607_are_not_written_over_when_the_build_uses_another_release(releases, monkeypatch):
    """docs/pipeline.md cites them, and their names do not say of which release they are."""
    from sensisat.datasets import wsf_tracker
    tables = releases.figures / "data"
    shutil.copytree(gate.DATA_DIR, tables, dirs_exist_ok=True)
    before = {f.name: f.read_bytes() for f in tables.iterdir()}
    assert {"wsf_tracker_releases.csv", "wsf_tracker_dropped.csv", "wsf_tracker_checks.csv"} <= set(before)
    new = "World_WSF_" + "2907"
    shutil.copytree(releases.raw / "wsf_tracker" / "World_WSF_2607", releases.raw / "wsf_tracker" / new)
    monkeypatch.setattr(wsf_tracker, "RELEASE", new)
    with pytest.raises(SystemExit, match=f"The build uses {new}.*nothing was written.*--releases World_WSF_2607 {new}.*--seam"):
        releases.run(SCRIPT)
    assert {f.name: f.read_bytes() for f in tables.iterdir()} == before


def test_the_figure_gate_passes_after_a_comparison_and_after_the_release_is_chosen(releases, monkeypatch):
    """The steps of docs/pipeline.md, then the gate that build.py and publish.py run. With a release that
    no file names, here neither: the gate would take its name in a test for a producer."""
    from sensisat import figures
    from sensisat.datasets import wsf_tracker
    evidence, tables, new = gate.DATA_DIR, releases.figures / "data", "World_WSF_" + "2907"
    shutil.copytree(evidence, tables, dirs_exist_ok=True)
    before = {f.name for f in tables.iterdir()}
    folder = releases.raw / "wsf_tracker"
    shutil.copytree(folder / "World_WSF_2607", folder / new)
    monkeypatch.setattr(gate, "DATA_DIR", tables)
    releases.run(SCRIPT, "--releases", "World_WSF_2607", new)
    monkeypatch.setattr(wsf_tracker, "RELEASE", new)
    releases.run(SCRIPT, "--seam")
    assert {f.name for f in tables.iterdir()} - before == {"seam_" + new[-4:] + ".csv"}
    gate.test_every_data_file_has_a_producer_or_a_manifest_entry()

    assert not gate.code_referring_to("wsf_tracker_dropped_2607_" + new[-4:] + ".csv"), "it must still see an unknown file"
    # The table of a release that is not in use, or that analysis 28 does not write any more, has no producer.
    assert not any(gate.code_referring_to("seam_" + yymm + ".csv") for yymm in ("2701", "2707", "2807"))
    script = tables.parent / "scripts" / SCRIPT
    script.parent.mkdir()
    script.write_text("d.to_csv(OUT / 'join.csv')")
    monkeypatch.setattr(figures, "ROOT", tables.parent)
    assert not gate.code_referring_to("seam_" + new[-4:] + ".csv")


@pytest.mark.parametrize("names, says", [(("World_WSF_2701", "World_WSF_2607"), "older one first"),
                                         (("World_WSF_2607", "World_WSF_2701"), "fetch_wsf_tracker.py --release World_WSF_2701")])
def test_a_comparison_that_cannot_be_made_says_what_is_missing(releases, capsys, names, says):
    with pytest.raises(SystemExit) as stop:
        releases.run(SCRIPT, "--releases", *names)
    assert says in str(stop.value) + capsys.readouterr().err
    assert list((releases.figures / "data").iterdir()) == []


def test_the_join_measured_from_the_tiles_themselves(sources):
    """Evolution and WSF 2015 have 684 squares of 10 m on Gran Canaria, counted once where the tiles
    overlap. Tracker's first map has 1305, and 765 without the greenhouses."""
    run = sources.run(SCRIPT, "--seam")
    table = run.table("seam_2607.csv").set_index("island")
    square = plan.km2(GC, plan.Patch(75, 76, 0, 1))
    assert table.loc[GC].tolist() == pytest.approx([684 * square, 684 * square, 1305 * square, 765 * square, 765 / 684], abs=6e-4)
    assert table.loc["Lanzarote", "net_evo_to_tracker_masked"] == 1
    # On La Graciosa 27 squares had been seen by 2015, 18 are settled in WSF 2015, and Tracker has 36.
    assert table.loc["La Graciosa"].tolist() == pytest.approx(
        [27 * square, 18 * square, 36 * square, 36 * square, 36 / 27], abs=6e-4)
    assert not (sources.figures / "data" / "wsf_tracker_releases.csv").exists()


def test_the_published_record_and_the_second_measurement_agree(sources):
    """`derive.seam_record` reads the same sources in another way (scripts/verify_m2.py compares them)."""
    table = sources.run(SCRIPT, "--seam").table("seam_2607.csv").set_index("island")
    record = pd.DataFrame([derive.seam_record(island) for island in ISLAND_BBOX]).set_index("island")
    columns = ["evo30", "wsf15", "trk_e1", "trk_e1_nogh"]
    assert (table[columns] - record[columns]).abs().max(axis=None) < .0056      # one has 3 decimals, the other 2


def test_without_a_tile_nothing_is_written(sources):
    """Its land would count as empty, and the record would be replaced with less."""
    next((sources.raw / "wsf2015").glob("*_-16_28.tif")).unlink()
    with pytest.raises(SystemExit, match="wsf2015 has no tile for a part of Gran Canaria, near 28.0"):
        sources.run(SCRIPT, "--seam")
    assert list((sources.figures / "data").iterdir()) == []


def test_four_small_pixels_make_one_square_of_the_shared_grid(releases):
    script = more.load(SCRIPT)
    fine, at = script.part(mosaic_path(releases.processed, "buildings-dated"), GC, parts=2)
    _, to = script.part(mosaic_path(releases.processed, "density-current"), GC)
    assert at.almost_equals(to, 1e-9)
    assert fine[plan.TOWN.cells].sum() == 162 and fine.sum() == 162 + 27


@pytest.mark.parametrize(("rows", "columns"), [(0, 0), (2, 1), (-1, -2), (3, -1)])
def test_a_picture_is_moved_by_whole_pixels(rows, columns):
    """Onto a window that begins so many rows further south and columns further east."""
    on = more.load(SCRIPT).on
    data, at = np.arange(1, 31).reshape(5, 6), Affine(.5, 0, 10, 0, -.5, 40)
    out = on(data, at, at * Affine.translation(columns, rows), (4, 5))
    for r in range(4):
        for c in range(5):
            inside = 0 <= r + rows < 5 and 0 <= c + columns < 6
            assert out[r, c] == (data[r + rows, c + columns] if inside else 0)
