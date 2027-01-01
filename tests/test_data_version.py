"""The name of the data that a paper cites, and what it promises (issue #74).

The name changes when the data does; what it names stays online; and the release before can be
put back. Nothing here is sent anywhere: the server is a dictionary, filled by a stand-in for
the one function of `upload_r2.py` that uploads.
"""

from __future__ import annotations

import contextlib
import hashlib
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

from sensisat import catalog, data_version, layers, qa
from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402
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
    for name in data_version.contents():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(name)
    (folder / "catalog.json").write_text('{"version": "2000-01-02"}')
    assert data_version.renew(folder, "2000-01-02")
    return folder


def test_a_name_lasts_as_long_as_the_data(processed):
    assert not data_version.renew(processed)
    (processed / "catalog.json").write_text('{"version": "2000-01-02", "description": "other words"}')
    assert not data_version.renew(processed) and data_version.name(processed) == "2000-01-02"


@pytest.mark.parametrize("changed", data_version.contents())
def test_every_published_map_and_statistic_has_a_part_in_the_name(processed, changed):
    (processed / changed).write_text("other data")
    assert data_version.problems(processed) == [f"{changed} has changed"]
    assert data_version.renew(processed) and data_version.name(processed) == TODAY
    assert data_version.problems(processed) == [f"catalog.json says version 2000-01-02, not {TODAY}"]


@pytest.mark.parametrize("gone", data_version.STATISTICS)
def test_statistics_that_are_missing_are_seen(processed, gone):
    """A map file can be missing, in a clone. The statistics are in git."""
    (processed / "density-trend" / f"{layers.LAYERS['density-trend'].mosaic_name}.tif").unlink()
    assert data_version.problems(processed) == []
    (processed / gone).unlink()
    assert data_version.problems(processed) == [f"{gone} is missing"]


def test_a_catalogue_with_another_name_is_seen(processed):
    """It is not in git, so a merge brings a new name and leaves the old catalogue."""
    assert data_version.problems(processed) == []
    (processed / "loss-events" / "collection.json").write_text('{"version": "2000-01-01"}')
    assert data_version.problems(processed) == ["loss-events/collection.json says version 2000-01-01, not 2000-01-02"]


def test_a_map_file_under_a_new_name_is_seen_without_the_file(processed, monkeypatch):
    """GitHub has no map files, and a changed one always takes a new name."""
    old = layers.LAYERS["density-trend"]
    monkeypatch.setitem(data_version.LAYERS, "density-trend", replace(old, mosaic_name="new"))
    assert data_version.problems(processed) == [
        "density-trend/new.tif is not in statistics/version.json",
        f"density-trend/{old.mosaic_name}.tif is in statistics/version.json and is not published"]


def test_a_second_version_of_one_day_is_named_by_hand(processed):
    assert data_version.renew(processed, "2000-01-02-2") and data_version.name(processed) == "2000-01-02-2"
    assert not data_version.renew(processed)
    for wrong in ("v2", "2000-01-02b"):
        with pytest.raises(ValueError, match="not a day"):
            data_version.renew(processed, wrong)


@pytest.mark.parametrize("nth", [2, 10, 100])
def test_the_checks_on_both_languages_accept_a_second_version_of_one_day(tmp_path, nth):
    """`upload_r2.py` proposes this name, so it must be a way out: `2000-01-02.2` was refused as a
    decimal point on the Spanish page, and a letter as another sentence."""
    from sensisat import translation
    viewer = shutil.copytree(ROOT / "viewer", tmp_path / "viewer", ignore=shutil.ignore_patterns("node_modules"))
    for page in ("about-the-data.html", "es/about-the-data.html"):
        text = (viewer / page).read_text()
        assert text.count(data_version.name()) >= 3
        (viewer / page).write_text(text.replace(data_version.name(), f"{data_version.name()[:10]}-{nth}"))
    assert translation.check(viewer).problems == []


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
    said = _finishing(processed, monkeypatch)
    assert build.finish([]) == 0 and said == ["sizes"]
    (processed / "index.json").write_text("the name before")
    (processed / "statistics" / "layers.json").write_text('{"other": {}}')
    assert build.finish([]) == 0 and not (processed / "index.json").exists()
    assert build.finish([], "2000-01-02-2") == 0
    assert said[1:] == [({"other": {}}, TODAY), "checked", "checked", "sizes",
                        ({"other": {}}, "2000-01-02-2"), "checked", "checked", "sizes"]


@pytest.mark.parametrize("trouble, code", [("an island has no file", 1), ("an old file", 1), ("a check fails", 2)])
def test_a_catalogue_written_for_its_name_is_checked_like_any_other(processed, monkeypatch, trouble, code):
    """`--seam-only` once wrote it with no check: an island without a file was left out of it."""
    said = _finishing(processed, monkeypatch, checks_pass=trouble != "a check fails")
    if trouble == "an old file":
        monkeypatch.setattr(build, "refuse_old_files", lambda rebuilding: True)
    islands = '{"density-trend": {"Tenerife": {}}}' if trouble == "an island has no file" else "{}"
    (processed / "statistics" / "layers.json").write_text(islands)
    assert build.finish([]) == code and "sizes" not in said
    assert ("checked" in said) == (code == 2)


def _finishing(processed, monkeypatch, checks_pass=True) -> list:
    """Let `build.finish` run in `processed`. Returns the list of what it does."""
    said = []

    def check(path):
        said.append("checked")
        return qa.Gate("stub", "catalog", "-", checks_pass, 1, "stub")
    monkeypatch.setattr(build, "PROCESSED", processed)
    monkeypatch.setattr(build, "STATS_DIR", processed / "statistics")
    monkeypatch.setattr(build, "write_catalog", lambda stats: said.append((stats, data_version.name(processed))))
    monkeypatch.setattr(build, "write_sizes", lambda: said.append("sizes"))
    monkeypatch.setattr(build.qa, "stac_valid", check)
    monkeypatch.setattr(build.qa, "assets_resolve", check)
    return said


@pytest.mark.parametrize("arguments", [["--layer", "density-trend"], ["--catalog-only"], ["--seam-only"]],
                         ids=lambda a: a[0])
def test_the_name_given_by_hand_reaches_the_data(tmp_path, monkeypatch, arguments):
    from test_build import TRACKED, _measure, _run_main
    (tmp_path / "statistics").mkdir()
    (tmp_path / "statistics" / "seam.json").write_text(TRACKED)
    (tmp_path / "statistics" / "layers.json").write_text("{}")
    monkeypatch.setattr(build, "PROCESSED", tmp_path)
    monkeypatch.setattr(build, "STATS_DIR", tmp_path / "statistics")
    monkeypatch.setattr(build, "SEAM_PATH", tmp_path / "statistics" / "seam.json")
    _measure(monkeypatch)
    names, finish = [], build.finish
    monkeypatch.setattr(build, "finish", lambda islands, version=None: names.append(version) or finish(islands, version))
    assert _run_main(monkeypatch, tmp_path, argv=[*arguments, "--data-version", "2000-01-02-2"]) == 0
    assert names == ["2000-01-02-2"]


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
        if key == server.lands_then_stops:
            online[key] = path.read_bytes()
            raise KeyboardInterrupt
        if key == server.interrupted or len(server.sent) >= server.killed_after:
            raise KeyboardInterrupt
        if key in server.broken:
            return path, False, "the connection was lost"
        online[key] = path.read_bytes()
        server.sent.append(key)
        return path, True, ""
    monkeypatch.setattr(upload_r2, "put", put)

    def online_md5(key):
        server.asked.append(key)
        return hashlib.md5(online[key]).hexdigest() if key in online else None
    monkeypatch.setattr(upload_r2, "online_md5", online_md5)
    monkeypatch.setattr(upload_r2, "online_text", lambda key: online[key].decode() if key in online else None)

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
        server.sent, server.asked = [], []
        return upload_r2.main()

    class server:
        sent, asked, broken, interrupted, lands_then_stops, killed_after = [], [], set(), None, None, 99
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


def test_publish_makes_the_copy_and_follows_it(tmp_path, monkeypatch):
    from test_publish import _publish_as_far_as_the_tests
    data, followed = tmp_path / "dist" / "data", []

    def copy_tree():
        (data / "statistics").mkdir(parents=True)
        (data / "statistics" / "layers.json").write_text("{}")
        (data / "catalog.json").write_text("{}")
    monkeypatch.setattr(publish, "DATA", data)
    monkeypatch.setattr(publish, "copy_tree", copy_tree)
    monkeypatch.setattr(publish, "build_bundle", lambda: None)
    monkeypatch.setattr(publish, "report", lambda: 0.0)
    monkeypatch.setattr(publish, "broken_page_links", lambda folder: [])
    monkeypatch.setattr(publish, "broken_published_links", lambda folder, start=".": followed.append(start) or [])
    monkeypatch.setattr(publish.subprocess, "run", lambda *a, **k: type("Done", (), {"returncode": 0}))
    index = {"version": "2000-01-02", "layers": {}}
    assert _publish_as_far_as_the_tests(tmp_path, monkeypatch, lambda: 0, index=index) == 0
    assert json.loads((data / "versions" / "2000-01-02" / "index.json").read_text()) == index
    assert followed == [".", "versions/2000-01-02"]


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


def _reworded(server, change) -> None:
    """The same data published again, with `change` made to its index and other words in its catalogue."""
    server.release("2000-01-01", raster="a")
    data = server.folder / "dist" / "data"
    for path in ("index.json", "versions/2000-01-01/index.json"):
        index = json.loads((data / path).read_text())
        change(index["layers"][LAYER])
        (data / path).write_text(json.dumps(index))
    for path in ("catalog.json", "versions/2000-01-01/catalog.json"):
        (data / path).write_text((data / path).read_text().replace("Built-up land", "Land with buildings"))


@pytest.mark.parametrize("arguments, record", [([], True), (["--force"], True), (["--force"], False)],
                         ids=["", "force", "another clone"])
def test_a_version_that_is_online_stays_as_it_was_cited(server, monkeypatch, arguments, record):
    """The words may change on the site. What a paper cited stays, to the byte."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    kept = {key: value for key, value in server.online.items() if key.startswith("versions/")}
    _reworded(server, lambda layer: layer.update(title="another title", measure="said otherwise", sources=["the same"]))
    if not record:
        upload_r2.MANIFEST.unlink()
    monkeypatch.setattr(sys, "argv", [*sys.argv, *arguments])
    assert server.upload() == 0
    assert {key: server.online[key] for key in kept} == kept
    assert b"another title" in server.online["index.json"] and b"Land with" in server.online["catalog.json"]
    assert not [key for key in server.sent if key.startswith("versions/")]


def test_other_numbers_under_a_name_that_is_online_are_refused(server, capsys):
    """publish.py adds up the islands, so its code can change a number and no statistic does."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    before = dict(server.online)
    _reworded(server, lambda layer: layer.update(headline_km2=1.5))
    assert server.upload() == 3 and server.online == before
    assert "--data-version 2000-01-01-2," in capsys.readouterr().out
    server.release("2000-01-01-2", raster="a")
    assert server.upload() == 0
    for name, following in (("2000-01-01-2", "2000-01-01-3"), ("2000-01-01-9", "2000-01-01-10"),
                            ("2000-01-01-99", "2000-01-01-100")):
        server.release(name, raster="a")
        assert server.upload() == 0
        server.release(name, raster="a", data="others")
        assert server.upload() == 3
        assert f"--data-version {following}," in capsys.readouterr().out
        assert data_version.NAME.fullmatch(following)


def test_something_new_for_the_map_needs_a_new_version(server, capsys):
    """The pages read the copy of the version, which never changes: there the map would miss it."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    before = dict(server.online)
    _reworded(server, lambda layer: layer.update(sources=["said otherwise"], palette="new"))
    assert server.upload() == 3 and server.online == before
    assert "its index.json has something new" in capsys.readouterr().out


def test_an_index_that_names_a_map_nobody_has_is_not_sent(server, capsys):
    server.release("2000-01-01", raster="a")
    (server.folder / "dist" / "data" / LAYER / "archipelago-a.tif").unlink()
    assert server.upload() == 3 and server.online == {}
    assert "neither here nor online" in capsys.readouterr().out


def test_after_a_failure_the_same_command_sends_the_rest(server):
    server.release("2000-01-01", raster="a")
    server.broken = {"statistics/layers.json"}
    assert server.upload() == 2
    assert "index.json" not in server.online and not (server.folder / "releases").exists()
    server.broken = set()
    assert server.upload() == 0
    assert server.sent == ["statistics/layers.json", "index.json"]


@pytest.mark.parametrize("landed", [False, True], ids=["", "landed, not recorded"])
@pytest.mark.parametrize("at", ["catalog.json", "statistics/layers.json", "index.json"])
def test_the_way_back_works_after_an_upload_that_was_interrupted(server, at, landed):
    """The record was written at the end only. Then the way back found nothing to send, and
    said that all was well, while the server had half of the new release."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    before = {key: value for key, value in server.online.items() if not key.startswith("versions/")}
    server.release("2000-01-02", raster="b")
    setattr(server, "lands_then_stops" if landed else "interrupted", at)
    with pytest.raises(KeyboardInterrupt):
        server.upload()
    server.interrupted = server.lands_then_stops = None
    kept, = (server.folder / "releases").iterdir()
    shutil.rmtree(server.folder / "dist")
    shutil.copytree(kept, server.folder / "dist")
    assert server.upload() == 0
    assert {key: server.online[key] for key in before} == before


def _folder_of(online: dict[str, bytes], version: str) -> dict[str, bytes]:
    return {key: value for key, value in online.items() if key.startswith(f"versions/{version}/")}


def _in_dist(server, version: str) -> dict[str, bytes]:
    data = server.folder / "dist" / "data"
    return _folder_of({f.relative_to(data).as_posix(): f.read_bytes() for f in data.rglob("*") if f.is_file()}, version)


@pytest.mark.parametrize("record", [True, False], ids=["", "another clone"])
@pytest.mark.parametrize("trouble", [*range(16), "one failed", "two failed"])
def test_a_version_is_never_made_of_two_builds(server, trouble, record):
    """Stopped anywhere, then built again the same day with other data: the folder of the version
    is all of one build. It once kept the files that had landed, and nothing could replace them."""
    server.release("2000-01-01", raster="a")
    first = _in_dist(server, "2000-01-01")
    if isinstance(trouble, str):
        server.broken = {"versions/2000-01-01/index.json"}
        if trouble == "two failed":
            server.broken.add("versions/2000-01-01/statistics/version.json")
        assert server.upload() == 2
    else:
        server.killed_after = trouble
        with pytest.raises(KeyboardInterrupt):
            server.upload()
    server.broken, server.killed_after = set(), 99
    whole = "versions/2000-01-01/statistics/version.json" in server.online
    assert whole == (_folder_of(server.online, "2000-01-01") == first)
    if not record:
        upload_r2.MANIFEST.unlink(missing_ok=True)
    server.release("2000-01-01", raster="b", data="others")
    assert server.upload() == (3 if whole else 0)
    assert _folder_of(server.online, "2000-01-01") == (first if whole else _in_dist(server, "2000-01-01"))


@pytest.mark.parametrize("stopped_after", range(15))
def test_what_is_online_is_right_wherever_an_upload_stops(server, stopped_after):
    """The map reads index.json, and a person the catalogue. Each leads to files that are there, and
    the new name is on nothing before the version it names is whole. The catalogue once came first."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    server.release("2000-01-02", raster="b")
    server.killed_after = stopped_after
    if stopped_after < 14:                      # it has 14 files: two of the 16 are as they were
        with pytest.raises(KeyboardInterrupt):
            server.upload()
    else:
        assert server.upload() == 0
    index = json.loads(server.online["index.json"])
    raster = {"2000-01-01": "a", "2000-01-02": "b"}[index["version"]]
    assert index["layers"][LAYER]["asset"] == f"{LAYER}/archipelago-{raster}.tif"
    assert _followed(server.online) <= {f"{LAYER}/archipelago-{r}.tif" for r in "ab"}
    named = [key for key, text in server.online.items() if not key.startswith("versions/") and b"2000-01-02" in text]
    if named:
        assert _folder_of(server.online, "2000-01-02") == _in_dist(server, "2000-01-02")
    assert _followed(server.online, "versions/2000-01-01") == {f"{LAYER}/archipelago-a.tif"}


@pytest.mark.parametrize("file, day", [
    ("index.json", "2020-01-01"), ("index.json", '"resolution_m": 10'), (f"{LAYER}/{LAYER}-tenerife/{LAYER}-tenerife.json", "2020-01-01"),
    (f"{LAYER}/collection.json", layers.LAYERS[LAYER].end)], ids=["index", "resolution", "item", "collection"])
def test_another_date_is_another_number(server, file, day):
    """The cadastre's last day is written in the code, so no statistic changes with it."""
    server.release("2000-01-01", raster="a")
    path = server.folder / "dist" / "data" / "versions" / "2000-01-01" / file
    if file == "index.json":
        index = json.loads(path.read_text())
        index["layers"][LAYER] |= {"end": "2020-01-01", "resolution_m": 10}
        path.write_text(json.dumps(index))
    assert server.upload() == 0
    before = dict(server.online)
    assert day in path.read_text()
    path.write_text(path.read_text().replace(day, '"resolution_m": 5' if "resolution" in day else "2020-06-30"))
    assert server.upload() == 3 and server.online == before


def test_other_numbers_in_the_catalogue_are_refused_too(server, capsys):
    """A description says percentages, which the code works out from the statistics."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    before = dict(server.online)
    for said, code in (("Another sentence, still of 3.5 %.", 3), ("Another sentence.", 0)):
        server.release("2000-01-01", raster="a")
        for file in (server.folder / "dist" / "data").rglob("collection.json"):
            file.write_text(json.dumps({**json.loads(file.read_text()), "description": said}))
        assert server.upload() == code
        assert _folder_of(server.online, "2000-01-01") == _folder_of(before, "2000-01-01")
    assert "other numbers" in capsys.readouterr().out


def test_a_copy_without_the_record_asks_the_server(server, capsys):
    """The record is not in git. Another clone has none, and must refuse the same things."""
    raster, version = f"{LAYER}/archipelago-a.tif", "versions/2000-01-01/statistics/version.json"
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    assert server.upload() == 0 and server.asked == [], "the record answers for what it knows"
    before = dict(server.online)

    upload_r2.MANIFEST.unlink()
    (server.folder / "dist" / "data" / raster).write_text("another map")
    assert server.upload() == 3 and server.asked[:2] == [version, raster] and server.online == before
    assert {key.split("/")[0] for key in server.asked} == {"versions", LAYER}
    assert f"{raster} is online with other contents" in capsys.readouterr().out
    server.release("2000-01-01", raster="a", data="others")
    assert server.upload() == 3 and server.online == before
    assert "the data version 2000-01-01 is online with other data" in capsys.readouterr().out

    # The way back in that clone has no map file: it is enough that the server has it.
    server.release("2000-01-01", raster="a")
    (server.folder / "dist" / "data" / raster).unlink()
    assert server.upload() == 0 and raster not in server.sent
    # With the file here again, it is the same one, and goes nowhere.
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0 and server.sent == []


def test_a_map_that_is_no_longer_online_is_sent_again(server):
    """What a server once answered is not kept against a map that has gone since."""
    raster = f"{LAYER}/archipelago-a.tif"
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    record = json.loads(upload_r2.MANIFEST.read_text())
    upload_r2.MANIFEST.write_text(json.dumps({**record, raster: "md5 of another day"}))
    del server.online[raster]
    assert server.upload() == 0 and server.sent == [raster]


@pytest.mark.parametrize("arguments", [["--bucket", "another"], ["--prefix", "v2"]], ids=lambda a: a[0])
def test_another_bucket_gets_everything_and_is_no_release(server, monkeypatch, arguments):
    """What the live bucket holds says nothing of another place."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    record, files = upload_r2.MANIFEST.read_text(), len(server.sent)
    monkeypatch.setattr(sys, "argv", [*sys.argv, *arguments])
    assert server.upload() == 0 and len(server.sent) == files and server.asked == []
    assert upload_r2.MANIFEST.read_text() == record and len(list((server.folder / "releases").iterdir())) == 1


def test_a_release_made_from_another_copy_is_seen(server, monkeypatch, capsys):
    """Going back from here said "nothing changed", and left the other copy's release online. Then
    --force alone replaced it without a word."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    before, record = dict(server.online), upload_r2.MANIFEST.read_text()
    server.release("2000-01-02", raster="b")
    assert server.upload() == 0                                  # as if from the other copy
    upload_r2.MANIFEST.write_text(record)
    server.release("2000-01-01", raster="a")
    for arguments, code in (([], 3), (["--allow-index"], 3), (["--force"], 3), (["--force", "--allow-index"], 0)):
        monkeypatch.setattr(sys, "argv", ["upload_r2.py", *arguments])
        capsys.readouterr()
        assert server.upload() == code, arguments
        said = capsys.readouterr().out
        assert ("2000-01-02" in said) == bool(code), "it says which version is online"
        assert ("REPLACES the release that was made elsewhere" in said) == (code == 3 and "--force" not in arguments)
        assert code == 0 or server.sent == []
    assert {key: server.online[key] for key in before} == before


@pytest.mark.parametrize("lost", ["everything", "index.json"])
def test_a_release_made_elsewhere_is_seen_without_a_record(server, monkeypatch, lost):
    """A new copy has no record. An upload that stopped at index.json once lost that line of it."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    record = json.loads(upload_r2.MANIFEST.read_text())
    server.release("2000-01-02", raster="b")
    assert server.upload() == 0                                  # as if from the other copy
    del record["index.json"]
    upload_r2.MANIFEST.write_text(json.dumps(record if lost == "index.json" else {}))
    server.release("2000-01-03", raster="c")
    before = dict(server.online)
    assert server.upload() == 3 and server.online == before
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--force"])
    assert server.upload() == 0


@pytest.mark.parametrize("stopped_after", range(12))
def test_a_forced_upload_that_stopped_is_ended_by_the_plain_command(server, monkeypatch, stopped_after):
    """The old record must not come back as true once the index online is known."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    before, record = dict(server.online), upload_r2.MANIFEST.read_text()
    server.release("2000-01-02", raster="b")
    assert server.upload() == 0                                  # as if from the other copy
    upload_r2.MANIFEST.write_text(record)
    server.release("2000-01-01", raster="a")
    server.killed_after = stopped_after
    with monkeypatch.context() as forced, contextlib.suppress(KeyboardInterrupt):
        forced.setattr(sys, "argv", [*sys.argv, "--force"])
        server.upload()
    server.killed_after = 99
    assert server.upload() == 0
    assert {key: server.online[key] for key in before} == before


@pytest.mark.parametrize("landed", [False, True])
def test_an_upload_that_stopped_at_the_index_goes_on(server, monkeypatch, landed):
    """Whether index.json had arrived or not, the same command ends it, and asks for no --force."""
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    server.release("2000-01-02", raster="b")
    setattr(server, "lands_then_stops" if landed else "interrupted", "index.json")
    with pytest.raises(KeyboardInterrupt):
        server.upload()
    server.interrupted = server.lands_then_stops = None
    assert server.upload() == 0 and server.sent == ([] if landed else ["index.json"])
    assert json.loads(server.online["index.json"])["version"] == "2000-01-02"
    assert upload_r2.SENDING not in json.loads(upload_r2.MANIFEST.read_text())
    assert len(list((server.folder / "releases").iterdir())) == 2


def test_an_open_version_is_sent_whole_whatever_the_record_says(server):
    """Another copy may have put other files in its folder since."""
    server.release("2000-01-01", raster="a")
    server.broken = {"versions/2000-01-01/statistics/version.json"}
    assert server.upload() == 2
    server.broken = set()
    server.online["versions/2000-01-01/catalog.json"] = b"from another copy"
    assert server.upload() == 0
    assert _folder_of(server.online, "2000-01-01") == _in_dist(server, "2000-01-01")


def test_the_first_upload_and_one_of_pages_alone_ask_for_nothing(server, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["upload_r2.py"])
    server.release("2000-01-01", raster="a")
    assert server.upload() == 0
    server.release("2000-01-01", raster="a", page="another page")
    assert server.upload() == 0 and server.sent == []


def test_only_a_file_that_is_not_there_counts_as_absent(monkeypatch):
    import urllib.error

    import prune_r2

    def answer(code):
        def fail(url):
            raise urllib.error.HTTPError(url, code, "", {}, None)
        monkeypatch.setattr(prune_r2, "_get", fail)
    answer(404)
    assert upload_r2.online_text("index.json") is None
    answer(403)
    with pytest.raises(urllib.error.HTTPError):
        upload_r2.online_text("index.json")


def test_a_half_made_copy_is_not_a_release(server, monkeypatch):
    server.release("2000-01-01", raster="a")
    copytree = shutil.copytree

    def interrupted(source, target, *rest, **options):
        copytree(source, target, *rest, **options)
        raise KeyboardInterrupt
    monkeypatch.setattr(upload_r2.shutil, "copytree", interrupted)
    with pytest.raises(KeyboardInterrupt):
        server.upload()
    assert [p for p in (server.folder / "releases").iterdir() if not p.name.startswith(".")] == []
    monkeypatch.setattr(upload_r2.shutil, "copytree", copytree)
    assert server.upload() == 0
    kept, = (server.folder / "releases").iterdir()
    assert (kept / "data" / "index.json").exists()


def test_the_digest_is_the_one_the_live_server_gives(monkeypatch):
    import prune_r2
    monkeypatch.setattr(prune_r2, "head", lambda key: {"there": {"ETag": 'W/"abc"'}}.get(key))
    assert upload_r2.online_md5("there") == "abc" and upload_r2.online_md5("elsewhere") is None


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
    keys = ["versions/2000-01-01/index.json", "density-trend/archipelago-2000-01.tif",
            "density-trend/all-islands.tif"]                    # an older version can have used any name
    assert set(refusals(keys, set(), set(), set())) == set(keys)


@pytest.mark.parametrize("key", [
    "./versions/2000-01-01/index.json", "/versions/2000-01-01/index.json", "versions//2000-01-01/index.json",
    "density-trend/../versions/2000-01-01/index.json", "density-trend/archipelago-2000-01.tif?x",
    "density-trend/archipelago-2000-01.tif#x", "density-trend/archipelago-2000-01%2Etif",
    "density-trend\\archipelago-2000-01.tif", "density-trend/archipelago-2000-01.tif ",
    "density-trend/archipelago-2000-01.tif\n", "./density-trend/tenerife.tif", "statistics/", ""])
def test_a_name_that_the_server_could_read_as_another_file_is_refused(key):
    """wrangler puts it into the address as it is, and there it becomes the real file."""
    from prune_r2 import refusals
    assert "not written as" in refusals([key], set(), set(), set()).get(key, "")


def test_no_map_of_a_version_has_the_name_of_an_island_file():
    """Those are the only map files that prune_r2.py may delete."""
    from prune_r2 import per_island_keys, refusals
    assert not set(per_island_keys()) & set(data_version.contents())
    assert refusals(per_island_keys(), set(), set(), set()) == {}


@pytest.fixture
def pruning(tmp_path, monkeypatch):
    """Ready to delete the file of one island, on a server that is not there. Gives the record."""
    import prune_r2
    record = tmp_path / "manifest.json"
    record.write_text(json.dumps({"density-trend/tenerife.tif": "1", "index.json": "2"}))
    monkeypatch.setattr(upload_r2, "MANIFEST", record)
    monkeypatch.setattr(prune_r2, "_get", lambda url: pytest.fail("it asked the network"))
    monkeypatch.setattr(prune_r2, "DATA", tmp_path)
    monkeypatch.setattr(prune_r2, "link_targets", lambda read, root: set())
    monkeypatch.setattr(prune_r2, "_exists", lambda key: True)
    monkeypatch.setattr(prune_r2.subprocess, "run", lambda *a, **k: type("Done", (), {"returncode": 0}))
    monkeypatch.setattr(sys, "argv", ["prune_r2.py", "density-trend/tenerife.tif", "--yes"])
    return record


def test_a_deleted_file_leaves_the_record_of_what_is_online(pruning):
    """Or upload_r2.py would take it for online and never send it again."""
    import prune_r2
    assert prune_r2.main() == 0
    assert json.loads(pruning.read_text()) == {"index.json": "2"}


def test_an_interrupted_deletion_does_not_break_the_record(pruning, monkeypatch):
    import prune_r2
    write = Path.write_text

    def half(path, text, *rest, **options):
        write(path, text[:len(text) // 2])
        raise KeyboardInterrupt
    before = pruning.read_text()
    monkeypatch.setattr(Path, "write_text", half)
    with pytest.raises(KeyboardInterrupt):
        prune_r2.main()
    assert pruning.read_text() == before


def test_the_name_in_the_index_is_the_one_of_the_folder(processed, monkeypatch):
    monkeypatch.setattr(publish, "PROCESSED", processed)
    monkeypatch.setattr(publish, "LAYERS", {})
    (processed / "statistics" / "layers.json").write_text("{}")
    assert publish.runtime_index()["version"] == "2000-01-02"


def test_the_folder_of_the_kept_releases_is_not_in_git():
    assert "/releases/" in (ROOT / ".gitignore").read_text().split()
    assert Path(upload_r2.RELEASES) == ROOT / "releases"
