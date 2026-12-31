"""The name of the published data, for a paper to cite: `2026-12-25`.

It is the day the data was made. It changes when a published map file or statistic does, and
not when only the page, or the wording of the catalogue, changes. The statistics hold a few
sentences too, the caveats of a layer: another wording there is another name, because the file a
paper cites is another one. `scripts/build.py` gives the
name, so nobody has to remember it: `statistics/version.json` holds the name and the SHA-256
digest (a fingerprint of a file's bytes) of everything it stands for, and a build that finds
other digests writes today's date. A test and `scripts/publish.py` refuse data that is not what
the name stands for, and `scripts/upload_r2.py` a name that is already online with other data.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from pathlib import Path

from .config import PROCESSED
from .layers import LAYERS

#: Beside the numbers it names. Tracked in git and published with them, so that whoever
#: downloads a file can check that it is the one a paper cites.
RECORD = "statistics/version.json"
STATISTICS = ("statistics/layers.json", "statistics/seam.json")
#: A day, and `-2` after it for a second version of the same day. The checks on the Spanish page
#: read it as a date; with `.2` they see a decimal point, and with a letter another sentence.
NAME = re.compile(r"\d{4}-\d{2}-\d{2}(-([2-9]|[1-9]\d+))?")


def contents() -> list[str]:
    """What a version stands for: the map file of each layer, and the statistics."""
    return sorted([*(f"{name}/{spec.mosaic_name}.tif" for name, spec in LAYERS.items()), *STATISTICS])


def digest(path: Path) -> str:
    with Path(path).open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _digests(processed: Path) -> dict[str, str]:
    return {name: digest(processed / name) for name in contents() if (processed / name).exists()}


def read(processed: Path = PROCESSED) -> dict:
    path = Path(processed) / RECORD
    return json.loads(path.read_text()) if path.exists() else {}


def name(processed: Path = PROCESSED) -> str | None:
    return read(processed).get("version")


def renew(processed: Path, wanted: str | None = None) -> bool:
    """Name the data in `processed`: as it was if it is the same, otherwise `wanted`, or today.
    True if the record changed."""
    record = read(processed)
    files = _digests(Path(processed))
    if files == record.get("files") and wanted in (None, record["version"]):
        return False
    if wanted and not NAME.fullmatch(wanted):
        raise ValueError(f"{wanted!r} is not a day like 2026-12-25, or 2026-12-25-2")
    new = wanted or datetime.date.today().isoformat()
    (Path(processed) / RECORD).write_text(json.dumps({"version": new, "files": files}, indent=2) + "\n")
    print(f"  the data has a new version name: {new} (before: {record.get('version', 'none')})")
    return True


def problems(processed: Path = PROCESSED) -> list[str]:
    """Why the data in `processed` is not the version its record names. A clone without the
    map files checks what it has: the statistics, which are in git, and the names of the files."""
    recorded, named = read(processed).get("files", {}), name(processed)
    said = {n: json.loads((Path(processed) / n).read_text()).get("version")
            for n in ("catalog.json", *(f"{layer}/collection.json" for layer in LAYERS))
            if (Path(processed) / n).exists()}          # not in git: a merge can leave an old one
    here = _digests(Path(processed))
    return [f"{n} is not in {RECORD}" for n in contents() if n not in recorded] + \
           [f"{n} is in {RECORD} and is not published" for n in recorded if n not in contents()] + \
           [f"{n} is missing" for n in STATISTICS if n not in here] + \
           [f"{n} has changed" for n in here if n in recorded and here[n] != recorded[n]] + \
           [f"{n} says version {version}, not {named}" for n, version in said.items() if version != named]
