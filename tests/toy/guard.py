"""While a test works on the toy archipelago, nothing in the repository can be written.

Some scripts write beside the code: the pictures of the public page, the documents, a review
sheet. Those folders are not moved to the toy as the data is, because the same scripts also read
there. So Python itself is asked to tell of every file it opens for writing, moves or deletes, and
one inside the repository is refused. Not seen: other programs that a test starts, and what GDAL
(the library that writes map files) writes, whose folders are all moved.
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager

from sensisat.config import ROOT

_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_CHANGES = {"os.rename": 2, "os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.truncate": 1, "os.link": 2, "os.symlink": 2}
_state = {"on": False, "installed": False}


def _refused(path) -> bool:
    if not isinstance(path, (str, bytes, os.PathLike)):
        return False                                        # an open file, by its number
    path = os.path.abspath(os.fsdecode(path))
    # Python keeps what it has compiled beside the code.
    return path.startswith(f"{ROOT}{os.sep}") and "__pycache__" not in path


def _hook(event: str, args: tuple) -> None:
    if not _state["on"]:
        return
    if event == "open":
        paths = args[:1] if args[2] & _WRITES else ()
    else:
        paths = args[:_CHANGES.get(event, 0)]
    for path in paths:
        if _refused(path):
            raise PermissionError(f"a test on the toy archipelago would have changed {os.fsdecode(path)} ({event})")


@contextmanager
def repository_is_read_only():
    if not _state["installed"]:
        sys.addaudithook(_hook)                             # for good: Python cannot take one away
        _state["installed"] = True
    _state["on"] = True
    try:
        yield
    finally:
        _state["on"] = False
