"""Sources that come as an archive (a zip file): what lies unpacked beside one is what is in it.

An archive is unpacked once. When somebody puts a newer one in its place, the files on disk are
still those of the old one, and they look the same from outside: the build went on with the old
survey, and nothing said so (issue #127).

So nothing here trusts a file because it is there. Every zip file holds a list of what is in it,
with the length and a checksum (CRC-32, a short number computed from the content) of each file.
The files on disk are compared with that list each time they are asked for. It needs no record of
what was unpacked when, so a folder from before this check is compared like any other, and a file
cut short by an interruption is found too. It costs little: 0.1 s for the largest crop map.
"""

from __future__ import annotations

import os
import shutil
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path

#: The parts of a shapefile, which is one map in several files of the same name, and the indexes
#: that programs put beside them. One left from an older archive would be read with the new map.
SHAPEFILE_PARTS = {".shp", ".shx", ".dbf", ".prj", ".cpg", ".qpj", ".qix", ".sbn", ".sbx", ".idm", ".ind"}


def _crc(path: Path) -> int:
    crc = 0
    with path.open("rb") as fh:
        while block := fh.read(1 << 20):
            crc = zlib.crc32(block, crc)
    return crc


def _is(path: Path, inside: zipfile.ZipInfo) -> bool:
    """Is the file on disk the one in the archive?"""
    return path.is_file() and path.stat().st_size == inside.file_size and _crc(path) == inside.CRC


def _listed(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """The files in an archive, without the folders and what macOS adds to the archives it makes."""
    return [m for m in zf.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/")]


def unpack(archive: Path, folder: Path, wanted: Callable[[str], bool] = lambda name: True) -> list[Path]:
    """The files of an archive, in `folder`, without the folders inside the archive.

    A file that is missing, or is not the one in the archive, is unpacked. Each is written under
    another name until it is whole. What other archives left in the folder stays there, so use the
    paths that this returns and do not search the folder.
    """
    try:
        with zipfile.ZipFile(archive) as zf:
            members = {folder / Path(m.filename).name: m for m in _listed(zf) if wanted(m.filename)}
            other = [path for path, inside in members.items() if not _is(path, inside)]
            if old := [path.name for path in other if path.exists()]:
                print(f"  {archive.name}: unpacking it again, because on disk are other files than in it ({', '.join(old)})")
            folder.mkdir(parents=True, exist_ok=True)
            maps = {path.stem for path in members if path.suffix.lower() == ".shp"}
            for path in folder.iterdir():
                # Before the new files, so that an interruption cannot leave them together.
                if path.stem in maps and path.suffix.lower() in SHAPEFILE_PARTS and path not in members:
                    path.unlink()
            for path in other:
                part = path.with_name(path.name + ".part")
                with zf.open(members[path]) as src, part.open("wb") as dst:
                    shutil.copyfileobj(src, dst)            # checks the checksum at the end
                os.replace(part, path)
            return list(members)
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise ValueError(f"{archive} is damaged ({exc}): delete it, and it is downloaded again") from exc


def check(archive: Path, folder: Path) -> None:
    """Stop if `folder`, which somebody unpacked by hand, is not what is in the archive.

    For the sources behind a login, or in a compression that Python cannot read. Without the
    archive there is nothing to compare, and the folder is the source.
    """
    if not archive.exists():
        return
    try:
        with zipfile.ZipFile(archive) as zf:
            other = [m.filename for m in _listed(zf) if not _is(folder / m.filename, m)]
    except zipfile.BadZipFile as exc:
        raise ValueError(f"{archive} is damaged ({exc}): download it again") from exc
    if other:
        raise ValueError(f"{folder} is not what is in {archive}: {other[0]} is missing or another file"
                         f"{f', and {len(other) - 1} more' if other[1:] else ''}. Unpack the archive there again, "
                         "or put back the one that was unpacked")
