"""Downloads: a file on disk is whole, and the record says which file it is."""

from __future__ import annotations

import hashlib
import json

import pytest
import requests

from sensisat import download

URL = "https://example.org/map.tif"
BODY = b"0123456789" * 30


@pytest.fixture
def online(toy):
    toy.server.files[URL] = BODY
    return toy


def test_a_file_is_downloaded_once_and_recorded(online, capsys):
    path = online.raw / "somewhere" / "map.tif"
    first = download.fetch(URL, path)
    assert path.read_bytes() == BODY and first.bytes == 300
    assert first.sha256 == hashlib.sha256(BODY).hexdigest()
    assert "map.tif" in capsys.readouterr().out
    assert json.loads(download.MANIFEST.read_text())[URL] == {
        "url": URL, "path": "data/raw/somewhere/map.tif", "bytes": 300, "sha256": first.sha256,
        "downloaded_at": first.downloaded_at}

    assert download.fetch(URL, path, quiet=True) == first
    assert online.server.downloads() == [URL]
    online.server.files[URL] = b"a newer one"
    assert download.fetch(URL, path, quiet=True, force=True).bytes == 11
    assert path.read_bytes() == b"a newer one"


def test_a_download_that_breaks_leaves_no_file_to_trust(online):
    path = online.raw / "map.tif"
    online.server.breaks[URL] = 100
    with pytest.raises(requests.ConnectionError):
        download.fetch(URL, path, quiet=True)
    assert not path.exists() and not download.MANIFEST.exists()

    online.server.breaks.clear()
    assert download.fetch(URL, path, quiet=True).bytes == 300
    assert [p.name for p in online.raw.iterdir() if p.name.startswith("map")] == ["map.tif"]


def test_the_record_of_downloads_is_whole_after_a_write_that_stops(online, monkeypatch):
    """A record cut in the middle stops every later run, which cannot read it."""
    from pathlib import Path
    download.fetch(URL, online.raw / "map.tif", quiet=True)
    before, write = download.MANIFEST.read_text(), Path.write_text

    def half(self, text, *args, **kwargs):
        write(self, text[:len(text) // 2])
        raise KeyboardInterrupt
    online.server.files[URL] = b"a newer one"
    with monkeypatch.context() as broken:
        broken.setattr(Path, "write_text", half)
        with pytest.raises(KeyboardInterrupt):
            download.fetch(URL, online.raw / "map.tif", quiet=True, force=True)
    assert download.MANIFEST.read_text() == before


def test_an_error_page_is_not_saved_as_the_file(online):
    with pytest.raises(requests.HTTPError, match="404"):
        download.fetch(URL + "x", online.raw / "map.tif", quiet=True)
    assert not (online.raw / "map.tif").exists()


def test_a_file_that_is_not_the_recorded_one_is_recorded_as_what_it_is(online):
    """One put there by hand, or changed since."""
    path = online.raw / "map.tif"
    path.write_bytes(b"by hand")
    asset = download.fetch(URL, path, quiet=True)
    assert (asset.bytes, asset.sha256) == (7, hashlib.sha256(b"by hand").hexdigest())
    assert online.server.asked == []


def test_a_question_about_a_file_does_not_download_it(online):
    assert download.head(URL) == (200, 300)
    assert download.head(URL + "x") == (404, 9)
    online.server.down = True
    assert download.head(URL) == (0, None)
    assert online.server.downloads() == []


def test_the_table_of_downloads_is_in_mebibytes(online):
    """A MiB is 1,048,576 bytes; 1.5 of them are 1,572,864."""
    assert list(download.manifest_table().columns) == ["path", "bytes", "MiB", "sha256", "downloaded_at", "url"]
    online.server.files["https://example.org/a.tif"] = b"x" * 1_572_864
    download.fetch(URL, online.raw / "z.tif", quiet=True)
    download.fetch("https://example.org/a.tif", online.raw / "a.tif", quiet=True)
    table = download.manifest_table()
    assert table["path"].tolist() == ["data/raw/a.tif", "data/raw/z.tif"] and table["MiB"].tolist() == [1.5, 0.0]
