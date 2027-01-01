"""The list of the source files that is in git, against the code; the script that writes it and compares
it with the files, on invented ones, because those of another computer can rightly be others; and the
sample of the accuracy assessment, which is in git for the same reason."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import time

import pytest

from sensisat import catalog, download, grid
from sensisat.config import ISLAND_BBOX, ROOT
from sensisat.datasets import cadastre, copernicus, crops, ghsl, wsf, wsf_tracker
from sensisat.layers import LAYERS

SCRIPT = "list_downloads.py"
LIST = ROOT / "docs" / "figures" / "data" / "downloads.csv"
SAMPLE = ROOT / "data" / "processed" / "m3_30m"


def _listed(path=LIST) -> list[dict]:
    with path.open() as fh:
        return list(csv.DictReader(fh))


def test_everything_that_the_build_reads_is_listed():
    """Needs no downloads. What moves in the code must be in the list too; the list may hold more."""
    rows = {row["file"]: row for row in _listed()}
    towns = [code for island in json.loads(cadastre.RECORD.read_text()).values() for code in island]
    needed = {f"data/raw/catastro/A.ES.SDGC.BU.{code}.zip" for code in towns}
    needed |= {wsf_tracker.island_path(island).relative_to(ROOT).as_posix() for island in ISLAND_BBOX}
    needed |= {f"data/raw/mapa_cultivos/{key}_shp.zip" for key in crops.SOURCE_FOR.values()}
    needed |= {f"data/raw/ghsl/{ghsl.tile_url(epoch, *tile).split('/')[-1]}" for epoch in ghsl.EPOCHS for tile in ghsl.tiles_for_bbox()}
    needed |= {f"data/raw/hrl/{product['order']}.zip" for product in copernicus.PRODUCTS.values()}
    # The tiles that wsf.evolution_on_grid asks for. One that is missing stops a build.
    needed |= {f"data/raw/wsf_evolution/{wsf.tile_url('wsf_evolution', *tile).split('/')[-1]}"
               for island in ISLAND_BBOX for tile in wsf.tiles_for_bbox(grid.bounds_of(*grid.for_island(island)))}
    needed |= {"data/raw/enp/eennpp.zip", "data/zones/islands.geojson"}
    assert len(towns) > 80 and sorted(needed - set(rows)) == [], "run python scripts/list_downloads.py"

    read = max(row["date"] for name, row in rows.items() if name.startswith("data/raw/catastro/"))
    assert read == LAYERS["buildings-dated"].read, "run python scripts/list_downloads.py --replace catastro"
    roads = re.search(r'ROADS_SHA256 = "(\w+)"', (ROOT / "scripts" / "analysis_29_compare_datasets.py").read_text())[1]
    assert roads in {row["sha256"] for name, row in rows.items() if name.startswith("data/raw/osm/")}


def test_the_list_holds_nothing_of_a_computer_or_an_account():
    rows = _listed()
    assert len(rows) > 100
    for row in rows:
        assert row["file"].startswith(("data/raw/", "data/zones/")), row["file"]
        assert re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) and re.fullmatch(r"\d{4}-\d\d-\d\d", row["date"]), row
        assert re.match(r"(https|s3)://[a-z]", row["address"]) and "@" not in row["address"], row["address"]
        assert all(row.values()), row


@pytest.fixture
def downloads(toy):
    """Two crop maps that the code downloaded, an archive put there by hand, and an outline."""
    for key in ("gc", "lz"):
        crops.fetch_island(key)
    (toy.raw / "hrl" / "1.zip").write_bytes(b"an order")
    (toy.zones / "islands.geojson").write_bytes(b"the coast")
    return toy


def table(toy) -> dict[str, dict]:
    return {row["file"]: row for row in _listed(toy.figures / "data" / "downloads.csv")}


def refused(toy, capsys, *arguments: str) -> str:
    """What the script says when it stops, having written nothing."""
    before = table(toy)
    with pytest.raises(SystemExit) as stop:
        toy.run(SCRIPT, *arguments)
    assert table(toy) == before
    return capsys.readouterr().err + str(stop.value)


def record(toy, change) -> None:
    """Change the record that the package keeps of its downloads."""
    path = toy.raw / "manifest.json"
    entries = json.loads(path.read_text())
    change(entries)
    path.write_text(json.dumps(entries))


CROPS, ORDER, COAST = "data/raw/mapa_cultivos/gc_shp.zip", "data/raw/hrl/1.zip", "data/zones/islands.geojson"


def test_a_file_with_and_without_a_record(downloads):
    assert "4 files added, 0 written again: 4 in" in downloads.run(SCRIPT).said
    crop, order, coast = (table(downloads)[name] for name in (CROPS, ORDER, COAST))
    assert crop["address"].endswith("gobcan_mapa-cultivos_gc_shp.zip") and crop["date_from"] == "the record of the downloads"
    assert crop["same_file_again"].startswith("no:")
    assert (order["bytes"], order["address"], order["date_from"]) == ("8", "https://land.copernicus.eu", "the file on disk")
    assert order["same_file_again"].startswith("not by a program")
    assert "nominatim" in coast["address"] and coast["same_file_again"].startswith("no:")


def test_a_newer_release_beside_the_one_in_use_is_only_mentioned(downloads):
    """docs/pipeline.md asks to save the next release of WSF Tracker as soon as it comes out."""
    downloads.run(SCRIPT)
    beside = downloads.raw / "wsf_tracker" / "World_WSF_2701" / "lanzarote.tif"
    beside.parent.mkdir()
    beside.write_bytes(b"the next one")
    download._record(download.Asset("s3://x/2701#lanzarote", beside, 12, download._sha256(beside), "2027-01-09T10:00:00+0000"))
    name = "data/raw/wsf_tracker/World_WSF_2701/lanzarote.tif"
    said = downloads.run(SCRIPT, "--check").said
    assert "Not in the list yet" in said and name in said
    downloads.run(SCRIPT)
    assert len(table(downloads)) == 5 and table(downloads)[name]["date"] == "2027-01-09"
    assert "Not in the list yet" not in downloads.run(SCRIPT, "--check").said


@pytest.mark.parametrize("day", ["2099-01-01T00:00:00+0000", "2099-01-01"], ids=["a moment", "only a day, as WSF Tracker's"])
def test_a_source_that_moved_to_another_address(downloads, capsys, day):
    """The record keeps the old entry, of the same file, with the content that it had then."""
    downloads.run(SCRIPT)
    (downloads.raw / "mapa_cultivos" / "gc_shp.zip").write_bytes(b"the new edition")
    moved = {"url": "https://elsewhere.org/gc.zip", "path": CROPS, "bytes": 15, "downloaded_at": day,
             "sha256": hashlib.sha256(b"the new edition").hexdigest()}
    # Before the old one in the file, so that it is the date that decides.
    record(downloads, lambda entries: entries.update({**{moved["url"]: moved}, **{k: entries.pop(k) for k in list(entries)}}))
    assert "--replace mapa_cultivos" in refused(downloads, capsys)
    others = {name: row for name, row in table(downloads).items() if name != CROPS}
    downloads.run(SCRIPT, "--replace", "mapa_cultivos")
    now = table(downloads)
    assert (now[CROPS]["address"], now[CROPS]["date"], now[CROPS]["sha256"]) == (moved["url"], "2099-01-01", moved["sha256"])
    assert {name: row for name, row in now.items() if name != CROPS} == others


def test_another_computer_with_the_same_files_on_other_days_and_fewer_of_them(downloads):
    downloads.run(SCRIPT)
    before = table(downloads)
    os.utime(downloads.raw / "hrl" / "1.zip", (0, 0))
    record(downloads, lambda entries: [e.update(downloaded_at="2031-05-05T00:00:00+0000") for e in entries.values()])
    (downloads.raw / "mapa_cultivos" / "lz_shp.zip").unlink()
    said = downloads.run(SCRIPT, "--check").said
    assert "1 of the 4 listed files are not here" in said and "3 listed files are here" in said
    downloads.run(SCRIPT)
    assert table(downloads) == before
    (downloads.raw / "manifest.json").unlink()                       # files copied by hand, without the record
    downloads.run(SCRIPT, "--check")
    downloads.run(SCRIPT)
    assert table(downloads) == before


def test_a_file_placed_by_hand_that_is_gone_stays_listed(downloads):
    downloads.run(SCRIPT)
    before = table(downloads)
    (downloads.raw / "hrl" / "1.zip").unlink()
    (downloads.zones / "islands.geojson").unlink()
    assert "2 of the 4 listed files are not here" in downloads.run(SCRIPT).said
    assert downloads.run(SCRIPT, "--replace", "hrl", "zones") and table(downloads) == before


@pytest.mark.parametrize("folder, name", [("hrl", ORDER), ("mapa_cultivos", CROPS)])
def test_another_content_stops_it_until_somebody_says_which_source(downloads, capsys, folder, name):
    downloads.run(SCRIPT)
    (downloads.raw / folder / name.split("/")[-1]).write_bytes(b"cut short")
    for arguments in ((), ("--check",), ("--replace", "zones")):
        said = refused(downloads, capsys, *arguments)
        assert name in said and f"--replace {folder}" in said
    if folder == "mapa_cultivos":                                    # the package knows what it downloaded
        said = refused(downloads, capsys, "--replace", folder)
        assert "is not the file that the record of the downloads names" in said and "Do not delete it" in said
        assert "Can it be downloaded again? no" in said
    else:
        downloads.run(SCRIPT, "--replace", folder)
        assert table(downloads)[name]["bytes"] == "9"


def arrive(toy, name: str, content: bytes, day: str) -> None:
    """A file that the package downloads on a day, or downloads again."""
    path = toy.raw / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)
    download._record(download.Asset(f"https://x.org/{path.name}", path, len(content), download._sha256(path), f"{day}T10:00:00+0000"))


def test_the_newest_entry_is_found_by_the_time_and_not_by_its_text(toy):
    """The night when the clock goes back: 02:10 in winter time is 40 minutes after 02:30 in summer time."""
    path = toy.raw / "enp" / "a.zip"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"map")
    for where, when in (("new", "2027-10-31T02:10:00+0000"), ("old", "2027-10-31T02:30:00+0100")):
        download._record(download.Asset(f"https://{where}.org/a.zip", path, 3, download._sha256(path), when))
    toy.run(SCRIPT)
    assert table(toy)["data/raw/enp/a.zip"]["address"] == "https://new.org/a.zip"


def test_a_new_edition_writes_only_the_lines_of_what_changed(toy):
    for name in ("a", "b"):
        arrive(toy, f"enp/{name}.zip", b"first", "2026-09-19")
    toy.run(SCRIPT)
    before = table(toy)
    arrive(toy, "enp/a.zip", b"second", "2027-03-01")
    arrive(toy, "enp/b.zip", b"first", "2027-03-01")
    assert "1 written again" in toy.run(SCRIPT, "--replace", "enp").said
    now = table(toy)
    assert now["data/raw/enp/b.zip"] == before["data/raw/enp/b.zip"]
    assert (now["data/raw/enp/a.zip"]["date"], now["data/raw/enp/a.zip"]["bytes"]) == ("2027-03-01", "6")


@pytest.mark.parametrize("second", [b"second", b"first"], ids=["one town changed", "no town changed"])
def test_the_cadastre_has_the_date_of_its_reading(toy, second):
    """The latest day in the record, as catalog.access_dates takes it: here that of a town that did not
    change. A town that is not on this computer keeps its line."""
    for town in ("35001", "35002", "35003"):
        arrive(toy, f"catastro/A.ES.SDGC.BU.{town}.zip", b"first", "2026-09-19")
    toy.run(SCRIPT)
    arrive(toy, "catastro/A.ES.SDGC.BU.35001.zip", second, "2027-03-01")
    arrive(toy, "catastro/A.ES.SDGC.BU.35002.zip", b"first", "2027-03-02")
    (toy.raw / "catastro" / "A.ES.SDGC.BU.35003.zip").unlink()
    toy.run(SCRIPT, "--replace", "catastro")
    dates = [row["date"] for _, row in sorted(table(toy).items())]
    assert dates == ["2027-03-01", "2027-03-02", "2026-09-19"]
    assert max(dates) == catalog.access_dates()["catastro_accessed"]


@pytest.mark.parametrize("folder, name", [("mapa_cultivos", CROPS), ("hrl", ORDER), ("zones", COAST)])
def test_the_advice_works_without_the_record_of_the_downloads(downloads, capsys, folder, name):
    """On a computer where somebody copied the files. A new edition is then dated by the file."""
    downloads.run(SCRIPT)
    before = table(downloads)
    (downloads.raw / "manifest.json").unlink()
    path = downloads.raw.parent.parent / name
    path.write_bytes(b"a new edition")
    noon = time.mktime((2027, 1, 15, 12, 0, 0, 0, 0, -1))                  # in the time zone of this computer
    os.utime(path, (noon, noon))
    assert f"--replace {folder}" in refused(downloads, capsys)
    said = downloads.run(SCRIPT, "--replace", folder).said
    assert "0 files added, 1 written again" in said
    assert "3 listed files are here, with the listed content" in said and f"1 more are here with another content, of what is to be replaced: {folder}" in said
    now = table(downloads)
    assert (now[name]["bytes"], now[name]["date"], now[name]["date_from"]) == ("13", "2027-01-15", "the file on disk")
    assert now[name]["address"] == before[name]["address"]
    assert {n: row for n, row in now.items() if n != name} == {n: row for n, row in before.items() if n != name}
    assert downloads.run(SCRIPT, "--check")


def test_a_source_that_the_script_does_not_know(downloads, capsys):
    downloads.run(SCRIPT)
    new = downloads.raw / "a_new_source" / "map.tif"
    new.parent.mkdir()
    assert "does not know" in downloads.run(SCRIPT, "--check").said
    new.write_bytes(b"new")
    download._record(download.Asset("https://x.org/map.tif", new, 3, download._sha256(new), "2027-01-09T10:00:00+0000"))
    assert "is of a source that is not in SOURCES" in refused(downloads, capsys)


def test_the_sample_holds_the_places_that_were_judged():
    """`m3_score.py` joins the judgements, the places and what the map said by their number."""
    points = json.loads((SAMPLE / "points.json").read_text())["points"]
    claims = json.loads((SAMPLE / "map_claims.json").read_text())["claims"]
    judged = json.loads((ROOT / "docs" / "figures" / "data" / "m3_labels_30m.json").read_text())["labels"]
    place = {p["id"]: (p["lon"], p["lat"]) for p in points}
    assert len(place) == len(points) == len(claims)
    assert {c["id"] for c in claims} == set(place)
    assert {j["id"]: (j["lon"], j["lat"]) for j in judged} == place
