"""A build works in a copy of data/processed, and changes the real folder only at the end.

Working in the folder itself, a build that stopped or failed halfway left islands of two
builds side by side, and nothing in an old file says that it is old. Now data/processed is
as it was until everything asked for is made and checked. Then the changed files move in,
which takes a moment. If that moment is interrupted, a list left in the copy says what was
still to move, and the next build or release finishes it.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
from contextlib import contextmanager
from pathlib import Path


def folder(processed: Path) -> Path:
    """The copy: beside the real folder, so that a move is a rename. Git ignores it."""
    return processed.with_name(processed.name + "-staging")


@contextmanager
def alone(processed: Path):
    """One build or release at a time: `BlockingIOError` if there is another. The system frees
    the lock when the process ends, however it ends. Gives the open file that holds it."""
    held = os.open(processed, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield held
    finally:
        os.close(held)


def _content(root: Path) -> dict[str, str]:
    def digest(path: Path) -> str:
        with path.open("rb") as fh:
            return hashlib.file_digest(fh, "sha1").hexdigest()
    return {str(p.relative_to(root)): digest(p) for p in root.rglob("*") if p.is_file()}


def start(processed: Path) -> dict[str, str]:
    """Make the copy, in place of one left by an earlier build. Returns what the files hold."""
    stage = folder(processed)
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(processed, stage)
    return _content(stage)


def land(processed: Path, before: dict[str, str]) -> list[str]:
    """Move what the build changed into the real folder. `before` is what `start` returned.

    If one of those files has meanwhile changed in the real folder too (a git merge brings new
    statistics, say), nothing is moved, and those files are returned."""
    stage = folder(processed)
    after = _content(stage)
    moved = [name for name in after if after[name] != before.get(name)]
    real = _content(processed)
    if edited := [name for name in moved if real.get(name) != before.get(name)]:
        return edited
    # The statistics and the catalogue last: they describe the rest.
    moved.sort(key=lambda name: (name.startswith("statistics/") or name == "catalog.json", name))
    swap = _list(processed)
    part = swap.with_suffix(".part")
    part.write_text(json.dumps({"gone": sorted(set(before) - set(after)), "moved": moved}))
    os.sync()                                       # the files themselves, before the list that trusts them
    os.replace(part, swap)
    complete(processed)
    return []


def _list(processed: Path) -> Path:
    return folder(processed) / "to-move.json"


def complete(processed: Path) -> bool:
    """Do the moves on the list, or those that are left of them. False if there is no list."""
    swap = _list(processed)
    if not swap.exists():
        return False
    names = json.loads(swap.read_text())
    for name in names["gone"]:
        (processed / name).unlink(missing_ok=True)
    for name in names["moved"]:
        if (folder(processed) / name).exists():     # if not, it was moved before the interruption
            (processed / name).parent.mkdir(parents=True, exist_ok=True)
            os.replace(folder(processed) / name, processed / name)
    os.sync()
    swap.unlink()
    shutil.rmtree(folder(processed))
    return True
