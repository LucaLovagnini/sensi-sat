"""The name of the data that a paper cites, and what it promises (issue #74).

The name changes when the data does; what it names stays online; and the release before can be
put back. Nothing here is sent anywhere: the server is a dictionary, filled by a stand-in for
the one function of `upload_r2.py` that uploads.
"""

from __future__ import annotations

import itertools
import json
import posixpath
import re
import shutil
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pystac
import pytest

from sensisat import catalog, data_version, layers
from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import publish  # noqa: E402
import upload_r2  # noqa: E402

TODAY = date.today().isoformat()


def test_the_data_is_the_version_it_is_named_after():
    """In a clone without the map files, the statistics and the names of the files."""
    assert data_version.problems() == [], (
        "the data changed and kept its name. Run `python scripts/build.py --catalog-only` where the "
        "map files are, and commit statistics/version.json with the documents it changes")
    assert data_version.NAME.fullmatch(data_version.name())


@pytest.fixture
def processed(tmp_path):
    """data/processed with one line of text for each file, named 2000-01-02."""
    folder = tmp_path / "processed"
    for name in [*data_version.contents(), "catalog.json"]:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(name)
    assert data_version.renew(folder, "2000-01-02")
    return folder


def test_a_name_lasts_as_long_as_the_data(processed):
    assert not data_version.renew(processed)
    (processed / "catalog.json").write_text("the same data in other words")
    assert not data_version.renew(processed) and data_version.name(processed) == "2000-01-02"


@pytest.mark.parametrize("changed", data_version.contents())
def test_every_published_map_and_statistic_has_a_part_in_the_name(processed, changed):
    (processed / changed).write_text("other data")
    assert data_version.problems(processed) == [f"{changed} has changed"]
    assert data_version.renew(processed) and data_version.name(processed) == TODAY
    assert data_version.problems(processed) == []


def test_a_map_file_under_a_new_name_is_seen_without_the_file(processed, monkeypatch):
    """GitHub has no map files, and a changed one always takes a new name."""
    old = layers.LAYERS["density-trend"]
    monkeypatch.setitem(data_version.LAYERS, "density-trend", replace(old, mosaic_name="new"))
    assert data_version.problems(processed) == [
        "density-trend/new.tif is not in statistics/version.json",
        f"density-trend/{old.mosaic_name}.tif is in statistics/version.json and is not published"]


def test_a_second_version_of_one_day_is_named_by_hand(processed):
    assert data_version.renew(processed, "2000-01-02.2") and data_version.name(processed) == "2000-01-02.2"
    assert not data_version.renew(processed)
    with pytest.raises(ValueError, match="not a day"):
        data_version.renew(processed, "v2")


def test_the_release_is_refused_when_the_data_is_not_what_its_name_says(tmp_path, monkeypatch, capsys):
    from test_publish import _publish_as_far_as_the_tests

    def suite():
        pytest.fail("it went on to the tests")
    why = ["statistics/seam.json has changed"]
    assert _publish_as_far_as_the_tests(tmp_path, monkeypatch, suite, unnamed=why) == 3
    out = capsys.readouterr().out
    assert "statistics/seam.json has changed" in out and "build.py --catalog-only" in out


def test_a_build_names_the_data_and_says_the_name_in_the_catalogue(processed, monkeypatch):
    """Once more only if the name is new: the catalogue is written before the name is known."""
    import build
    said = []
    monkeypatch.setattr(build, "PROCESSED", processed)
    monkeypatch.setattr(build, "STATS_DIR", processed / "statistics")
    monkeypatch.setattr(build, "write_catalog", lambda stats: said.append((stats, data_version.name(processed))))
    monkeypatch.setattr(build, "write_sizes", lambda: said.append("sizes"))
    assert build.finish([]) == 0 and said == ["sizes"]
    (processed / "statistics" / "layers.json").write_text('{"other": "numbers"}')
    assert build.finish([]) == 0
    assert build.finish([], "2000-01-02.2") == 0
    assert said[1:] == [({"other": "numbers"}, TODAY), "sizes", ({"other": "numbers"}, "2000-01-02.2"), "sizes"]


def test_the_page_the_citation_file_and_the_catalogue_say_the_name():
    name = data_version.name()
    spec = layers.LAYERS["covered-agriculture"]
    root = catalog.build_catalog([catalog.collection_for(spec, [_item(spec)])])
    assert root.to_dict()["version"] == name
    assert next(root.get_children()).to_dict()["version"] == name
    for page, words in (("about-the-data.html", "data version"), ("es/about-the-data.html", "versión de los datos:")):
        text = (ROOT / "viewer" / page).read_text()
        assert f"{words} {name}" in text and f"https://data.sensisat.org/versions/{name}/catalog.json" in text
    citation = (ROOT / "CITATION.cff").read_text()
    assert re.findall(r'^version: "(.*)"$', citation, re.M) == [name]


def _item(spec, raster: str = "/nowhere.tif"):
    item = pystac.Item(f"{spec.name}-tenerife", None, [-18, 27, -13, 29], None, {},
                       start_datetime=catalog._dt("2020-01-01"), end_datetime=catalog._dt("2020-01-01"))
    item.add_asset("data", pystac.Asset(raster))
    return item


# ---------------------------------------------------------------------------
# What is online: this release, every version before it, and the way back
# ---------------------------------------------------------------------------

LAYER = "covered-agriculture"


@pytest.fixture
def server(tmp_path, monkeypatch):
    """R2 as {key: contents}, and a way to make a release that has reached dist/."""
    online: dict[str, bytes] = {}
    monkeypatch.setattr(upload_r2, "DATA", tmp_path / "dist" / "data")
    monkeypatch.setattr(upload_r2, "MANIFEST", tmp_path / "manifest.json")
    monkeypatch.setattr(upload_r2, "RELEASES", tmp_path / "releases")
    monkeypatch.setattr(sys, "argv", ["upload_r2.py", "--allow-index"])
    moments = itertools.count(1)
    monkeypatch.setattr(upload_r2, "_moment", lambda: f"2000-01-01-{next(moments):06d}")

    def put(path, bucket, prefix=""):
        key = path.relative_to(upload_r2.DATA).as_posix()
        if key in server.broken:
            return path, False, "the connection was lost"
        online[key] = path.read_bytes()
        server.sent.append(key)
        return path, True, ""
    monkeypatch.setattr(upload_r2, "put", put)

    def release(version: str, *, raster: str, page: str = "page", data: str | None = None):
        """What publish.py leaves in dist/: one layer, its map called archipelago-<raster>.tif."""
        dist = tmp_path / "dist"
        shutil.rmtree(dist, ignore_errors=True)
        contents = {
            "site/index.html": page,
            f"data/{LAYER}/archipelago-{raster}.tif": f"the map {raster}",
            "data/statistics/layers.json": json.dumps({"numbers": data or version}),
            "data/statistics/version.json": json.dumps({"version": version, "numbers": data or version}),
            "data/statistics/seam.json": "[]",
            "data/m3/points.json": "[]",
            "data/index.json": json.dumps({"version": version, "layers": {
                LAYER: {"asset": f"{LAYER}/archipelago-{raster}.tif"}}}),
        }
        for name, text in contents.items():
            (dist / name).parent.mkdir(parents=True, exist_ok=True)
            (dist / name).write_text(text)
        item = _item(layers.LAYERS[LAYER], str(dist / "data" / LAYER / f"archipelago-{raster}.tif"))
        with monkeypatch.context() as named:
            named.setattr(data_version, "name", lambda: version)
            catalog.save(catalog.build_catalog([catalog.collection_for(layers.LAYERS[LAYER], [item])]), dist / "data")
        publish.keep_version(dist / "data")

    def upload() -> int:
        server.sent = []
        return upload_r2.main()

    class server:
        sent, broken = [], set()
    server.online, server.release, server.upload, server.folder = online, release, upload, tmp_path
    return server


def _followed(online: dict[str, bytes], start: str = "") -> set[str]:
    """Every map file that a reader reaches from a catalogue and an index. KeyError if one of
    the links leads to nothing."""
    from prune_r2 import link_targets
    keys = {posixpath.normpath(posixpath.join(start, key))
            for key in link_targets(lambda path: online[posixpath.join(start, path)].decode(), "")}
    return {key for key in keys if online[key]}


def test_an_old_version_can_still_be_followed_to_its_own_files(server):
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    server.release("2000-01-02", raster="b")
    assert server.upload() == 0
    assert _followed(server.online) == {f"{LAYER}/archipelago-b.tif"}
    for version, raster in (("2000-01-01", "a"), ("2000-01-02", "b")):
        kept = f"versions/{version}"
        assert _followed(server.online, kept) == {f"{LAYER}/archipelago-{raster}.tif"}
        assert json.loads(server.online[f"{kept}/statistics/layers.json"]) == {"numbers": version}
    assert not [key for key in server.online if key.startswith("versions/") and key.endswith((".tif", "points.json"))]


def test_the_kept_copy_is_followed_before_it_is_published(server):
    server.release("2000-01-01", raster="a")
    data = server.folder / "dist" / "data"
    index = data / "versions" / "2000-01-01" / "index.json"
    assert publish.broken_published_links(data, "versions/2000-01-01") == []
    index.write_text(index.read_text().replace("../../", ""))
    assert len(publish.broken_published_links(data, "versions/2000-01-01")) == 1


def test_the_way_back_puts_the_release_before_online_and_sends_no_map(server):
    """The steps of docs/viewer.md, "Going back to the release before"."""
    server.release("2000-01-01", raster="a", page="the page before")
    assert server.upload() == 0
    before = {key: value for key, value in server.online.items() if not key.startswith("versions/")}
    server.release("2000-01-02", raster="b", page="the new page")
    assert server.upload() == 0

    first, second = sorted((server.folder / "releases").iterdir())
    assert not list(first.rglob("*.tif"))
    shutil.rmtree(server.folder / "dist")
    shutil.copytree(first, server.folder / "dist")
    assert server.upload() == 0

    assert (server.folder / "dist" / "site" / "index.html").read_text() == "the page before"
    assert server.sent[-1] == "index.json" and not [key for key in server.sent if key.endswith(".tif")]
    assert {key: server.online[key] for key in before} == before
    assert _followed(server.online) == {f"{LAYER}/archipelago-a.tif"}
    assert _followed(server.online, "versions/2000-01-02") == {f"{LAYER}/archipelago-b.tif"}


def test_a_release_is_kept_once_and_also_when_only_a_page_changed(server):
    server.release("2000-01-01", raster="a")
    assert server.upload() == server.upload() == 0
    assert len(list((server.folder / "releases").iterdir())) == 1
    (server.folder / "dist" / "site" / "index.html").write_text("a word changed")
    assert server.upload() == 0 and server.sent == []
    assert len(list((server.folder / "releases").iterdir())) == 2


@pytest.mark.parametrize("version, data, why", [
    ("2000-01-02", None, f"{LAYER}/archipelago-a.tif is online with other contents"),
    ("2000-01-01", "others", "the data version 2000-01-01 is online with other data"),
], ids=["a map under its old name", "data under its old name"])
@pytest.mark.parametrize("arguments", [[], ["--force"]], ids=["", "force"])
def test_what_is_online_under_a_name_is_never_replaced(server, monkeypatch, capsys, version, data, why, arguments):
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    server.release(version, raster="a", data=data)
    if data is None:
        (server.folder / "dist" / "data" / LAYER / "archipelago-a.tif").write_text("another map")
    before = dict(server.online)
    monkeypatch.setattr(sys, "argv", [*sys.argv, *arguments])
    assert server.upload() == 3
    assert server.online == before and why in capsys.readouterr().out


def test_an_index_that_names_a_map_nobody_has_is_not_sent(server, capsys):
    server.release("2000-01-01", raster="a")
    (server.folder / "dist" / "data" / LAYER / "archipelago-a.tif").unlink()
    assert server.upload() == 3 and server.online == {}
    assert "not here and not recorded as online" in capsys.readouterr().out


def test_after_a_failure_the_same_command_sends_the_rest(server):
    server.release("2000-01-01", raster="a")
    server.broken = {"statistics/layers.json"}
    assert server.upload() == 2
    assert "index.json" not in server.online and not (server.folder / "releases").exists()
    server.broken = set()
    assert server.upload() == 0
    assert server.sent == ["statistics/layers.json", "index.json"]


def test_browsers_ask_for_the_index_every_time_and_keep_the_maps(monkeypatch):
    commands = []

    def run(command, **kwargs):
        commands.append(" ".join(command))
        return type("Done", (), {"returncode": 0, "stderr": "", "stdout": ""})
    monkeypatch.setattr(upload_r2.subprocess, "run", run)
    for name in ("index.json", "statistics/layers.json", "density-trend/archipelago.tif"):
        upload_r2.put(upload_r2.DATA / name, "bucket")
    kept = [re.search(r"--cache-control=(.*) --remote", command)[1] for command in commands]
    assert kept == ["no-cache", "no-cache", "public, max-age=31536000, immutable"]


def test_nothing_a_paper_may_cite_is_ever_pruned():
    from prune_r2 import refusals
    keys = ["versions/2000-01-01/index.json", "density-trend/archipelago-2000-01.tif"]
    assert set(refusals(keys, set(), set(), set())) == set(keys)


def test_a_deleted_file_leaves_the_record_of_what_is_online(tmp_path, monkeypatch):
    """Or upload_r2.py would take it for online and never send it again."""
    import prune_r2
    record = tmp_path / "manifest.json"
    record.write_text(json.dumps({"density-trend/tenerife.tif": "1", "index.json": "2"}))
    monkeypatch.setattr(prune_r2, "MANIFEST", record)
    monkeypatch.setattr(prune_r2, "DATA", tmp_path)
    monkeypatch.setattr(prune_r2, "link_targets", lambda read, root: set())
    monkeypatch.setattr(prune_r2, "_exists", lambda key: True)
    monkeypatch.setattr(prune_r2.subprocess, "run", lambda *a, **k: type("Done", (), {"returncode": 0}))
    monkeypatch.setattr(sys, "argv", ["prune_r2.py", "density-trend/tenerife.tif", "--yes"])
    assert prune_r2.main() == 0
    assert json.loads(record.read_text()) == {"index.json": "2"}


def test_the_name_in_the_index_is_the_one_of_the_folder(processed, monkeypatch):
    monkeypatch.setattr(publish, "PROCESSED", processed)
    monkeypatch.setattr(publish, "LAYERS", {})
    (processed / "statistics" / "layers.json").write_text("{}")
    assert publish.runtime_index()["version"] == "2000-01-02"


def test_the_folder_of_the_kept_releases_is_not_in_git():
    assert "/releases/" in (ROOT / ".gitignore").read_text().split()
    assert Path(upload_r2.RELEASES) == ROOT / "releases"
