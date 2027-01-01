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


class Edited(Exception):
    """A file the build made has also been changed in the real folder, by something else."""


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


def _digest(path: Path) -> str | None:
    if not path.exists():
        return None
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha1").hexdigest()


def _content(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): _digest(p) for p in root.rglob("*") if p.is_file()}


def start(processed: Path) -> dict[str, str]:
    """Make the copy, in place of one left by an earlier build. Returns what the files hold."""
    stage = folder(processed)
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(processed, stage)
    return _content(stage)


def land(processed: Path, before: dict[str, str]) -> None:
    """Move what the build changed into the real folder. `before` is what `start` returned.

    `Edited` if one of those files has meanwhile changed in the real folder too (a git merge
    brings new statistics, say): nothing is moved then."""
    stage = folder(processed)
    after = _content(stage)
    moved = [name for name in after if after[name] != before.get(name)]
    if edited := [name for name in moved if _digest(processed / name) != before.get(name)]:
        raise Edited(f"{', '.join(edited)} changed in {processed} while the build ran, so nothing was moved. "
                     "Build again")
    # The statistics and the catalogue last: they describe the rest.
    moved.sort(key=lambda name: (name.startswith("statistics/") or name == "catalog.json", name))
    swap = to_move(processed)
    part = swap.with_suffix(".part")
    part.write_text(json.dumps({"gone": sorted(set(before) - set(after)), "moved": {name: [before.get(name), after[name]] for name in moved}}))
    os.sync()                                       # the files themselves, before the list that trusts them
    os.replace(part, swap)
    complete(processed)


def to_move(processed: Path) -> Path:
    """The list of moves. While it is there, the copy holds files that exist nowhere else."""
    return folder(processed) / "to-move.json"


def _same_build(names: dict) -> str:
    """The build to run again. The layers are a help to remember which one it was, and not the whole
    answer: numbers can change without a map, and the catalogue has files in every layer's folder."""
    layers = sorted({name.split("/")[0] for name in names["moved"] if name.endswith(".tif")})
    return f"run the same build again ({'its maps are of ' + ', '.join(layers) if layers else 'no map was in it'})"


def complete(processed: Path) -> bool:
    """Do the moves on the list, or those that are left of them. False if there is no list."""
    swap = to_move(processed)
    if not swap.exists():
        return False
    names = json.loads(swap.read_text())
    if not all(isinstance(contents, list) for contents in names["moved"].values()):
        raise Edited(f"{folder(processed)} is from a build of an older version, interrupted while its files moved: "
                     f"move that folder somewhere else and {_same_build(names)}. "
                     "Keep it until that has worked: a layer whose source is gone cannot be built")
    # A file that is no longer in the copy was moved before the interruption. Those have their
    # new content in the real folder, and those that are left the old one, or someone changed them.
    left = [name for name in names["moved"] if (folder(processed) / name).exists()]
    if edited := [name for name, (old, new) in names["moved"].items()
                  if _digest(processed / name) != (old if name in left else new)]:
        raise Edited(f"a build was interrupted while its files moved into {processed}, and {', '.join(edited)} "
                     f"changed there since. Move {folder(processed)} somewhere else and {_same_build(names)}. "
                     "Keep it until that has worked: it can hold the only copy of files that were still to move, "
                     "and a layer whose source is gone cannot be built")
    for name in names["gone"]:
        (processed / name).unlink(missing_ok=True)
    for name in left:
        (processed / name).parent.mkdir(parents=True, exist_ok=True)
        os.replace(folder(processed) / name, processed / name)
    os.sync()
    swap.unlink()
    shutil.rmtree(folder(processed))
    return True
