"""The list of the source files that is in git, against the files and against the code; and the
sample of the accuracy assessment, which is in git for the same reason."""

from __future__ import annotations

import csv
import json
import os
import re

import pytest
from conftest import NO_MANIFEST
from toy import more

from sensisat import download
from sensisat.config import ROOT
from sensisat.datasets import crops, wsf_tracker
from sensisat.layers import LAYERS

SCRIPT = "list_downloads.py"
LIST = ROOT / "docs" / "figures" / "data" / "downloads.csv"
SAMPLE = ROOT / "data" / "processed" / "m3_30m"


def _listed(path=LIST) -> list[dict]:
    with path.open() as fh:
        return list(csv.DictReader(fh))


def test_the_list_says_what_was_downloaded(monkeypatch, capsys):
    if not download.MANIFEST.exists():
        pytest.skip(NO_MANIFEST)
    monkeypatch.setattr("sys.argv", [SCRIPT, "--check"])
    assert more.load(SCRIPT).main() == 0, capsys.readouterr().out


def test_the_list_agrees_with_the_code():
    """Where there are no downloads: a source that moved in the code has moved in the list too."""
    by_folder: dict[str, list[dict]] = {}
    for row in _listed():
        by_folder.setdefault(row["file"].split("/")[2], []).append(row)
    assert {r["date"] for r in by_folder["catastro"]} == {LAYERS["buildings-dated"].read}
    assert {r["file"] for r in by_folder["wsf_tracker"]} == {
        wsf_tracker.island_path(island).relative_to(ROOT).as_posix() for island in wsf_tracker.VALUES_SHA256}
    roads = re.search(r'ROADS_SHA256 = "(\w+)"', (ROOT / "scripts" / "analysis_29_compare_datasets.py").read_text())[1]
    assert [r["sha256"] for r in by_folder["osm"]] == [roads]
    assert {f"data/raw/mapa_cultivos/{key}_shp.zip" for key in crops.SOURCE_FOR.values()} <= {
        r["file"] for r in by_folder["mapa_cultivos"]}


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


def test_a_file_with_and_without_a_record(downloads):
    said = downloads.run(SCRIPT).said
    rows = {r["file"]: r for r in _listed(downloads.figures / "data" / "downloads.csv")}
    assert f"{len(rows)} files of 3 sources" in said
    crop, order, coast = (rows[f] for f in ("data/raw/mapa_cultivos/gc_shp.zip", "data/raw/hrl/1.zip",
                                            "data/zones/islands.geojson"))
    assert crop["address"].endswith("gobcan_mapa-cultivos_gc_shp.zip") and crop["date_from"] == "the record of the downloads"
    assert crop["same_file_again"].startswith("no:")
    assert (order["bytes"], order["address"], order["date_from"]) == ("8", "https://land.copernicus.eu", "the file on disk")
    assert order["same_file_again"].startswith("not by a program")
    assert "nominatim" in coast["address"] and coast["same_file_again"].startswith("no:")


def test_a_copy_to_another_disk_changes_nothing_and_a_new_file_does(downloads, capsys):
    downloads.run(SCRIPT)
    order = downloads.raw / "hrl" / "1.zip"
    os.utime(order, (0, 0))                                      # the same file with another date
    assert "the list of downloads is current: 4 files" in downloads.run(SCRIPT, "--check").said
    order.write_bytes(b"another order")
    with pytest.raises(SystemExit):
        downloads.run(SCRIPT, "--check")
    said = capsys.readouterr().err
    assert "STALE" in said and "- " in said and ",13," in said.split("+ ", 1)[1]


@pytest.mark.parametrize("spoil, says", [
    (lambda raw: (raw / "mapa_cultivos" / "gc_shp.zip").write_bytes(b"cut short"), "is not the file that the record"),
    (lambda raw: (raw / "mapa_cultivos" / "gc_shp.zip").unlink(), "not on disk"),
    (lambda raw: (raw / "a_new_source").mkdir(), "a source that is not in SOURCES: a_new_source"),
    (lambda raw: (raw / "manifest.json").unlink(), "no downloads here"),
])
def test_it_stops_when_it_cannot_say_what_a_file_is(downloads, spoil, says):
    downloads.run(SCRIPT)
    written = downloads.figures / "data" / "downloads.csv"
    before = written.read_text()
    spoil(downloads.raw)
    with pytest.raises(SystemExit, match=says):
        downloads.run(SCRIPT)
    assert written.read_text() == before


def test_the_sample_holds_the_places_that_were_judged():
    """`m3_score.py` joins the judgements, the places and what the map said by their number."""
    points = json.loads((SAMPLE / "points.json").read_text())["points"]
    claims = json.loads((SAMPLE / "map_claims.json").read_text())["claims"]
    judged = json.loads((ROOT / "docs" / "figures" / "data" / "m3_labels_30m.json").read_text())["labels"]
    place = {p["id"]: (p["lon"], p["lat"]) for p in points}
    assert len(place) == len(points) == len(claims)
    assert {c["id"] for c in claims} == set(place)
    assert {j["id"]: (j["lon"], j["lat"]) for j in judged} == place
