"""The toy archipelago itself: the package works on it alone, and its areas are right."""

from __future__ import annotations

import contextlib
import importlib
import os
import pkgutil
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
import requests
from toy import guard
from toy import make as plan
from toy.install import installed, islands_as_they_were
from toy.run_script import forget_scripts

import sensisat
from sensisat import config, grid


def test_nothing_in_the_package_still_points_at_the_real_data(toy, tmp_path):
    """One folder left behind would have a test read the real downloads, or write over them."""
    paths = [(module.name, name, value) for module in pkgutil.walk_packages(sensisat.__path__, "sensisat.")
             for name, value in vars(importlib.import_module(module.name)).items() if isinstance(value, Path)]
    real = [config.ROOT / "data", config.ROOT / "docs" / "figures"]
    assert [p for p in paths if any(p[2].is_relative_to(folder) for folder in real)] == []
    # A default argument keeps the path it had when the function was made.
    from sensisat import data_version
    assert data_version.name() is None and data_version.read() == {}
    assert len([p for p in paths if p[2].is_relative_to(tmp_path)]) >= 15
    assert list(config.ISLAND_BBOX) == ["Gran Canaria", "Lanzarote", "La Graciosa"]


def test_a_script_imported_on_the_toy_is_not_kept_for_the_next_test(toy, monkeypatch):
    """m3_old_map keeps the maps it has drawn. The next test would have been given this one's."""
    monkeypatch.syspath_prepend(config.ROOT / "scripts")
    known = set(sys.modules) - {"m3_old_map"}
    importlib.import_module("m3_old_map")
    forget_scripts(known)
    assert "m3_old_map" not in sys.modules and "sensisat.config" in sys.modules


def test_the_islands_come_back_after_a_test_that_changed_them_too(_toy_files, tmp_path):
    """Loops and first matches depend on their order. A test that puts an island back into the
    toy's table does it with `monkeypatch`, whose repair comes last and took it away for good."""
    before = list(config.ISLAND_BBOX.items()), list(config.ISLAND_AREA_KM2.items())
    assert [name for name, _ in before[0]][:2] == ["El Hierro", "La Palma"]
    with islands_as_they_were(), pytest.MonkeyPatch.context() as patch, installed(_toy_files, tmp_path, patch):
        assert len(config.ISLAND_BBOX) == len(config.ISLAND_AREA_KM2) == 3
        patch.setitem(config.ISLAND_BBOX, "El Hierro", (0, 0, 1, 1))
        patch.delitem(config.ISLAND_BBOX, "Lanzarote")
    assert (list(config.ISLAND_BBOX.items()), list(config.ISLAND_AREA_KM2.items())) == before


# The guard is asked what it would say, and nothing is really tried on the repository: if it were
# wrong, the test would do the damage.
HERE = str(config.ROOT)
PICTURE = f"{HERE}/viewer/pictures/place.jpg"
WRITE = os.O_WRONLY | os.O_CREAT


@pytest.mark.parametrize("event, args", [
    ("open", (PICTURE, "w", WRITE)), ("open", (PICTURE.encode(), None, WRITE)), ("open", ("README.md", "a", WRITE)),
    ("os.remove", (PICTURE, -1)), ("os.rename", (PICTURE, "TMP/x", -1, -1)), ("os.rename", ("TMP/x", PICTURE, -1, -1)),
    ("os.mkdir", (f"{HERE}/new", 0o777, -1)), ("os.truncate", (PICTURE, 0)), ("os.symlink", ("TMP/x", f"{HERE}/new", -1)),
    ("os.link", ("TMP/x", f"{HERE}/new", -1, -1)), ("os.link", (PICTURE, "TMP/x", -1, -1)),
    *((event, (folder, None)) for event in ("shutil.rmtree", "os.rmdir")
      for folder in (HERE, f"{HERE}/", f"{HERE}/viewer/..", str(config.ROOT.parent), "/", f"{HERE}/data")),
    ("os.chmod", (PICTURE, 0o600, -1)), ("os.chown", (PICTURE, 1, 1, -1)), ("os.utime", (PICTURE, None, None, -1)),
    *(("sqlite3.connect", (name,)) for name in (f"{HERE}/new.db", f"file:{HERE}/new.db?mode=rwc", "new.db",
                                                 "file:TMP/%2e%2e/new.db", f"file:{HERE.replace('/', '%2F')}%2Fnew.db#x",
                                                 # Without `uri=True` these can be files in the current folder.
                                                 "file:%3Amemory%3A", "file::memory:", "file:", "file:new.db?mode=ro",
                                                 # To read and write, whatever else the address says.
                                                 f"file:{HERE}/new.db?mode=rw", f"file:{HERE}/new.db?mode=ro&mode=rwc",
                                                 f"file:{HERE}/new.db?cache=ro", f"file:{HERE}/new.db#?mode=ro")),
    ("os.rename", (HERE, "TMP/x", -1, -1)), ("os.rename", (str(config.ROOT.parent), "TMP/x", -1, -1)),
    *(("shutil.rmtree", (folder, None)) for folder in ("TMP", "TMP/", "TMP/..", "TMP/x/..", "TMP/x/../..")), ("open", (str(Path.home() / "zz_new"), "w", WRITE)), ("shutil.rmtree", (str(Path.home()), None)),
], ids=lambda value: value if isinstance(value, str) else str(value[0]).replace(HERE, "ROOT")[-40:])
def test_only_the_tests_own_folder_can_change(toy, tmp_path, monkeypatch, event, args):
    """layer_pictures.py draws the pictures of the public page into viewer/pictures. And a wrong
    path that is the repository itself, or a folder around it, would take the downloads with it."""
    monkeypatch.chdir(config.ROOT)
    with pytest.raises(PermissionError, match="would have changed"):
        guard._hook(event, tuple(a.replace("TMP", str(tmp_path)) if isinstance(a, str) else a for a in args))
    assert len(toy.refused) == 1
    toy.refused.clear()


def test_a_write_is_judged_by_the_file_behind_the_link(toy, tmp_path):
    """The link is in the test's own folder, and may be made and taken away. The file is not."""
    for name, target in (("file", PICTURE), ("folder", f"{HERE}/viewer")):
        (tmp_path / name).symlink_to(target)
    for event, args in (("open", (str(tmp_path / "file"), "w", WRITE)), ("os.truncate", (str(tmp_path / "file"), 0)),
                        ("open", (str(tmp_path / "folder" / "new"), "w", WRITE)),
                        ("os.remove", (str(tmp_path / "folder" / "app.js"), -1)),
                        # Up from a link is the folder around its target, and not the one the link is in.
                        ("os.remove", (f"{tmp_path}/folder/../README.md", -1)),
                        ("shutil.rmtree", (f"{tmp_path}/folder/..", None)),
                        # With a slash at the end, macOS takes the folder itself.
                        ("os.rename", (f"{tmp_path}/folder/", str(tmp_path / "moved"), -1, -1)),
                        ("os.rmdir", (f"{tmp_path}/folder/", -1)), ("os.chmod", (str(tmp_path / "file"), 0o600, -1)),
                        ("os.utime", (str(tmp_path / "file"), None, None, -1))):
        with pytest.raises(PermissionError):
            guard._hook(event, args)
    toy.refused.clear()
    (tmp_path / "file").unlink()
    assert Path(PICTURE).exists()


@pytest.mark.parametrize("here", ["the repository", "elsewhere"])
def test_a_name_inside_an_open_folder_is_judged_by_that_folder(toy, tmp_path, monkeypatch, here):
    """rmtree deletes "x" inside an open folder, and "x" alone was taken for a file of the current
    one: a folder of the toy was refused, and one of the repository could be emptied."""
    monkeypatch.chdir(config.ROOT if here == "the repository" else tmp_path)
    (tmp_path / "mine" / "deeper").mkdir(parents=True)
    (tmp_path / "mine" / "deeper" / "x").write_text("x")
    shutil.rmtree(tmp_path / "mine")
    assert not (tmp_path / "mine").exists()
    folder = os.open(f"{HERE}/viewer", os.O_RDONLY)
    try:
        with pytest.raises(PermissionError):
            guard._hook("os.remove", ("app.js", folder))
    finally:
        os.close(folder)
    toy.refused.clear()


def test_what_a_script_does_in_its_own_folder_is_allowed(toy, tmp_path):
    (tmp_path / "x").write_text("x")
    (tmp_path / "x").chmod(0o600)
    os.utime(tmp_path / "x", (0, 0))
    shutil.copy2(tmp_path / "x", tmp_path / "y")
    (tmp_path / "a").mkdir()
    os.rename(f"{tmp_path}/a/", f"{tmp_path}/b/")
    (tmp_path / "with a space").mkdir()
    # In an address "%20" is a space; in the name of a file it is itself.
    for name in (str(tmp_path / "own.db"), ":memory:", f"file:{tmp_path}/own.db", str(tmp_path / "%2e%2e"),
                 (tmp_path / "with a space" / "own.db").as_uri()):
        sqlite3.connect(name, uri=name.startswith("file:")).close()
    assert not toy.refused and (tmp_path / "with a space" / "own.db").exists()


def test_a_folder_can_be_copied_onto_the_own_one(elsewhere, toy, tmp_path):
    """`copytree` ends by giving the folder the rights and dates of the one it copied."""
    (tmp_path / "later").mkdir()                            # so the two have not the same date
    shutil.copytree(elsewhere, tmp_path, dirs_exist_ok=True)
    assert (tmp_path / "x").read_text() == "x" and tmp_path.stat().st_mtime == elsewhere.stat().st_mtime
    assert not toy.refused


def test_rights_and_dates_by_the_number_of_an_open_file(elsewhere, toy, tmp_path):
    """It was opened to read, which nothing refuses."""
    (tmp_path / "own").write_text("own")
    for path, allowed in ((elsewhere / "x", False), (elsewhere, False), (tmp_path / "own", True), (tmp_path, True)):
        number, before = os.open(path, os.O_RDONLY), path.stat()
        try:
            for change in (lambda n=number: os.fchmod(n, 0o700), lambda n=number: os.chmod(n, 0o700),
                           lambda n=number: os.utime(n, (0, 86400)), lambda n=number: os.fchown(n, -1, -1)):
                with contextlib.nullcontext() if allowed else pytest.raises(PermissionError, match="would have changed"):
                    change()
        finally:
            os.close(number)
        after = path.stat()
        assert (after.st_mode & 0o777, after.st_mtime) == ((0o700, 86400) if allowed else (before.st_mode & 0o777, before.st_mtime))
    assert len(toy.refused) == 8
    toy.refused.clear()


@pytest.fixture
def databases(elsewhere):
    """One as SQLite makes it, and one in WAL mode: it keeps what is new in a file beside the database."""
    for name, mode in (("plain.db", "delete"), ("wal.db", "wal")):
        with contextlib.closing(sqlite3.connect(elsewhere / name)) as database:
            database.execute(f"pragma journal_mode={mode}")
            database.execute("create table t (a)")
    return elsewhere


def test_a_database_outside_can_be_read(databases, toy):
    address = f"{(databases / 'plain.db').as_uri()}?mode=ro"
    with contextlib.closing(sqlite3.connect(address, uri=True)) as database:
        assert database.execute("select * from t").fetchall() == []
    assert not toy.refused
    wal = address.replace("plain", "wal")                   # it would make wal.db-shm and wal.db-wal
    locked = f"{address}&vfs=unix-dotfile"                  # it would make the folder plain.db.lock
    for refused in (wal, wal.replace("file:///", "file://localhost/"), address.replace("plain", "none"), locked):
        with pytest.raises(PermissionError, match="would have changed"):
            sqlite3.connect(refused, uri=True).execute("select * from t")
    assert sorted(p.name for p in databases.iterdir()) == ["plain.db", "wal.db", "x"]
    # Also when there is a file at the path with the host in it, which is not the one that SQLite opens.
    plain = str(databases / "plain.db")
    assert guard._only_reads(address, plain)
    assert not guard._only_reads(address.replace("file:///", "file://localhost/"), plain)
    # "%ff" is a byte that is no letter in UTF-8. The file judged is the one whose name has that byte.
    toy.refused.clear()
    with pytest.raises(PermissionError, match="would have changed"):
        sqlite3.connect(address.replace("plain", "%ff"), uri=True)
    assert "\\udcff.db" in ascii(toy.refused)
    toy.refused.clear()


def test_a_database_named_like_an_address_is_judged_as_a_file_too(elsewhere, toy, tmp_path, monkeypatch):
    """Without `uri=True`, "file:%3Amemory%3A" is a database in memory for some builds of SQLite, and a
    file of that name for the others."""
    monkeypatch.chdir(elsewhere)
    with pytest.raises(PermissionError, match="would have changed"):
        sqlite3.connect("file:%3Amemory%3A")
    assert [p.name for p in elsewhere.iterdir()] == ["x"]
    toy.refused.clear()
    monkeypatch.chdir(tmp_path)
    for uri in (True, False):
        database = sqlite3.connect("file:%3Amemory%3A", uri=uri)     # in its own folder both are allowed
        database.execute("create table t (a)")
        database.close()
    assert not toy.refused


def test_making_a_folder_that_is_there_already_is_no_change(toy, tmp_path):
    """The scripts make sure of a folder before they write in it, often the test's own one. That was
    refused, the script did not notice, and the test failed for nothing."""
    for folder in (tmp_path, Path(HERE) / "viewer"):
        folder.mkdir(parents=True, exist_ok=True)
    assert not toy.refused
    with pytest.raises(PermissionError):
        guard._hook("os.mkdir", (f"{HERE}/viewer/zz_new", 0o777, -1))
    toy.refused.clear()


@pytest.fixture
def elsewhere(tmp_path_factory):
    """A second temporary folder, which is not the test's own: here things are tried for real.
    To be asked for before `toy`, which would not let it be made."""
    folder = tmp_path_factory.mktemp("elsewhere")
    (folder / "x").write_text("x")
    return folder


@pytest.mark.parametrize("here", ["there", "in its own folder"])
def test_what_is_tried_for_real_outside_the_own_folder_changes_nothing(elsewhere, toy, tmp_path, monkeypatch, here):
    monkeypatch.chdir(elsewhere if here == "there" else tmp_path)
    x, inside = elsewhere / "x", os.open(elsewhere, os.O_RDONLY)
    (tmp_path / "link").symlink_to(x)
    (tmp_path / "own").write_text("own")
    tries = [lambda: x.write_text("y"), lambda: (tmp_path / "link").write_text("y"), x.unlink, lambda: x.chmod(0o777),
             lambda: x.rename(tmp_path / "x"), lambda: shutil.rmtree(elsewhere), lambda: shutil.copy(tmp_path / "own", x),
             lambda: os.unlink("x", dir_fd=inside), lambda: os.open("x", os.O_WRONLY | os.O_TRUNC, dir_fd=inside),
             lambda: os.open("new", WRITE, dir_fd=inside), lambda: sqlite3.connect(elsewhere / "new.db")]
    try:
        for number, attempt in enumerate(tries):
            with pytest.raises(PermissionError, match="would have changed"):
                attempt()
            assert len(toy.refused) == number + 1
        assert [p.name for p in elsewhere.iterdir()] == ["x"] and x.read_text() == "x"
        # And by the same way into the own folder, from wherever the test stands.
        mine = os.open(tmp_path, os.O_RDONLY)
        os.close(os.open("new", WRITE, dir_fd=mine))
        os.close(mine)
        assert (tmp_path / "new").exists() and len(toy.refused) == len(tries)
    finally:
        os.close(inside)
        toy.refused.clear()


def test_a_refusal_that_a_script_swallowed_fails_the_test(_toy_files, tmp_path, elsewhere):
    """"! drawing failed: PermissionError", and on it goes, as if nothing had been tried."""
    with pytest.raises(AssertionError, match="not noticed by the test: .*zz_new"):
        with pytest.MonkeyPatch.context() as patch, installed(_toy_files, tmp_path, patch):
            with contextlib.suppress(Exception):
                (elsewhere / "zz_new").write_text("x")
    assert not (elsewhere / "zz_new").exists() and os.open is guard._real_open


def test_what_a_failed_script_said_is_not_lost(toy, monkeypatch, capsys):
    monkeypatch.setattr("toy.run_script.ROOT", toy.raw)
    (toy.raw / "scripts").mkdir()
    (toy.raw / "scripts" / "bad.py").write_text("print('the reason')\nraise SystemExit(1)\n")
    with pytest.raises(SystemExit):
        toy.run("bad.py")
    assert "the reason" in capsys.readouterr().err


def test_a_server_that_was_not_planted_answers_404_and_reaches_nobody(toy):
    assert requests.get("https://sensisat.org/").status_code == 404


@pytest.mark.parametrize("island", plan.BOXES)
def test_the_plan_and_the_package_mean_the_same_pixels(toy, island):
    """The grid is written out twice on purpose, here and in sensisat/grid.py."""
    _, _, height, width = plan.corner(island)
    transform, shape = grid.for_island(island)
    assert shape == (height, width)
    west, _, _, north = plan.bounds(island, plan.Patch(0, 1, 0, 1))
    assert (transform.c, transform.f) == pytest.approx((west, north), abs=1e-10)


def test_the_area_of_a_patch_is_what_a_map_says():
    """324 pixels of 9.983 m from south to north. From west to east a pixel is 10.0000 m at
    the equator, and at 28.005 N the cosine of the latitude, 0.88291, makes it 8.829 m."""
    assert plan.km2("Gran Canaria", plan.TOWN) == pytest.approx(324 * 9.98316 * 8.8291 / 1e6, rel=1e-4)
