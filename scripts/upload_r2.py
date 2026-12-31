"""Upload dist/data/ to the R2 bucket that serves the rasters.

    python scripts/upload_r2.py                 # only what changed
    python scripts/upload_r2.py --force         # everything
    python scripts/upload_r2.py --bucket NAME

**Why this exists at all.** Cloudflare's Workers Assets platform ignores the `Range`
header, and a Cloud-Optimized GeoTIFF is defined by being read in slices — so the
rasters cannot live beside the shell. They go to R2, which honours ranges at the
storage layer, and the shell keeps going to Workers Assets. `publish.py` writes the
two trees; this uploads one of them.

**Only what changed, because most runs change nothing.** The rasters are immutable
and a typical deploy touches only the shell. Every uploaded object's SHA-256 is
recorded in `.r2-manifest.json` (gitignored, one per clone) and compared on the next
run, so a no-op upload costs one hash of each file and no network at all. The record keeps
the files that a release no longer has, because they stay on the server: maps already open
and papers go on asking for them, and going back to the release before needs them.

**What went online is kept** in `releases/` (gitignored), without the map files. Going back
is uploading that copy again: docs/viewer.md §7.

**`--remote` is not optional.** `wrangler r2 object put` defaults to a LOCAL
simulated bucket and prints "Upload complete" either way. Eight uploads went into a
directory on this laptop before `bucket info` reading `object_count: 0` gave it away
(2026-09-24). Every call here passes `--remote`.

A bulk `aws s3 sync` against R2's S3-compatible endpoint would be faster, but it
needs an R2 API token created in the dashboard; this needs nothing beyond the
wrangler login that deploys the site.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import data_version  # noqa: E402
from sensisat.config import ROOT  # noqa: E402
from sensisat.data_version import digest  # noqa: E402

DATA = ROOT / "dist" / "data"
RELEASES = ROOT / "releases"
MANIFEST = ROOT / ".r2-manifest.json"
BUCKET = "sensisat-data"
#: A line of the record: the index.json that an upload was sending when it stopped, which may have arrived.
SENDING = "index.json, being sent"

#: Served content types. R2 does not guess, and a .tif sent as application/octet-stream
#: still decodes, but the catalogue and index must be JSON or the viewer's fetch fails.
CONTENT_TYPES = {".tif": "image/tiff", ".json": "application/json",
                 ".csv": "text/csv", ".txt": "text/plain"}



def caching(path: Path) -> str:
    """How long a browser may keep the file without asking (guardrail G4, docs/design/scaling.md).

    A map file never changes under its name, so for a year. Everything else keeps its name and
    changes: `no-cache` means that the browser asks at every visit, and gets the file again only
    if it is another one. Without a word from us each browser chose a time of its own."""
    return "public, max-age=31536000, immutable" if path.suffix == ".tif" else "no-cache"


def online_md5(key: str) -> str | None:
    """The MD5 digest of a file on the live server, which R2 gives as its ETag. None if it is not there."""
    from prune_r2 import head
    answer = head(key)
    return None if answer is None else answer["ETag"].removeprefix("W/").strip('"')


def online_text(key: str) -> str | None:
    """A JSON file, as the live server has it. None if it is not there."""
    from prune_r2 import LIVE, _get
    try:
        return _get(f"{LIVE}/{key}?asked={time.time_ns()}")
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


def ask_about_unrecorded(files: dict[str, str], recorded: dict[str, str], assets: list[str]) -> None:
    """Add to `recorded` what must never be replaced, or must be there, and the record does not
    know: another clone has no record, and an interrupted upload takes keys out. One question at a
    time, and in the usual case only about the files with a new name: a version whose own record
    is not online is a new one, and the rest of its files are not asked about."""
    for key in sorted({*files, *assets}, key=lambda key: (not _is_version_record(key), key)):
        known = key in recorded and not recorded[key].startswith("md5 ")       # that one had no file here
        kept = _is_version_record(key) or _version_of(key) in closed_versions(recorded)
        if known or not (key.endswith(".tif") or kept):
            continue
        recorded.pop(key, None)
        if there := online_md5(key):
            here = DATA / key
            same = here.exists() and hashlib.md5(here.read_bytes()).hexdigest() == there
            recorded[key] = files[key] if same else f"md5 {there}"


def _version_of(key: str) -> str | None:
    return key.split("/")[1] if key.startswith("versions/") else None


def _record_of(version: str) -> str:
    return f"versions/{version}/{data_version.RECORD}"


def _is_version_record(key: str) -> bool:
    return key.startswith("versions/") and key == _record_of(_version_of(key))


#: What index.json says in words only. The map does not read them.
_WORDS = {"title", "measure", "sources"}


def numbers_of(text: str) -> dict:
    """What a reader can cite from an index.json or a file of the catalogue, dates too: not its
    words, which may change. A description holds numbers too.

    Of an index.json it is everything but the words, also what is added to it one day. The pages read the
    copy in the folder of the version (viewer/app.js), which stays as it was first sent: something
    new for the map would never reach it there, while the map on this computer had it."""
    content = json.loads(text)
    if "layers" in content:
        return {**content, "layers": {name: {key: value for key, value in layer.items() if key not in _WORDS}
                                      for name, layer in content["layers"].items()}}
    about = content.get("properties", {})
    said = [content.get("description"), about.get("description"), about.get("processing:lineage")]
    return {"statistics": about.get("sensisat:statistics"), "extent": content.get("extent"),
            "dates": [about.get("start_datetime"), about.get("end_datetime")], "said": [re.findall(r"\d+(?:[.,]\d+)*", s or "") for s in said]}


def _has_other_numbers(key: str) -> bool:
    """Would the file say another number than the one that is online?"""
    return "statistics" not in key.split("/") and numbers_of(online_text(key)) != numbers_of((DATA / key).read_text())


def closed_versions(recorded: dict[str, str]) -> set[str]:
    """The versions that are online whole, and so never change again: `version.json` is sent after all
    the other files of its folder. Until it is there nobody could cite the version, and what an
    interrupted upload left of it may be other data. Those files are replaced."""
    return {_version_of(key) for key in recorded if _is_version_record(key)}


def write_record(recorded: dict[str, str]) -> None:
    """At once or not at all: an interruption must not leave half a record."""
    part = MANIFEST.with_name(MANIFEST.name + ".part")
    part.write_text(json.dumps(recorded, indent=1, sort_keys=True))
    part.replace(MANIFEST)


def refusals(files: dict[str, str], recorded: dict[str, str], assets: list[str]) -> list[str]:
    """Why these files must not go online. `files` and `recorded` are {key: digest}: what would
    be sent, and what the server holds. `assets` are the map files that index.json names."""
    changed = [key for key in files if key in recorded and files[key] != recorded[key]]
    why = [f"{key} is online with other contents, which open maps and papers go on reading. "
           "Give the new file a new name: LayerSpec.mosaic_name in sensisat/layers.py"
           for key in changed if key.endswith(".tif")]
    for name in sorted(closed_versions(recorded)):
        if _record_of(name) in changed or any(_has_other_numbers(key) for key in changed if _version_of(key) == name):
            following = f"{name[:10]}-{int(name[11:] or 1) + 1}"
            why.append(f"the data version {name} is online with other data or other numbers, or its index.json has something new. Give this one its own "
                       f"name, python scripts/build.py --catalog-only --data-version {following}, and publish again")
    return why + [f"index.json names {key}, which is neither here nor online"
                  for key in assets if key not in files and key not in recorded]


def _moment() -> str:
    return f"{datetime.datetime.now():%Y-%m-%d-%H%M%S}"


def keep_release() -> None:
    """Keep what has just gone online, for the way back. Without the map files: they stay on
    the server under their own names."""
    def contents(folder: Path) -> dict[str, str]:
        return {f.relative_to(folder).as_posix(): digest(f)
                for f in folder.rglob("*") if f.is_file() and f.suffix != ".tif"}

    dist = DATA.parent
    half = RELEASES / ".half-made"                   # `ls` does not show it
    shutil.rmtree(half, ignore_errors=True)
    earlier = sorted(p for p in RELEASES.iterdir() if p.is_dir()) if RELEASES.exists() else []
    if earlier and contents(earlier[-1]) == contents(dist):
        return
    folder = RELEASES / _moment()
    shutil.copytree(dist, half, ignore=shutil.ignore_patterns("*.tif"))
    half.rename(folder)
    print(f"  kept a copy of this release in {folder}")


def put(path: Path, bucket: str, prefix: str = "") -> tuple[Path, bool, str]:
    key = path.relative_to(DATA).as_posix()
    if prefix:
        key = f"{prefix.strip('/')}/{key}"
    ctype = CONTENT_TYPES.get(path.suffix, "application/octet-stream")
    cmd = ["npx", "wrangler", "r2", "object", "put", f"{bucket}/{key}",
           f"--file={path}", f"--content-type={ctype}",
           f"--cache-control={caching(path)}", "--remote"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    lines = (r.stderr or r.stdout).strip().splitlines()
    return path, r.returncode == 0, lines[-1] if lines else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bucket", default=BUCKET)
    ap.add_argument("--prefix", default="", help="upload under a key prefix, e.g. v2")
    ap.add_argument("--force", action="store_true", help="re-upload every object")
    ap.add_argument("--allow-index", action="store_true",
                    help="permit overwriting index.json (see SHARED below)")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()

    if not DATA.exists():
        print(f"no {DATA} — run `python scripts/publish.py` first.")
        return 1

    # What the bucket is recorded as holding, read even under --force: --force means
    # "re-upload everything", not "forget what production is serving" -- the
    # index.json guard below must still compare against the real record.
    recorded = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    # The record, the questions to the server and the kept copy are about the live bucket only.
    live = args.bucket == BUCKET and not args.prefix
    files = sorted(f for f in DATA.rglob("*") if f.is_file())

    # SHARED: the index.json at the top is not only ours. People use it directly, and so does every
    # page from before 2026-12-31, still open in a browser or brought back by `wrangler rollback`:
    # later ones read the copy of their own version. A shape that a page does not understand takes
    # its map down while the page still returns 200 and nothing errors server-side. That happened
    # on 2026-09-24. So it is refused unless asked for by name, or written under a prefix where no
    # page looks. Compared with the one that is ONLINE, not with the
    # record: another copy of the repository can have made a release since.
    if live and (online := online_text("index.json")) is not None:
        there = hashlib.sha256(online.encode()).hexdigest()
        version = json.loads(online).get("version", "without a name")
        here = digest(DATA / "index.json")
        # Ours is the one this copy sent last, or was sending when it was stopped, or this very one.
        elsewhere = there not in (recorded.get("index.json"), recorded.get(SENDING), here)
        if there != here and not args.allow_index:
            print(f"REFUSING to overwrite index.json (data version online: {version}): people use it directly, and "
                  f"so do pages from before 2026-12-31, whose map a shape they do not understand breaks silently.\n"
                  f"  --allow-index   if this data is to be the newest online\n"
                  f"  --prefix v2     to publish alongside it instead")
        if elsewhere and not args.force:
            print(f"REFUSING to upload: what is online (data version: {version}) is not what this copy of the "
                  f"repository sent last. Another copy made that release. Only the main checkout should make any.\n"
                  f"  --force         sends every file, and REPLACES the release that was made elsewhere")
        if (there != here and not args.allow_index) or (elsewhere and not args.force):
            print("Nothing was sent.")
            return 3
        if elsewhere:
            recorded.clear()                            # it knows nothing of that release
        recorded["index.json"] = there                  # as just read, whatever the record said
        recorded.pop(SENDING, None)
    if args.prefix:
        print(f"uploading under prefix {args.prefix!r} — production keys untouched")
    now = {f.relative_to(DATA).as_posix(): digest(f) for f in files}
    if live:
        index = json.loads((DATA / "index.json").read_text())
        assets = [layer["asset"] for layer in index["layers"].values()]
        ask_about_unrecorded(now, recorded, assets)
        if why := refusals(now, recorded, assets):
            print("REFUSING to upload, nothing was sent:\n  " + "\n  ".join(why))
            return 3
        # Until a version is closed its folder is sent whole, whatever the record says of it.
        closed = closed_versions(recorded)
        recorded = {key: value for key, value in recorded.items() if _version_of(key) in (None, *closed)}
    known = recorded if live and not args.force else {}
    todo = [f for f in files if known.get(key := f.relative_to(DATA).as_posix()) != now[key]]
    if live:
        # A version that is online stays as it was first sent, also in what may be worded otherwise
        # now: whoever cited it finds what they read.
        kept = [f for f in todo if _version_of(key := f.relative_to(DATA).as_posix()) in closed and key in recorded]
        todo = [f for f in todo if f not in kept]
        if kept:
            print(f"  {len(kept)} files of a version already online stay as they are there")

    mib = sum(f.stat().st_size for f in todo) / 1048576
    print(f"{len(files)} objects in {DATA}; {len(todo)} to upload ({mib:.1f} MiB)")
    if not todo:
        print("  nothing changed — the rasters are immutable, so this is the normal case.")
        if live:
            write_record(recorded)              # of an upload that stopped after its last file
            keep_release()                      # the pages may have changed
        return 0

    # In the order things point at each other: the rasters; the copy of the version, and the file
    # that closes it (`closed_versions`); the catalogue and the statistics, which say its name; then
    # index.json, which is what sends a map to the rest. When something fails, what comes after it
    # waits, so nothing public names a file, or a version, that is not there.
    def step_of(file: Path) -> int:
        key = file.relative_to(DATA).as_posix()
        if key == "index.json":
            return 4
        return 0 if file.suffix == ".tif" else 2 if _is_version_record(key) else 1 if _version_of(key) else 3
    steps = [[f for f in todo if step_of(f) == n] for n in range(5)]
    failed: list[str] = []
    held: list[str] = []
    done = 0
    for step in steps:
        if failed:
            held += [f.relative_to(DATA).as_posix() for f in step]       # the server has them as recorded
            continue
        if live:
            # From here until each has landed nobody knows what the server has. An upload that is
            # interrupted must leave a record that says so, or the way back would skip them.
            # index.json goes alone, and the live one is read at every start: there the record
            # says what was being sent, so that it is known as ours.
            for key in (f.relative_to(DATA).as_posix() for f in step):
                if key == "index.json":
                    recorded[SENDING] = now[key]
                else:
                    recorded.pop(key, None)
            write_record(recorded)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for path, ok, msg in pool.map(lambda f: put(f, args.bucket, args.prefix), step):
                key = path.relative_to(DATA).as_posix()
                done += 1
                print(f"  [{done:3d}/{len(todo)}] {'ok  ' if ok else 'FAIL'} {key}"
                      + ("" if ok else f"  — {msg}"))
                if not ok:
                    failed.append(key)
                elif live:
                    recorded[key] = now[key]
                    if key == "index.json":
                        recorded.pop(SENDING, None)
                    write_record(recorded)
    if failed:
        waiting = f", and {len(held)} that point at them were not sent" if held else ""
        print(f"\n  {len(failed)} failed{waiting}. Run the same command again, --allow-index "
              "included, to send only what is missing.")
        return 2
    print(f"\n  uploaded {len(todo)} objects to {args.bucket}.")
    if live:
        keep_release()
    print("  verify a range before trusting it:  "
          "curl -sI -H 'Range: bytes=0-1023' https://data.sensisat.org/index.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
