"""What lies unpacked beside an archive is what is in it (issue #127)."""

from __future__ import annotations

import shutil

import pytest
from toy.make import _zip

from sensisat import archives

MAP = {"map.shp": b"outlines", "map.dbf": b"names", "map.cpg": b"UTF-8"}


@pytest.fixture
def place(tmp_path):
    """An archive in the folder it is unpacked into, as the protected areas are."""
    (tmp_path / "map.zip").write_bytes(_zip(MAP))
    return tmp_path / "map.zip", tmp_path


def on_disk_files(folder) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file() and p.suffix != ".zip"}


def on_disk(folder) -> dict[str, bytes]:
    """Nothing but files may be left behind, so a folder among them is an error."""
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.suffix != ".zip"}


def test_what_is_already_there_is_not_written_again(place):
    archive, folder = place
    assert archives.unpack(archive, folder) == [folder / name for name in MAP]
    times = {p: p.stat().st_mtime_ns for p in folder.iterdir()}
    archives.unpack(archive, folder)
    assert {p: p.stat().st_mtime_ns for p in folder.iterdir()} == times


def test_a_folder_that_was_unpacked_before_is_compared_and_not_trusted(place, capsys):
    """Nothing says from which archive it came. One file is right, one is of the same length with
    other content, and one is cut short."""
    archive, folder = place
    (folder / "map.shp").write_bytes(b"outlines")
    (folder / "map.dbf").write_bytes(b"NAMES")
    (folder / "map.cpg").write_bytes(b"UT")
    kept = (folder / "map.shp").stat().st_ino
    archives.unpack(archive, folder)
    assert on_disk(folder) == MAP and (folder / "map.shp").stat().st_ino == kept
    assert "map.zip: unpacking it again" in (said := capsys.readouterr().out) and "(map.dbf, map.cpg)" in said


def test_a_part_of_the_old_map_is_not_read_with_the_new_one(place):
    """The old one said how its letters are written, and the new one does not. The archive and
    what has another name are not ours to take away."""
    archive, folder = place
    archives.unpack(archive, folder)
    (folder / "other.cpg").write_bytes(b"-")
    (folder / "map.pdf").write_bytes(b"-")
    archive.write_bytes(_zip({"map.shp": b"new outlines", "map.dbf": b"new names"}))
    archives.unpack(archive, folder)
    assert on_disk(folder) == {"map.shp": b"new outlines", "map.dbf": b"new names", "other.cpg": b"-", "map.pdf": b"-"}
    assert archive.exists()


@pytest.mark.parametrize("after", [0, 1, 2])
def test_an_interruption_is_repaired_by_the_next_run(place, monkeypatch, after):
    """Stopped in the first file, the second or the third, over an older map that is whole."""
    archive, folder = place
    for name in MAP:
        (folder / name).write_bytes(b"old")
    done, copy = [], shutil.copyfileobj

    def stopped(src, dst):
        if len(done) == after:
            dst.write(src.read(2))
            raise KeyboardInterrupt
        done.append(copy(src, dst))
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(shutil, "copyfileobj", stopped)
        archives.unpack(archive, folder)
    half = on_disk(folder)
    assert all(half[name] in (b"old", MAP[name]) for name in MAP)           # never a half file under its name
    archives.unpack(archive, folder)
    assert {name: on_disk(folder)[name] for name in MAP} == MAP


def test_only_what_is_wanted_is_unpacked_and_folders_inside_are_left_out(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(_zip({"deep/down/map.tif": b"map", "readme.pdf": b"-", "__MACOSX/deep/down/._map.tif": b"-"}))
    found = archives.unpack(archive, tmp_path / "here", lambda name: name.endswith(".tif"))
    assert found == [tmp_path / "here" / "map.tif"] and on_disk(tmp_path / "here") == {"map.tif": b"map"}


@pytest.mark.parametrize("how", ["not a zip file", "a byte changed"])
def test_a_damaged_archive_is_named_and_what_was_unpacked_stays(place, how):
    archive, folder = place
    (folder / "map.shp").write_bytes(b"old")
    body = bytearray(_zip({"map.shp": bytes(range(256)) * 20}))
    body[45] ^= 0xFF                                                        # in the content of the file
    archive.write_bytes(b"<html>" if how == "not a zip file" else bytes(body))
    with pytest.raises(ValueError, match="map.zip is damaged"):
        archives.unpack(archive, folder)
    assert (folder / "map.shp").read_bytes() == b"old"


def test_what_a_person_unpacked_is_compared_and_never_changed(tmp_path):
    archive, folder = tmp_path / "order.zip", tmp_path / "order"
    (folder / "in").mkdir(parents=True)
    (folder / "in" / "a.tif").write_bytes(b"a")
    archives.check(archive, folder)                                         # no archive, nothing to compare
    archive.write_bytes(_zip({"in/a.tif": b"a"}))
    archives.check(archive, folder)
    archive.write_bytes(_zip({"in/a.tif": b"b", "in/new.tif": b"n"}))
    with pytest.raises(ValueError, match=r"order is not what is in .*order.zip: in/a.tif is .*, and 1 more\. Unpack"):
        archives.check(archive, folder)
    assert (folder / "in" / "a.tif").read_bytes() == b"a" and len(list((folder / "in").iterdir())) == 1
    archive.write_bytes(b"<html>")
    with pytest.raises(ValueError, match="order.zip is damaged"):
        archives.check(archive, folder)


def test_a_second_file_that_is_damaged_leaves_the_old_map_whole(place):
    """The new outlines beside the old names would be read as one map."""
    archive, folder = place
    archives.unpack(archive, folder)
    body = bytearray(_zip({"map.shp": b"new outlines", "map.dbf": bytes(range(256)) * 20}))
    body[body.index(b"map.dbf") + 60] ^= 0xFF
    archive.write_bytes(bytes(body))
    with pytest.raises(ValueError, match="map.zip is damaged"):
        archives.unpack(archive, folder)
    assert on_disk(folder) == MAP


def test_two_programs_at_once_both_end_with_the_map(place, monkeypatch):
    """The second one starts and ends while the first is in the middle of a file."""
    archive, folder = place
    (folder / "map.cpg").write_bytes(b"old")
    copy, started = shutil.copyfileobj, []

    def meanwhile(src, dst):
        if not started:
            started.append(True)
            assert archives.unpack(archive, folder) and on_disk_files(folder) == MAP
        copy(src, dst)
    monkeypatch.setattr(shutil, "copyfileobj", meanwhile)
    archives.unpack(archive, folder)
    assert on_disk(folder) == MAP


def test_an_interruption_between_two_files_is_repaired_by_the_next_run(place, monkeypatch):
    archive, folder = place
    for name in MAP:
        (folder / name).write_bytes(b"old")
    replace, done = archives.os.replace, []

    def stopped(source, target):
        if done:
            raise KeyboardInterrupt
        done.append(replace(source, target))
    with monkeypatch.context() as during, pytest.raises(KeyboardInterrupt):
        during.setattr(archives.os, "replace", stopped)
        archives.unpack(archive, folder)
    archives.unpack(archive, folder)
    assert on_disk(folder) == MAP


@pytest.mark.parametrize("newer", [False, True])
@pytest.mark.parametrize("capitals", [str.upper, lambda name: name.replace("shp", "SHP")])
def test_a_name_in_other_capitals_is_not_taken_for_an_old_file(place, newer, capitals):
    """The disk of a Mac finds map.SHP under the name map.shp. It was deleted as a leftover."""
    archive, folder = place
    for name, body in MAP.items():
        (folder / capitals(name)).write_bytes(b"old" if newer else body)
    found = archives.unpack(archive, folder)
    assert {path.name: path.read_bytes() for path in found} == MAP


def test_a_download_fills_only_an_empty_place(toy, capsys):
    url, archive, folder = "https://example.org/map.zip", toy.raw / "x" / "map.zip", toy.raw / "x"
    toy.server.files[url] = _zip(MAP)
    assert archives.maps(url, archive, folder) == [folder / "map.shp"] and on_disk(folder) == MAP
    archive.unlink()
    toy.server.files[url] = _zip({"map.shp": b"of today"})
    assert archives.maps(url, archive, folder) == [folder / "map.shp"]
    assert on_disk(folder) == MAP and not archive.exists() and toy.server.downloads() == [url]
    assert "map.zip is missing: using map.shp" in capsys.readouterr().out
    (folder / "older.shp").write_bytes(b"-")
    with pytest.raises(ValueError, match="map.zip is missing, and .* more than one map: map.shp, older.shp"):
        archives.maps(url, archive, folder)


URL = "https://example.org/map.zip"


@pytest.mark.parametrize("body, trouble", [(b"<html>", "is damaged"), (_zip({"readme.txt": b"-"}), "holds no map")],
                         ids=["damaged", "without a map"])
def test_what_an_unusable_archive_asks_for_is_what_helps(toy, body, trouble):
    """It said "delete it, and it is downloaded again". With an older map unpacked that was not
    so: without the archive, the build went on with the old map."""
    folder = toy.raw / "x"
    archive = folder / "map.zip"
    toy.server.files[URL] = body
    with pytest.raises(ValueError, match=f"map.zip {trouble}.*Put the right archive there, or delete it, and"):
        archives.maps(URL, archive, folder)
    archive.unlink()
    toy.server.files[URL] = _zip(MAP)
    archives.maps(URL, archive, folder)

    archive.write_bytes(body)
    with pytest.raises(ValueError, match=f"{trouble}.*or move it away together with .*map.shp with the files of the") as told:
        archives.maps(URL, archive, folder)
    assert "delete" not in str(told.value)
    (toy.raw / "away").mkdir()
    for path in folder.glob("map.*"):
        path.replace(toy.raw / "away" / path.name)
    toy.server.files[URL] = _zip({"map.shp": b"of today"})
    assert archives.maps(URL, archive, folder)[0].read_bytes() == b"of today"


def test_a_map_in_capitals_is_not_an_empty_place(toy):
    """`glob("*.shp")` does not find MAP.SHP, so a download took the place of the only copy."""
    folder = toy.raw / "x"
    folder.mkdir()
    (folder / "MAP.SHP").write_bytes(b"ours")
    toy.server.files[URL] = _zip({"MAP.SHP": b"of today"})
    assert archives.maps(URL, folder / "map.zip", folder) == [folder / "MAP.SHP"]
    assert (folder / "MAP.SHP").read_bytes() == b"ours" and toy.server.asked == []
