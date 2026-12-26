"""Build the published layers, check them, and catalogue them. M2's entry point.

    python scripts/build.py --layer buildings-dated --island "Gran Canaria"
    python scripts/build.py --all
    python scripts/build.py --all --skip-existing        # finish a run that was stopped: the same command
    python scripts/build.py --seam-only                  # measure only the 2015/2016 seam again
    python scripts/build.py --layer settlement-era-a --no-seam   # only the years to 2015: their
                                                         # places come from settlement-era-b's
                                                         # island files, not from WSF Tracker
    python scripts/build.py --accept-cadastre            # the building register was read again
                                                         # and its new numbers are right

Everything lands in data/processed/ and is verified locally. There is no cloud and
no server in M2: the output is exactly the set of files M4 would upload, so the
deployment step later has nothing left to decide.

What one build does, per layer per island:
  1. builds the array from the adapters (sensisat/layers.py)
  2. writes it as a Cloud-Optimized GeoTIFF (dense, not sparse: see raster.write_cog),
     under a temporary name: it takes the place of the earlier file only if step 3 passes
  3. runs the Level-1 QA gates and prints their measured values, including a
     read-back that reopens the written file and compares it with the array
  4. computes per-zone statistics through the same stats.zonal() a web API
     would call (decision 7 — there must never be a second implementation)
  5. writes a STAC item, so the caveats travel with the data

Exit codes, the first that applies. The end of the output names every problem, not
only the one that chose the code:
  0  everything asked for was produced, and no gate failed
  1  something asked for was not produced: an island file on disk is from an earlier
     version of its layer, the building register is not complete or not the accepted one,
     or a run that was stopped has to be finished first or cannot be (nothing is written
     in any of these cases), a layer build or a seam measurement failed, or
     nothing was built. What is on disk for a failed layer is the earlier file, with
     its own statistics
  2  a QA gate failed. An island file that failed one was not kept: the earlier one is
     still there, with its own statistics
  4  the figure gate failed (a document holds a number with no accounted source), or
     the documents could not be synced
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from sensisat import catalog, derive, layers, qa  # noqa: E402
from sensisat.config import ISLAND_BBOX, PROCESSED, RAW, ROOT, ZONES  # noqa: E402
from sensisat.grid import for_island  # noqa: E402
from sensisat.mosaic import DRAWING_TAG  # noqa: E402
from sensisat.raster import area_km2, weighted_km2, write_cog  # noqa: E402
from sensisat.stats import zonal  # noqa: E402

STATS_DIR = PROCESSED / "statistics"
SEAM_PATH = STATS_DIR / "seam.json"

# How each encoding is turned into an area, so statistics mean one thing per layer.
ZONAL_KIND = {
    "year first built": ("binary", 1.0),
    "epoch first built": ("binary", 1.0),
    "binary": ("binary", 1.0),
    "percent": ("fraction", 0.01),
    "amount": ("amount", 1.0),
}


def headline_km2(spec, built) -> float:
    """The one number the totals gate polices, in the layer's own measure."""
    data = built.data if built.data.ndim == 2 else built.data[0]
    if spec.encoding == "percent":
        return weighted_km2(data / 100.0, built.transform)
    if spec.encoding == "amount":
        last = built.data[-1]          # the most recent epoch of the trend stack
        return float(last.sum()) / 1e6
    return area_km2(data > 0, built.transform)


def island_file(layer: str, island: str) -> Path:
    return PROCESSED / layer / f"{catalog._slug(island)}.tif"


def failures(gates: list[qa.Gate]) -> list[qa.Gate]:
    return [g for g in gates if not g.passed and not g.skipped]


def build_one(layer: str, island: str) -> dict:
    """Build one island of one layer. Its file is on disk afterwards only if every gate passed.

    It is written beside its final name and checked there. One that fails is deleted, and
    whatever stood under that name stays (issue #70).
    """
    spec = layers.LAYERS[layer]
    out_path = island_file(layer, island)
    # The "~" ending keeps a copy left by a killed run out of the published files, and out of
    # reach of everything that looks for a .tif (`catalog.is_local_clutter`).
    pending = out_path.with_name(out_path.name + "~")
    t0 = time.time()
    built = layers.build(layer, island)
    try:
        return _write_and_check(spec, island, built, pending, out_path, t0)
    finally:
        pending.unlink(missing_ok=True)


def _write_and_check(spec, island: str, built, pending: Path, out_path: Path, t0: float) -> dict:
    write_cog(
        pending, built.data, built.transform, built.crs,
        nodata=built.nodata, band_descriptions=built.band_descriptions,
        resampling=built.resampling,
        tags={"sensisat_layer": spec.name, "sensisat_island": island,
              "sensisat_measure": spec.measure, "sensisat_encoding": spec.encoding,
              **({DRAWING_TAG: spec.drawing} if spec.drawing else {})},
    )
    size_mib = pending.stat().st_size / 1048576
    total = headline_km2(spec, built)
    print(f"  {spec.name:20s} {island:14s} {size_mib:6.2f} MiB  {total:8.2f} km2  {time.time()-t0:5.1f}s")

    gates = run_gates(spec, island, built, pending, total)
    stats = per_zone(spec, island, built)
    if not failures(gates):
        os.replace(pending, out_path)
    return {"layer": spec.name, "island": island, "path": out_path, "built": built,
            "gates": gates, "statistics": stats, "MiB": round(size_mib, 3),
            "headline_km2": round(total, 3)}


def run_gates(spec, island, built, path, total) -> list[qa.Gate]:
    gates = [qa.totals_in_band(spec.name, island, total), qa.cog_valid(path, spec.name, island),
             # Every statistic and every other gate here measures the array in memory.
             # This one reopens the file the array was written to and compares every
             # value, because a writer once changed them on the way out (issue #32).
             qa.readback(path, built.data, spec.name, island, nodata=built.nodata)]
    if spec.parts and spec.parts > 1:
        # The layers on the shared grid are compared with each other once all are built.
        gates.append(qa.grid_nesting(spec.name, island, (built.transform, built.data.shape[-2:]),
                                     for_island(island), spec.parts))
    data = built.data if built.data.ndim == 2 else built.data[0]

    if spec.says_built_or_not and spec.commission_risk:
        gates.append(qa.negative_control(spec.name, island, data > 0, built.transform))
    if spec.encoding == "year first built":
        gates.append(qa.growth_only(spec.name, island, data))
    if spec.name == "loss-events":
        for _, label in layers.LOSS_PERIODS:
            change = built.properties["change_km2"][label]
            years = int(label[5:]) - int(label[:4])
            gates.append(qa.loss_rate(f"{spec.name} {label}", island,
                                      change["loss_of_cover_km2"],
                                      max(total, 1e-9), years))
    if spec.name == "settlement-era-b":
        gates.append(independent_agreement(spec, island, built))
    return gates


def independent_agreement(spec, island, built) -> qa.Gate:
    """Compare our 2021 footprint with Copernicus's, an unrelated producer."""
    from sensisat.datasets import copernicus as cop
    from sensisat.datasets import wsf_tracker as wt

    try:
        theirs, _, _ = cop.on_grid("ibu_2021", island,
                                   transform=built.transform, shape=built.data.shape[-2:])
    except FileNotFoundError as exc:
        return qa.Gate("agreement", spec.name, island, True, None, "Copernicus not present",
                       f"skipped ({exc.__class__.__name__})", skipped=True)
    by_2021 = wt.epochs_up_to(2021.5)
    ours = (built.data > 0) & (built.data <= by_2021)
    return qa.agreement(spec.name, island, ours, theirs == 1)


def per_zone(spec, island, built) -> pd.DataFrame | None:
    """Per-zone areas through the same function a future API endpoint will call."""
    from sensisat import zones

    kind_scale = ZONAL_KIND.get(spec.encoding)
    if kind_scale is None:
        return None
    kind, scale = kind_scale
    isl = zones.islands()
    zone_gdf = isl[isl["name"] == island]
    data = built.data if built.data.ndim == 2 else built.data[0]
    if kind == "binary":
        data = (data > 0).astype("uint8")
    return zonal(data, built.transform, built.crs, zone_gdf,
                 kind=kind, scale=scale, label=spec.name.replace("-", "_"),
                 measure=spec.measure)


def write_statistics(records: list[dict]) -> dict:
    """Merge this run's statistics into what is already published.

    Merge, not replace. A partial build (`--layer X`) knows nothing about the other
    six layers, and overwriting the file with only its own records would delete
    them — which is exactly what happened to the STAC catalogue before this was
    fixed, silently leaving a catalogue advertising one layer out of seven.
    """
    STATS_DIR.mkdir(parents=True, exist_ok=True)
    path = STATS_DIR / "layers.json"
    payload: dict[str, dict] = json.loads(path.read_text()) if path.exists() else {}
    for r in records:
        entry = payload.setdefault(r["layer"], {})
        entry[r["island"]] = {
            "headline_km2": r["headline_km2"],
            "file_MiB": r["MiB"],
            "properties": catalog._jsonable(r["built"].properties),
            "zones": json.loads(r["statistics"].to_json(orient="records")) if r["statistics"] is not None else None,
        }
    _replace_text(path, json.dumps(payload, indent=2, sort_keys=True))
    return payload


def remove_index() -> None:
    """Delete the viewer's index, a copy of the statistics that have just changed."""
    index = PROCESSED / "index.json"
    if index.exists():
        index.unlink()
        print("  removed index.json (now stale) — run scripts/publish.py to rebuild it")


def _replace_text(path: Path, text: str) -> None:
    """Write a file so that a reader finds the old content or the new, never half.

    `write_text` empties the file first, so a run stopped at that moment leaves it cut
    short. Here the text goes to a second file in the same folder, which then takes the
    name in one step (a rename inside one folder cannot be half done).
    """
    # The "~" ending is one `catalog.is_local_clutter` knows, so a copy left by a killed
    # process is never published or counted.
    temporary = path.with_name(path.name + "~")
    try:
        temporary.write_text(text)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)       # still there only if the write failed


def _seam_on_disk() -> dict[str, dict] | None:
    """The records already in seam.json, by island. None if the file cannot be read.

    Unreadable means cut short, holding git conflict markers, or not a list of records.
    A name that is not one of the islands (one renamed in `ISLAND_BBOX`, say) is left
    out: no run would ever measure it again, and `facts.seam_drop_range` would count it.
    """
    if not SEAM_PATH.exists():
        return {}
    try:
        listed = json.loads(SEAM_PATH.read_text())
        if not isinstance(listed, list):        # `{}` would otherwise read as "no records yet"
            raise TypeError(f"expected a list of records, found {type(listed).__name__}")
        records = {r["island"]: r for r in listed}
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"  ! {SEAM_PATH} is unreadable: {type(exc).__name__}: {exc}")
        return None
    for name in sorted(set(records) - set(ISLAND_BBOX)):
        print(f"  ! seam.json has a record for {name!r}, which is not an island here: ignored")
        del records[name]
    return records


def write_seam(islands: list[str]) -> list[str]:
    """The measured 2015/2016 discontinuity, published beside the data (decision 13).

    The seam is the jump in measured extent where one satellite product ends and the
    next begins. `seam.json` holds one record per island describing it.

    Merge, not replace, for the same reason as `write_statistics`. An island measured
    in this run gets its new record. An island that was not asked for, or whose
    measurement failed, keeps the record already on disk. This function used to write
    only what it had just measured, so a run while the satellite source was offline
    replaced eight good records with an empty list (issue #58).

    If the file cannot be read there is nothing to merge with. It is then replaced only
    when this run measured every island, and otherwise left for a person to repair.

    Records are sorted by island name, so measuring the same values again gives the
    same bytes whatever order the islands were asked for in.

    Returns what went wrong, one sentence each. `main` prints them and exits non-zero:
    a kept record is an old one, and the run must not look complete.
    """
    STATS_DIR.mkdir(parents=True, exist_ok=True)
    on_disk = _seam_on_disk()
    measured: dict[str, dict] = {}
    failed = []
    for island in islands:
        try:
            measured[island] = derive.seam_record(island)
        except Exception as exc:
            failed.append(island)
            print(f"  ! seam {island}: {type(exc).__name__}: {exc}")

    problems = []
    if failed:
        problems.append(f"the seam measurement FAILED for {', '.join(failed)}")
    if on_disk is None and set(measured) != set(ISLAND_BBOX):
        problems.append(f"{SEAM_PATH.name} is unreadable and was left alone, because this run did not "
                        f"measure every island: restore it from git, or measure all of them")
        return problems

    kept = sorted(set(on_disk or {}) - set(measured))
    if missing := sorted(set(failed) - set(kept)):
        problems.append(f"{SEAM_PATH.name} has no record for {', '.join(missing)}")
    if measured:
        merged = {**(on_disk or {}), **measured}
        records = [merged[island] for island in sorted(merged)]
        _replace_text(SEAM_PATH, json.dumps(records, indent=2))
        print("\nSeam at 2015/2016 — the join is declared, never blended:")
        print(pd.DataFrame(records).to_string(index=False))
        print(f"wrote {SEAM_PATH}: {len(measured)} measured in this run")
    else:
        print(f"\nSeam at 2015/2016: nothing measured, {SEAM_PATH} not touched")
    if kept:
        # By name, because a kept record is only as recent as the run that measured it.
        print(f"  kept from an earlier run, not measured now: {', '.join(kept)}")
    return problems


def write_mosaics(records: list[dict], stats: dict) -> tuple[list[Path], list[qa.Gate]]:
    """One archipelago-wide COG per layer touched in this run, and its gates.

    **Assembled from every island COG on disk, not from this run's records** — the
    same reason `write_catalog` is, and M2 learned it the hard way: build an artefact
    from one run's records and a partial rebuild produces something that looks
    complete and is not. Rebuilding Tenerife alone must still leave a mosaic holding
    all eight islands.

    Only layers built in this run are rewritten, so touching one layer does not
    re-encode the other six; with no records (a catalogue-only run) every layer is
    rebuilt. The overview resampling is read back out of the island COGs rather than
    restated here — see `mosaic.resampling_of`.

    A mosaic is the file the viewer actually downloads, so each one is validated as
    a COG, read back against its island files (`qa.mosaic_readback`), and measured
    against the statistics the readout prints (`qa.mosaic_statistics`), which also
    catches island files left on disk by an older build. Before issue #32 none of
    this happened: the only file check ran on the island files.

    A mosaic that cannot be written is a failed gate, not a crash. The statistics
    are already rewritten by then, so a traceback here would skip the catalogue,
    the documents and the removal of the now-stale `index.json` (CLAUDE.md #20).
    It happens after a partial rebuild that changed what a layer declares: the
    islands then disagree on nodata, and the fix is to rebuild every island.
    """
    from sensisat.mosaic import mosaic

    names = sorted({r["layer"] for r in records}) if records else sorted(layers.LAYERS)

    written, gates = [], []
    for name in names:
        folder = PROCESSED / name
        # By island name, not "every other .tif": the folder can hold a mosaic from
        # before the published file was renamed, and that is not an island.
        paths = [p for island in sorted(ISLAND_BBOX) if (p := folder / f"{catalog._slug(island)}.tif").exists()]
        if not paths:
            continue
        t0 = time.time()
        try:
            if old := [why for p in paths if (why := qa.fits_layer(p, layers.LAYERS[name]))]:
                raise ValueError(old[0])
            out = mosaic(paths, catalog.mosaic_path(PROCESSED, name),
                         blocksize=layers.LAYERS[name].mosaic_blocksize,
                         predictor=layers.LAYERS[name].mosaic_predictor)
        except Exception as exc:
            print(f"  {name:22s} FAILED {type(exc).__name__}: {exc}")
            gates.append(qa.Gate("read-back", name, "archipelago", False, None,
                                 "mosaic written", f"{type(exc).__name__}: {exc}"))
            continue
        written.append(out)
        print(f"  {name:22s} {len(paths)} islands -> {out.name} "
              f"{out.stat().st_size / 1048576:6.2f} MiB  ({time.time() - t0:.0f}s)")
        gates += [qa.cog_valid(out, name, "archipelago"), qa.mosaic_readback(out, paths, name),
                  qa.mosaic_statistics(out, name, layers.LAYERS[name].encoding,
                                       stats.get(name, {}))]
    settled = [catalog.mosaic_path(PROCESSED, name) for name in ("settlement-era-a", "settlement-era-b")]
    if set(settled) & set(written) and all(p.exists() for p in settled):   # a first build makes one at a time
        gates.append(qa.same_places(*settled))
    return written, gates


def files_of_another_version(rebuilding: set[tuple[str, str]]) -> list[str]:
    """What is wrong with the island files this run would keep and catalogue.

    `rebuilding` holds the (layer, island) pairs the run writes again. Asked before
    anything is written: a run that met an old file halfway would leave new statistics and
    a catalogue describing two versions of the layer at once.
    """
    return [why for name, spec in layers.LAYERS.items() for island in sorted(ISLAND_BBOX)
            if (name, island) not in rebuilding
            and (path := PROCESSED / name / f"{catalog._slug(island)}.tif").exists()
            and (why := qa.fits_layer(path, spec))]


def refuse_old_files(rebuilding: set[tuple[str, str]]) -> bool:
    """Say which files stop the run, one line a layer. True if there are any."""
    old = files_of_another_version(rebuilding)
    for why in {w.split("/")[0]: w for w in reversed(old)}.values():
        print(f"  REFUSED: {why}")
    if old:
        print(f"  {len(old)} island file(s) are from an earlier version of their layer. Nothing was written.")
    return bool(old)


# ---------------------------------------------------------------------------
# A run that is stopped halfway, and finishing it
# ---------------------------------------------------------------------------
class CannotRun(Exception):
    """Why this run must not start, in words for the person who asked for it."""


def _run_record() -> Path:
    """The record of the run in progress: what was asked, what it is made from, what is done.

    It is there only while a build runs, so one found by the next build belongs to a run that
    was stopped. The "~" ending keeps it out of the published files (`catalog.is_local_clutter`).
    """
    return PROCESSED / "run-in-progress.json~"


def _made_from() -> dict:
    """The code, and the size and time of every input file."""
    code = hashlib.sha256()
    for path in [Path(__file__), *sorted((ROOT / "sensisat").rglob("*.py")), *sorted((ROOT / "sensisat").rglob("*.json"))]:
        code.update(path.read_bytes())
    # Left out: what the build itself writes there about the inputs, and what a computer does.
    notes = {"manifest.json", "municipality_index.json"}
    files = {str(p.relative_to(ROOT)): p.stat() for folder in (RAW, ZONES) for p in sorted(folder.rglob("*"))
             if p.is_file() and p.name not in notes and p.suffix not in (".gfs", ".part")
             and not catalog.is_local_clutter(p.name)}
    return {"code": code.hexdigest(), "inputs": {name: [st.st_size, st.st_mtime_ns] for name, st in files.items()}}


def stopped_run(chosen: list[tuple[str, str]], *, resume: bool) -> set[tuple[str, str]]:
    """What a stopped run already finished, for `--skip-existing` to pass over.

    Only that run's own files count. One it had not reached is from an earlier build and
    agrees with its earlier statistics, so nothing in the file says that it is old.

    Any other build is refused until the stopped one is finished or made again in full:
    it would join the islands of two readings into one map.
    """
    path = _run_record()
    if not path.exists():
        if resume:
            raise CannotRun("no build was stopped here, so --skip-existing has nothing to finish. "
                            "Build without it")
        return set()
    run = json.loads(path.read_text())
    asked, done = ({tuple(pair) for pair in run[key]} for key in ("asked", "done"))
    command = shlex.join(["python", "scripts/build.py", *(a for a in run["command"] if a != "--skip-existing")])
    if not resume:
        if asked <= set(chosen):
            return set()                                    # everything it left is made again
        raise CannotRun(f"an earlier build was stopped after {len(done)} of its {len(asked)} island files, "
                        f"or is still running. Finish it first: {command} --skip-existing")
    if asked != set(chosen):
        raise CannotRun(f"the build that was stopped was another one. To finish it: {command} --skip-existing")
    now = _made_from()
    # A new input file is no reason to stop: the build downloads what it does not find.
    changed = [name for name, seen in run["made_from"]["inputs"].items() if now["inputs"].get(name) != seen]
    if now["code"] != run["made_from"]["code"] or changed:
        raise CannotRun(f"since that build was stopped, {changed[0] if changed else 'the code'} has changed, so the "
                        f"files it finished cannot stand beside new ones. Build it all again: {command}")
    return {pair for pair in done if island_file(*pair).exists()}


def refuse_changed_register(islands: list[str]) -> bool:
    """Say what is missing or different in the building register. True if anything is.

    Asked before anything is written. Every check after it looks at areas, and a town can go
    missing without moving one of them far enough (issue #70).
    """
    from sensisat.datasets import cadastre

    try:
        changed = cadastre.changes(islands)
    except Exception as exc:
        print(f"  REFUSED: the building register is not complete. {type(exc).__name__}: {exc}\n"
              "  Nothing was written.")
        return True
    for change in changed:
        print(f"  {'REFUSED' if change.serious else 'changed'}: {change}")
    if changed:
        print(f"  The building register is not the one last accepted ({cadastre.RECORD.name}): "
              f"{len(changed)} difference(s). Nothing was written.\n"
              f"  If they are right, accept them and build again: "
              f"{_accept_command({c.code for c in changed if c.serious}, {c.island for c in changed})}")
    return bool(changed)


def _accept_command(codes: set[str], islands: set[str]) -> str:
    """The command that accepts exactly what was shown, and nothing on another island."""
    return shlex.join(["python", "scripts/build.py", "--accept-cadastre", *sorted(codes),
                       *(word for island in sorted(islands) for word in ("--island", island))])


def accept_register(islands: list[str], named: list[str]) -> int:
    """`--accept-cadastre`: record what the register on disk holds as the accepted reading."""
    from sensisat.datasets import cadastre

    try:
        for change in cadastre.changes(islands):
            print(f"  {change}")
        refused = cadastre.accept(islands, named)
    except Exception as exc:
        print(f"  REFUSED: the building register is not complete. {type(exc).__name__}: {exc}")
        return 1
    if refused:
        codes = {c.code for c in refused}
        print(f"  REFUSED: {', '.join(sorted(codes))} lost more than {cadastre.LARGEST_FALL:.0%} of the buildings, "
              f"or of those with a year. Nothing was accepted.\n"
              f"  If that is right, name them: {_accept_command(codes | set(named), set(islands))}")
        return 1
    print(f"wrote {cadastre.RECORD}: commit it with the reason. No layer was built")
    return 0


def write_catalog(stats: dict) -> Path:
    """Rebuild the catalogue from everything on disk, not just this run's records.

    The catalogue describes the published folder, so it is assembled from the files
    that are actually there. Building it from one run's records instead means a
    partial build publishes a catalogue that denies the existence of every layer it
    did not touch.
    """
    by_layer: dict[str, list] = {}
    for name, spec in layers.LAYERS.items():
        for island in sorted(ISLAND_BBOX):
            path = PROCESSED / name / f"{catalog._slug(island)}.tif"
            if not path.exists():
                continue
            entry = stats.get(name, {}).get(island, {})
            by_layer.setdefault(name, []).append(
                catalog.item_for(spec, island, entry.get("properties", {}), path,
                                 base_dir=PROCESSED, stats=stats))

    collections = [catalog.collection_for(layers.LAYERS[name], items, stats=stats)
                   for name, items in by_layer.items()]
    path = catalog.save(catalog.build_catalog(collections), PROCESSED)
    print(f"\nwrote {path}")
    print(catalog.summary(PROCESSED))
    return path


def write_sizes(processed: Path = PROCESSED, index_bytes: int | None = None) -> Path:
    """Record what the published files weigh, beside the statistics (`catalog.SIZES`).

    The documents quote these sizes and the rasters are not in git, so without this
    record no fresh clone, and no CI run, could check a document that quotes them.
    Called last, once everything that ships is on disk: the mosaics, the catalogue,
    the statistics and the seam. The runtime index counts at the size `publish.py`
    will write, computed here from the same files (`catalog.published_sizes`).
    """
    if index_bytes is None:
        # runtime_index() reads data/processed, so it can only size that tree's index.
        if Path(processed) != PROCESSED:
            raise ValueError(f"give index_bytes to measure {processed}: the index is built from {PROCESSED}")
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from publish import index_json, runtime_index
        index_bytes = len(index_json(runtime_index()).encode())
    record = catalog.published_sizes(processed, index_bytes)
    path = Path(processed) / "statistics" / catalog.SIZES
    before = path.read_text() if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    _replace_text(path, json.dumps(record, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}: {record['published_bytes'] / 1048576:.1f} MiB published")
    if before is not None and before != path.read_text():
        print("  the published sizes moved: the documents quoting them are synced by a full "
              "build, or by `python scripts/sync_docs.py`")
    return path


def _missing_rasters() -> list[str]:
    """The published rasters that are not on disk: one per layer."""
    wanted = [catalog.mosaic_path(PROCESSED, name) for name in sorted(layers.LAYERS)]
    return [str(path.relative_to(PROCESSED)) for path in wanted if not path.exists()]


def refresh_sizes() -> str | None:
    """`write_sizes`, but only where every published raster is on disk.

    sizes.json is tracked and the rasters are not. In a clone that holds only some of
    them, measuring the folder would replace the release's sizes with the weight of
    whatever happens to be there. Returns what went wrong, or None.
    """
    if missing := _missing_rasters():
        return (f"{catalog.SIZES} was left alone, because {len(missing)} published raster(s) are not "
                f"on disk to be measured: {', '.join(missing)}")
    write_sizes()
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layer", action="append", choices=sorted(layers.LAYERS), help="repeatable")
    ap.add_argument("--island", action="append", choices=sorted(ISLAND_BBOX), help="repeatable")
    ap.add_argument("--all", action="store_true", help="every layer on every island")
    ap.add_argument("--skip-existing", action="store_true",
                    help="finish a build that was stopped: the same command again with this flag "
                         "passes over the island files that build had finished")
    ap.add_argument("--no-seam", action="store_true")
    ap.add_argument("--catalog-only", action="store_true",
                    help="rewrite the STAC catalogue from what is on disk (metadata changes such "
                         "as the licence); builds no layer, runs the catalogue gates and the "
                         "gates on the mosaics it rewrites")
    ap.add_argument("--seam-only", action="store_true",
                    help="measure the 2015/2016 seam again, for every --island given or all of them, "
                         "then refresh the sizes and the documents; builds no layer and leaves the "
                         "rasters, layers.json and the catalogue alone")
    ap.add_argument("--accept-cadastre", nargs="*", metavar="CODE",
                    help="record the number of buildings in each municipality of the register on disk "
                         "as the accepted one, for every --island given or all of them; builds no layer. "
                         "A municipality that is gone, or lost many buildings, must be named by its code")
    args = ap.parse_args()

    accepting = args.accept_cadastre is not None
    if args.seam_only or accepting:
        refused = [flag for flag, given in (
            ("--all", args.all), ("--layer", args.layer), ("--skip-existing", args.skip_existing),
            ("--no-seam", args.no_seam), ("--catalog-only", args.catalog_only),
            ("--accept-cadastre", args.seam_only and accepting)) if given]
        if refused:
            ap.error(f"{'--seam-only' if args.seam_only else '--accept-cadastre'} builds nothing, "
                     f"so it cannot be combined with {', '.join(refused)}")
    if accepting:
        return accept_register(args.island or sorted(ISLAND_BBOX), args.accept_cadastre)
    if args.seam_only:
        # index.json stays. It is a copy of layers.json and the mosaics' sizes, neither
        # of which changes here, and it holds nothing from seam.json
        # (`publish.runtime_index`). So the seam cannot make it stale (CLAUDE.md #20).
        print("Measuring the seam only: no layer is built, so no QA gate runs")
        return finish(args.island or sorted(ISLAND_BBOX), [], [])
    if not (args.all or args.layer or args.catalog_only):
        ap.error("give --layer/--island or --all")
    if args.catalog_only:
        # The catalogue is assembled from disk anyway (CLAUDE.md #15); this is that
        # step alone, for changes to what the catalogue SAYS about unchanged files.
        if _run_record().exists():
            print("  REFUSED: a build was stopped halfway, and the files on disk are of two builds. "
                  "Finish it first. Nothing was written.")
            return 1
        if refuse_old_files(set()):
            return 1
        stats = json.loads((STATS_DIR / "layers.json").read_text())
        # Mosaics first: every item's asset href names one, so assets-resolve would
        # fail against a file that does not exist yet. Rebuilt from the island COGs
        # on disk, which is exactly what a catalogue-only run has to work from.
        print("Archipelago mosaics:")
        _, gates = write_mosaics([], stats)
        catalog_path = write_catalog(stats)
        # The mosaics and the catalogue were just rewritten, so what they weigh may
        # have moved. This is also how to refresh the tracked sizes without a rebuild.
        sizes_problem = refresh_sizes()
        gates += [qa.stac_valid(catalog_path), qa.assets_resolve(catalog_path)]
        passed, measured, skipped = qa.summarise(gates)
        print(f"\n  {passed}/{measured} catalogue and mosaic gates passed")
        if sizes_problem:
            print(f"  INCOMPLETE: {sizes_problem}")
            return 1
        return 0 if passed == measured else 2

    chosen_layers = layers.build_order(layers.LAYERS if args.all else set(args.layer))
    chosen_islands = args.island or sorted(ISLAND_BBOX)
    chosen = [(a, b) for a in chosen_layers for b in chosen_islands]
    try:
        skipped = stopped_run(chosen, resume=args.skip_existing)
    except CannotRun as why:
        print(f"  REFUSED: {why}. Nothing was written.")
        return 1
    if refuse_old_files(set(chosen) - skipped):
        return 1
    if "buildings-dated" in chosen_layers and refuse_changed_register(chosen_islands):
        return 1

    # After the register, which may have been unpacked again.
    run = {"command": sys.argv[1:], "asked": chosen, "made_from": _made_from(), "done": sorted(skipped)}
    _replace_text(_run_record(), json.dumps(run))
    code = build_all(chosen, skipped, run, seam=not args.no_seam)
    # Whatever the code is: this run has said what it did and what it did not.
    _run_record().unlink(missing_ok=True)
    return code


def build_all(chosen: list[tuple[str, str]], skipped: set[tuple[str, str]], run: dict, *, seam: bool) -> int:
    """The build itself, once nothing stands against it. Returns the exit code."""
    chosen_layers, chosen_islands = (list(dict.fromkeys(names)) for names in zip(*chosen, strict=True))
    print(f"Building {len(chosen_layers)} layer(s) x {len(chosen_islands)} island(s) -> {PROCESSED}\n")
    records, all_gates, failed_builds = [], [], []
    path = STATS_DIR / "layers.json"
    stats = json.loads(path.read_text()) if path.exists() else {}
    for layer, island in chosen:
        if (layer, island) in skipped:
            print(f"  {layer:20s} {island:14s} finished before, skipped")
            continue
        try:
            record = build_one(layer, island)
        except Exception as exc:
            print(f"  {layer:20s} {island:14s} FAILED {type(exc).__name__}: {exc}")
            failed_builds.append(f"{layer} / {island}")
            continue
        all_gates.extend(record["gates"])
        if bad := failures(record["gates"]):
            print(f"  {layer:20s} {island:14s} NOT KEPT, it failed {', '.join(g.gate for g in bad)}")
            continue
        records.append(record)
        # At once, and not after the last island: a run killed in between would leave new
        # files beside old statistics. A layer drawn from this one reads its record too
        # (`layers.first_map_survey_year`).
        stats = write_statistics([record])
        # The viewer does not read the STAC items. It reads data/processed/index.json,
        # a flattened runtime index written by scripts/publish.py so a cold page load
        # costs one request instead of a 64-file STAC walk. That index is a COPY of the
        # statistics, so a rebuild leaves it stale — and stale is worse than absent
        # here, because every gate still passes, every STAC item is correct, and the
        # only symptom is a viewer quietly showing yesterday's numbers. Deleting it is
        # self-healing: loadCatalog() falls back to the STAC walk, which is slower and
        # right, until publish.py regenerates the index. The documents synced at the end
        # do count an index, but at the size publish.py will write it (`write_sizes`).
        remove_index()
        # Last, so a file counts as finished only with its statistics. One drawn from a
        # file that this run failed to make does not: it has to be drawn again after it.
        source = (layers.LAYERS[layer].drawn_from, island)
        if source not in chosen or source in run["done"]:
            run["done"].append((layer, island))
            _replace_text(_run_record(), json.dumps(run))

    if not records and not skipped:
        print("nothing built")
        if failed_builds:
            print(f"  INCOMPLETE: {_builds_failed(failed_builds)}")
        for g in failures(all_gates):
            print(f"   {g}")
        print("  The statistics, the mosaics, the catalogue and the seam were not updated.\n"
              "  To write only the mosaics and the catalogue again: python scripts/build.py --catalog-only\n"
              f"  To measure only the seam: {SEAM_COMMAND}")
        return 1

    print(f"\nwrote {STATS_DIR / 'layers.json'}")

    # Outputs first, then the gates: these can only be run against what was actually
    # written, and a gate that runs before the file exists is a gate that never fails.
    # Before the catalogue: every item's asset href points at the mosaic, so the
    # assets-resolve gate would fail against a file that does not exist yet.
    print("\nArchipelago mosaics:")
    # With the layers this run passed over: the run it completes may have been stopped after
    # their last island and before their mosaic.
    _, mosaic_gates = write_mosaics([*records, *({"layer": name} for name, _ in skipped)], stats)
    all_gates.extend(mosaic_gates)
    catalog_path = write_catalog(stats)

    grids: dict[str, dict] = {}
    for r in records:
        # The others are not on the shared grid (GHSL, 20 m), or are checked alone in `run_gates`.
        if layers.LAYERS[r["layer"]].parts == 1:
            grids.setdefault(r["island"], {})[r["layer"]] = (r["built"].transform, r["built"].data.shape[-2:])
    for island, g in grids.items():
        all_gates.extend(qa.grid_alignment(island, g))
    all_gates.append(qa.stac_valid(catalog_path))
    all_gates.append(qa.assets_resolve(catalog_path))

    print("\nQA gates (plan section 7, level 1):")
    passed, measured, skipped = qa.summarise(all_gates)
    print(f"\n  {passed}/{measured} gates passed; {skipped} did not apply "
          f"({len(all_gates)} checks attempted)")
    if passed < measured:
        print("  failures:")
        for g in failures(all_gates):
            print(f"   {g}")

    return finish(chosen_islands, all_gates, failed_builds, seam=seam)


#: How to retry the seam without building a layer.
SEAM_COMMAND = "python scripts/build.py --seam-only"


def _builds_failed(failed: list[str]) -> str:
    return (f"{len(failed)} layer build(s) FAILED: {', '.join(failed)}.\n"
            f"  Build them again by name (--layer, --island).")


def finish(islands: list[str], all_gates: list[qa.Gate], failed_builds: list[str],
           *, seam: bool = True) -> int:
    """Everything after the layers: the seam, the sizes, the documents, the exit code."""
    problems: list[tuple[int, str]] = []         # (exit code, what to say)
    if failed_builds:
        # A failed build has no gate to fail: gates only run on what was produced, so
        # all of them can pass while an island is missing or out of date.
        problems.append((1, f"INCOMPLETE: {_builds_failed(failed_builds)}\n"
                            f"  Until then the mosaics, the catalogue and the statistics use what is on "
                            f"disk for them,\n  which is from an earlier build."))
    if seam:
        problems += [(1, f"INCOMPLETE: {text}.\n  To measure the seam again: {SEAM_COMMAND}")
                     for text in write_seam(islands)]
    # Last of the published files, so it measures all of them, and before the
    # documents are synced, because their size figures are read from it.
    sizes_problem = refresh_sizes()
    if sizes_problem:
        problems.append((1, f"INCOMPLETE: {sizes_problem}"))

    by_gate: dict[str, list[int]] = {}
    for g in all_gates:
        row = by_gate.setdefault(g.gate, [0, 0])
        row[1 if g.skipped else 0] += 1
    if by_gate:
        print("\n  by gate:  " + " | ".join(
            f"{name} {m}" + (f" (+{s} n/a)" if s else "") for name, (m, s) in sorted(by_gate.items())))

    # A rebuild is what makes the documents stale, so it is what fixes them. The
    # change then arrives as a reviewable git diff rather than as silent drift.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from sync_docs import figure_gate
    from sync_docs import run as sync_documents
    try:
        synced = sync_documents(check=False) == 0        # it returns cog's exit code
    except Exception as exc:                      # the layers are the deliverable
        print(f"  (could not sync the documents: {type(exc).__name__}: {exc})")
        synced = False
    if not synced:
        problems.append((4, "the documents could not be synced with this build, see above"))
    # Regenerating fixed what the build changed. What it cannot fix is a number a human
    # typed since — the gate says so now, while the change is fresh, rather than at
    # publish time. The layers are already on disk; only the exit code carries it
    # (CLAUDE.md #11: a skipped check is not a passed one). It runs even when the sync
    # failed, since it is what says which documents that left wrong.
    try:
        gate_ok = figure_gate() == 0
    except Exception as exc:
        print(f"  (could not run the figure gate: {type(exc).__name__}: {exc})")
        gate_ok = False
    if not gate_ok:
        problems.append((4, "the FIGURE GATE FAILED, see above"))

    # The published total, as the documents state it: not everything under PROCESSED,
    # which also holds the per-island intermediates publish.py does not ship.
    if sizes_problem:
        print(f"\nBuilt into {PROCESSED}")
    else:
        published = json.loads((STATS_DIR / catalog.SIZES).read_text())["published_bytes"] / 1048576
        print(f"\nBuilt into {PROCESSED}: {published:.1f} MiB of it is published (statistics/{catalog.SIZES})")
    if failed_gates := failures(all_gates):
        problems.append((2, f"{len(failed_gates)} QA gate(s) FAILED, listed above"))
    # Every problem is printed, and the lowest code wins: 1 says the most about what is
    # now on disk, and a later failure is often only its consequence.
    problems.sort(key=lambda p: p[0])
    for _, text in problems:
        print(f"  {text}")
    code = problems[0][0] if problems else 0
    if code:
        print(f"  exit {code}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
