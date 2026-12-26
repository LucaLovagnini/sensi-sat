"""Layers whose island files are of two builds.

A build replaces the island files of a layer one by one. Stopped halfway, or with an island
that failed, it leaves new files beside old ones, and nothing in an old file says so: it
agrees with its own old statistics. So before the first file of a layer is replaced a record
goes into the layer's folder, and it stays until every island asked for is made and joined.

Meanwhile the islands are not joined: no archipelago file of that layer, no catalogue, no
release. Building other layers goes on as usual.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .catalog import is_local_clutter
from .config import ISLAND_BBOX, RAW, ROOT, ZONES


def path(processed: Path, layer: str) -> Path:
    # The "~" ending keeps it out of the published files (`catalog.is_local_clutter`).
    return processed / layer / "half-made.json~"


def read(processed: Path, layer: str) -> dict | None:
    """The record of a layer: `asked` and `done` islands, and what they are `made_from`."""
    record = path(processed, layer)
    if not record.exists():
        return None
    try:
        state = json.loads(record.read_text())
        return {"made_from": state["made_from"], "asked": list(state["asked"]), "done": list(state["done"])}
    except (OSError, ValueError, KeyError, TypeError):      # cut short: nothing is known to be done
        return {"made_from": None, "asked": sorted(ISLAND_BBOX), "done": []}


def _write(processed: Path, layer: str, state: dict) -> None:
    part = path(processed, layer).with_name("half-made.json.part~")
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_text(json.dumps(state))
    os.replace(part, path(processed, layer))


def made_from() -> dict:
    """The code, and the size and time of every input file."""
    code = hashlib.sha256()
    package = ROOT / "sensisat"
    for file in [ROOT / "scripts" / "build.py", *sorted(package.rglob("*.py")), *sorted(package.rglob("*.json"))]:
        code.update(file.read_bytes())
    # Left out: what a build itself writes there about the inputs, and what a computer does.
    notes = {"manifest.json", "municipality_index.json"}
    inputs = {str(f.relative_to(ROOT)): [f.stat().st_size, f.stat().st_mtime_ns]
              for folder in (RAW, ZONES) for f in sorted(folder.rglob("*"))
              if f.is_file() and f.name not in notes and f.suffix not in (".gfs", ".part")
              and not is_local_clutter(f.name)}
    return {"code": code.hexdigest(), "inputs": inputs}


def changed(before: dict | None, now: dict) -> str | None:
    """What differs, or None. A new input file does not count: a build downloads what is missing."""
    if before is None:
        return "the record of the build, which cannot be read"
    if before["code"] != now["code"]:
        return "the code"
    return next((name for name, seen in before["inputs"].items() if now["inputs"].get(name) != seen), None)


def begin(processed: Path, layer: str, islands: list[str], now: dict) -> None:
    """Call before an island file is replaced, with every island this build was asked for."""
    old = read(processed, layer) or {"made_from": now, "asked": [], "done": []}
    _write(processed, layer, {"made_from": now, "asked": sorted({*old["asked"], *islands}),
                              "done": [] if changed(old["made_from"], now) else old["done"]})


def done(processed: Path, layer: str, island: str) -> None:
    """Call when an island has its new file and its new statistics."""
    state = read(processed, layer)
    _write(processed, layer, {**state, "done": sorted({*state["done"], island})})


def recorded(processed: Path) -> dict[str, list[str]]:
    """Every layer with a record, and the islands it still misses. None missing: only not joined."""
    states = {file.parent.name: read(processed, file.parent.name) for file in processed.glob("*/half-made.json~")}
    return {layer: sorted(set(s["asked"]) - set(s["done"])) for layer, s in sorted(states.items())}


def unfinished(processed: Path) -> dict[str, str]:
    """The layers that must not be joined, each with a sentence that says how to finish it."""
    told = {}
    for layer, missing in recorded(processed).items():
        if missing:
            asked = read(processed, layer)["asked"]
            only = "" if set(asked) == set(ISLAND_BBOX) else "".join(f" --island '{i}'" for i in asked)
            told[layer] = (f"{layer} is half made: {', '.join(missing)} still from an earlier build. Finish it with "
                           f"python scripts/build.py --layer {layer}{only} --no-seam --skip-existing")
    return told
