"""While a test works on the toy archipelago, it can write, move and delete in its own temporary
folder and nowhere else.

Some scripts write beside the code: the pictures of the public page, the documents, a review
sheet. Those folders are not moved to the toy as the data is, because the same scripts also read
there. And one wrong path could empty the working copy, with 13 GB of downloads in it. So Python
itself is asked to tell of every file it opens for writing, moves or deletes, before it does.

Not seen: other programs that a test starts, and what GDAL (the library that writes map files)
writes, whose folders are all moved.
"""

from __future__ import annotations

import errno
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qsl, unquote_to_bytes

_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
#: For each event, which of its arguments are paths that change, and which is the open folder that a
#: relative one starts from.
_CHANGES = {"os.remove": [(0, 1)], "os.rmdir": [(0, 1)], "os.mkdir": [(0, 2)], "os.rename": [(0, 2), (1, 3)],
            "os.symlink": [(1, 2)], "os.link": [(1, 3)], "shutil.rmtree": [(0, 1)]}
#: These change the file behind a link: its rights, its owner, its dates.
_THROUGH_A_LINK = {"os.chmod": (0, 2), "os.chown": (0, 3), "os.utime": (0, 3)}
_real_open = os.open
_state = {"on": False, "installed": False, "mine": "", "attempts": []}


def _opened(number: int) -> str:
    """Where an open file or folder is, by its number."""
    if sys.platform == "darwin":
        import fcntl
        return os.fsdecode(fcntl.fcntl(number, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0"))
    return os.readlink(f"/proc/self/fd/{number}")


def _from(folder: int | None) -> str:
    """The folder that a relative path starts from: an open one, by its number, or the current one."""
    return os.getcwd() if folder is None or folder < 0 else _opened(folder)


def _itself(path: str) -> str:
    """Where a name really is. When it is a link, the link: that is what is moved or deleted. But
    "link/", with a slash at the end, is the folder behind it on macOS."""
    before, name = os.path.split(path)
    return os.path.realpath(path) if name in ("", ".", "..") else os.path.join(os.path.realpath(before), name)


def _holds(folder: str, path: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _allowed(path: str) -> bool:
    """Is this real path, without links, a place that a test may change?"""
    if path == os.devnull or "__pycache__" in path.split(os.sep):
        return True                                         # where Python keeps what it has compiled
    return path != _state["mine"] and _holds(_state["mine"], path)


def _only_reads(address: str, path: str) -> bool:
    """Does this address of a database, which is at `path`, ask for reading alone (`mode=ro`)? One in WAL
    mode, which its bytes 18 and 19 say, does not count: SQLite then makes two files beside it even to read.
    Nor does one whose bytes cannot be read here, or an address with a host, `file://localhost/…`: SQLite
    leaves the host out, and `path` still has it."""
    if address.startswith("file://") and not address.startswith("file:///"):
        return False
    # Another option can make files too: `vfs=unix-dotfile` makes a folder beside the database.
    if set(parse_qsl(address.partition("#")[0].partition("?")[2], keep_blank_values=True)) != {("mode", "ro")}:
        return False
    try:
        with open(path, "rb") as file:
            return 2 not in file.read(20)[18:]
    except OSError:
        return False


def _hook(event: str, args: tuple) -> None:
    if not _state["on"]:
        return
    if event == "open":
        if not args[2] & _WRITES or not isinstance(args[0], (str, bytes, os.PathLike)):
            return                                          # to read, or a file that is open already
        real = [os.path.realpath(os.fsdecode(args[0]))]     # writing goes through a link
    elif event == "os.truncate":
        real = [] if isinstance(args[0], int) else [os.path.realpath(os.fsdecode(args[0]))]
    elif event in _THROUGH_A_LINK:
        path, folder = (args[i] for i in _THROUGH_A_LINK[event])
        # By the number of an open file too: one that was opened to read can still get other rights and dates.
        path = _opened(path) if isinstance(path, int) else os.path.join(_from(folder), os.fsdecode(path))
        # The test's own folder may get them. `shutil.copytree` onto it gives it those of the folder it copies.
        real = [path for path in [os.path.realpath(path)] if path != _state["mine"]]
    elif event == "sqlite3.connect":                        # it makes the file, and others beside it
        # A database in memory is written ":memory:". "file::memory:" is refused outside the test's own
        # folder, because without `uri=True` it is the name of a file.
        name = os.fsdecode(args[0])
        names = [name]
        if name.startswith("file:"):
            # An address, where "%2e" is a point and "%20" a space. Or the name of a file as it stands:
            # without `uri=True`, unless SQLite was built to read addresses always. Python does not say
            # which, so both must be allowed. SQLite makes no folders, so as a name it can only be a
            # file in a folder that is there.
            names = [os.fsdecode(unquote_to_bytes(os.fsencode(name.removeprefix("file:").split("?")[0].split("#")[0])))]
            if _only_reads(name, names[0]):
                names = []                                  # as an address; the name of a file is still judged
            if os.path.isdir(os.path.dirname(name) or "."):
                names.append(name)
        real = [os.path.realpath(name) for name in names if name not in ("", ":memory:")]
    else:
        real = [_itself(os.path.join(_from(args[folder]), os.fsdecode(args[path])))
                for path, folder in _CHANGES.get(event, ())]
        if event == "os.link":                              # one file with two names: writing to one changes both
            real.append(os.path.realpath(os.path.join(_from(args[2]), os.fsdecode(args[0]))))
    if event == "os.mkdir":                                 # one that is there changes nothing: Python then
        real = [path for path in real if not os.path.lexists(path)]     # says so, and many scripts expect it
    for path in real:
        if not _allowed(path):
            _state["attempts"].append(f"{event}: {path}")
            raise PermissionError(errno.EPERM, f"a test on the toy archipelago would have changed it ({event})", path)


def _open(path, flags, mode=0o777, *, dir_fd=None):
    """`os.open`. Of a name inside an open folder Python tells the guard only the name, so a file to
    write in is opened by its whole path."""
    if dir_fd is not None and flags & _WRITES:
        path, dir_fd = os.path.join(_from(dir_fd), os.fsdecode(path)), None
    return _real_open(path, flags, mode, dir_fd=dir_fd)


@contextmanager
def only_its_own_folder(folder: Path):
    """Allows `folder` alone, where install.py also puts what is temporary. Gives the list of what was
    refused. One that is still in it at the end fails the test: many of the scripts catch every
    error, say "failed" and go on. A test that tries on purpose empties it."""
    if not _state["installed"]:
        sys.addaudithook(_hook)                             # for good: Python cannot take one away
        _state["installed"] = True
    _state["mine"] = os.path.realpath(folder)
    _state["on"], _state["attempts"], os.open = True, [], _open
    try:
        yield _state["attempts"]
    finally:
        _state["on"], os.open = False, _real_open
    assert not _state["attempts"], f"refused on the toy, and not noticed by the test: {_state['attempts']}"
