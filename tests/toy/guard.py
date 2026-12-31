"""While a test works on the toy archipelago, nothing in the repository can be written.

Some scripts write beside the code: the pictures of the public page, the documents, a review
sheet. Those folders are not moved to the toy as the data is, because the same scripts also read
there. So Python itself is asked to tell of every file it opens for writing, moves or deletes, and
one inside the repository is refused. Not seen: other programs that a test starts, and what GDAL
(the library that writes map files) writes, whose folders are all moved.
"""

from __future__ import annotations

import errno
import os
import sys
from contextlib import contextmanager

from sensisat.config import ROOT

_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
#: For each event, which of its arguments are paths that change, and where the open folder is that a
#: relative one starts from (-1 there: the current folder). A link changes only the place it is put in.
_CHANGES = {"os.remove": [(0, 1)], "os.rmdir": [(0, 1)], "os.mkdir": [(0, 2)], "os.truncate": [(0, None)],
            "os.rename": [(0, 2), (1, 3)], "os.link": [(1, 3)], "os.symlink": [(1, 2)],
            # It deletes by names inside open folders, which say nothing. This one says which folder.
            "shutil.rmtree": [(0, 1)]}
_state = {"on": False, "installed": False, "attempts": []}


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
        paths = [args[path] for path, folder in _CHANGES.get(event, ())
                 if folder is None or args[folder] in (None, -1) or os.path.isabs(args[path])]
    for path in paths:
        if _refused(path):
            _state["attempts"].append(f"{event}: {os.fsdecode(path)}")
            raise PermissionError(errno.EPERM, f"a test on the toy archipelago would have changed it ({event})",
                                  os.fsdecode(path))


@contextmanager
def repository_is_read_only():
    """Gives the list of what was refused. One that is still in it at the end fails the test: many of
    the scripts catch every error, say "failed" and go on. A test that tries on purpose empties it."""
    if not _state["installed"]:
        sys.addaudithook(_hook)                             # for good: Python cannot take one away
        _state["installed"] = True
    _state["on"], _state["attempts"] = True, []
    try:
        yield _state["attempts"]
    finally:
        _state["on"] = False
    assert not _state["attempts"], f"refused on the toy, and not noticed by the test: {_state['attempts']}"
