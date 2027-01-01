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

import fnmatch
import os
import shutil
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterable
from pathlib import Path

from .download import fetch

#: The parts of a shapefile, which is one map in several files of the same name, and the indexes
#: that programs put beside them. One left from an older archive would be read with the new map.
SHAPEFILE_PARTS = {".shp", ".shx", ".dbf", ".prj", ".cpg", ".qpj", ".qix", ".sbn", ".sbx", ".idm", ".ind"}


class Unusable(ValueError):
    """An archive that is damaged, or holds no map."""


def named(pattern: str, files: Iterable[Path]) -> list[Path]:
    """Those of these files whose name fits `pattern`, in order, without regard to capitals: a
    map called GC.SHP is there, and `Path.glob` would not find it."""
    return sorted(path for path in files if fnmatch.fnmatchcase(path.name.casefold(), pattern.casefold()))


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

    If one is missing, or is not the one in the archive, it is unpacked. All are unpacked in a
    folder of this run first, and put in place only when each is whole: a damaged archive
    changes nothing, and two programs at once do not meet. What other archives left in the
    folder stays there, so use the paths that this returns and do not search the folder.
    """
    try:
        with zipfile.ZipFile(archive) as zf:
            members = {folder / Path(m.filename).name: m for m in _listed(zf) if wanted(m.filename)}
            other = [path for path, inside in members.items() if not _is(path, inside)]
            if old := [path.name for path in other if path.exists()]:
                print(f"  {archive.name}: unpacking it again, because on disk are other files than in it ({', '.join(old)})")
            folder.mkdir(parents=True, exist_ok=True)
            # Without regard to capitals: for the disk of a Mac, gc.shp and GC.shp are one file.
            names = {path.name.casefold() for path in members}
            maps = {path.stem.casefold() for path in members if path.suffix.lower() == ".shp"}
            with tempfile.TemporaryDirectory(dir=folder, prefix=".unpacking-") as beside:
                for path in other:
                    with zf.open(members[path]) as src, (Path(beside) / path.name).open("wb") as dst:
                        shutil.copyfileobj(src, dst)        # checks the checksum at the end
                for path in folder.iterdir():
                    # Before the new files, so that an interruption cannot leave them together.
                    if (path.stem.casefold() in maps and path.suffix.lower() in SHAPEFILE_PARTS
                            and path.name.casefold() not in names):
                        path.unlink(missing_ok=True)
                for path in other:
                    os.replace(Path(beside) / path.name, path)
            return list(members)
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise Unusable(f"{archive} is damaged ({exc})") from exc


def maps(url: str, archive: Path, folder: Path, name: str = "*.shp", *, quiet: bool = True) -> list[Path]:
    """The maps called `name` of a source that we can download, unpacked in `folder`.

    Downloads only where there is nothing. If somebody deleted the archive and kept the folder,
    the folder is used as it is: the producer may have a newer map under the same address by
    now, and unpacking that one would destroy the only copy of ours. At least one map, or an
    error that says what helps.
    """
    suffix = Path(name).suffix
    kept = named(name, folder.iterdir()) if folder.is_dir() else []
    if not archive.exists() and kept:
        if len(kept) > 1:
            raise ValueError(f"{archive} is missing, and {folder} holds more than one map: "
                             f"{', '.join(path.name for path in kept)}. Put the archive back, or keep only the right one")
        print(f"  {archive.name} is missing: using {kept[0].name}, which was unpacked before")
        return kept
    fetch(url, archive, quiet=quiet)
    # Of a shapefile all the parts are needed, and of a picture only itself.
    try:
        found = named(f"*{suffix}", unpack(archive, folder, lambda inside: suffix == ".shp" or inside.lower().endswith(suffix)))
        if not found:
            raise Unusable(f"{archive} holds no map, a file that ends in {suffix}")
        return found
    except Unusable as exc:
        # With an older map unpacked, deleting the archive alone would bring that one back.
        older = " and ".join(str(path) for path in kept)
        parts = " with the files of the same name" if suffix == ".shp" else ""
        raise Unusable(f"{exc}. Put the right archive there, or " + (
            f"move it away together with what was unpacked before ({older}{parts}), and it is downloaded again"
            if kept else "delete it, and it is downloaded again")) from exc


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
