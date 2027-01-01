"""Build the published layers, check them, and catalogue them. M2's entry point.

    python scripts/build.py --layer buildings-dated
    python scripts/build.py --layer buildings-dated --island "Gran Canaria"   # the others must be on disk
    python scripts/build.py --all
    python scripts/build.py --seam-only                  # measure only the 2015/2016 seam again
    python scripts/build.py --layer settlement-era-a --no-seam   # only the years to 2015: their
                                                         # places come from settlement-era-b's
                                                         # island files, not from WSF Tracker
    python scripts/build.py --accept-cadastre            # the building register was read again
                                                         # and its new numbers are right

Everything lands in data/processed/ and is verified locally. There is no cloud and
no server in M2: the output is exactly the set of files M4 would upload, so the
deployment step later has nothing left to decide.

**All or nothing.** A build works in a copy, data/processed-staging/, and data/processed/
changes only at the end, if everything asked for was made and every gate passed
(sensisat/staging.py). Until then it is exactly as it was, whatever happens to the build.

What one build does, per layer per island:
  1. builds the array from the adapters (sensisat/layers.py)
  2. writes it as a Cloud-Optimized GeoTIFF (dense, not sparse: see raster.write_cog)
  3. runs the Level-1 QA gates and prints their measured values, including a
     read-back that reopens the written file and compares it with the array
  4. computes per-zone statistics through the same stats.zonal() a web API
     would call (decision 7 — there must never be a second implementation)
  5. writes a STAC item, so the caveats travel with the data

Exit codes, the first that applies. The end of the output names every problem, not
only the one that chose the code:
  0  everything asked for was produced, and no gate failed
  1  something asked for was not produced: an island file on disk is from an earlier
     version of its layer, the building register is not complete or not the accepted
     one, a layer build or a seam measurement failed, or another build is running.
     data/processed is as it was. Only one case comes after the change: the sizes could
     not be recorded, because this folder does not hold every published raster
  2  a QA gate failed; data/processed is as it was
  4  the figure gate failed (a document holds a number with no accounted source), or
     the documents could not be synced. The layers are in place
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import pkgutil
import shlex
import subprocess
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import sensisat  # noqa: E402
from sensisat import catalog, data_version, derive, layers, qa, staging  # noqa: E402
from sensisat.config import ISLAND_BBOX, PROCESSED  # noqa: E402
from sensisat.grid import for_island  # noqa: E402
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


def build_one(layer: str, island: str) -> dict:
    spec = layers.LAYERS[layer]
    out_path = PROCESSED / layer / f"{catalog._slug(island)}.tif"
    t0 = time.time()

    built = layers.build(layer, island)
    write_cog(
        out_path, built.data, built.transform, built.crs,
        nodata=built.nodata, band_descriptions=built.band_descriptions,
        resampling=built.resampling,
        tags=layers.file_labels(layer, island, built.properties),
    )
    size_mib = out_path.stat().st_size / 1048576
    total = headline_km2(spec, built)
    print(f"  {layer:20s} {island:14s} {size_mib:6.2f} MiB  {total:8.2f} km2  {time.time()-t0:5.1f}s")

    gates = run_gates(spec, island, built, out_path, total)
    stats = per_zone(spec, island, built)
    return {"layer": layer, "island": island, "path": out_path, "built": built,
            "gates": gates, "statistics": stats, "MiB": round(size_mib, 3),
            "headline_km2": round(total, 3)}


def run_gates(spec, island, built, path, total) -> list[qa.Gate]:
    gates = [qa.totals_in_band(spec.name, island, total), qa.cog_valid(path, spec.name, island),
             # Every statistic and every other gate here measures the array in memory.
             # This one reopens the file the array was written to and compares every
             # value, because a writer once changed them on the way out (issue #32).
             qa.readback(path, built.data, spec.name, island, nodata=built.nodata)]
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
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    return payload


def remove_index() -> None:
    """Delete the viewer's index, a copy of the statistics and the name of the data."""
    index = PROCESSED / "index.json"
    if index.exists():
        index.unlink()
        print("  removed index.json (now stale) — run scripts/publish.py to rebuild it")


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

    Returns what went wrong, one sentence each. `finish` prints them and the
    build changes nothing: a kept record is an old one, and the run must not look complete.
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
        SEAM_PATH.write_text(json.dumps(records, indent=2))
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

    A mosaic that cannot be written is a failed gate, not a crash, so that the other
    layers are still checked and named. It happens after a partial rebuild that changed what a layer declares: the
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
        # The islands of the layer's statistics, not those with a file here: one that is missing must fail.
        spec, covered = layers.LAYERS[name], list(stats.get(name, {}))
        gates += [qa.cog_valid(out, name, "archipelago"), qa.mosaic_readback(out, paths, name),
                  qa.mosaic_labels(out, name, spec.measure, spec.encoding, covered),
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


def refuse_missing_islands(chosen_layers: list[str], islands: list[str]) -> bool:
    """True if a layer has statistics for islands with no file here and not being built. The
    statistics are in git and the files are not, so in a new clone the map of one island could
    never agree with them."""
    path = STATS_DIR / "layers.json"
    stats = json.loads(path.read_text()) if path.exists() else {}
    refused = False
    for layer in chosen_layers:
        if absent := [i for i in stats.get(layer, {}) if i not in islands
                      and not (PROCESSED / layer / f"{catalog._slug(i)}.tif").exists()]:
            print(f"  REFUSED: {layer} is one map of all its islands, and these have no file here: "
                  f"{', '.join(absent)}. Build the whole layer: python scripts/build.py --layer {layer} --no-seam")
            refused = True
    return refused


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
        now = cadastre.on_disk(islands)             # once: what is shown is what is written
        for change in cadastre.changes(islands, now):
            print(f"  {change}")
        refused = cadastre.accept(islands, named, now)
    except Exception as exc:
        print(f"  REFUSED: the building register is not complete. {type(exc).__name__}: {exc}")
        return 1
    if refused:
        codes = {c.code for c in refused}
        print(f"  REFUSED: {', '.join(sorted(codes))} lost more than {cadastre.LARGEST_FALL:.0%} of the buildings, "
              f"or of those with a year. Nothing was accepted.\n"
              f"  If that is right, name them: {_accept_command(codes | set(named), set(islands))}")
        return 1
    print(f"wrote {cadastre.RECORD}. No layer was built. Next:\n"
          "  1. in sensisat/layers.py, buildings-dated: set `read` to the day of this reading, and give\n"
          "     `mosaic_name` a new name, because browsers keep the old file under the old one\n"
          "  2. in viewer/about-the-data.html and viewer/es/about-the-data.html: link that name in the table of\n"
          "     the files, and change the sentence that says that all seven files have the same name. Then\n"
          "     python scripts/translation.py --check, and for each text it names, once the Spanish says the\n"
          "     same: python scripts/translation.py accept es/about-the-data.html <number>\n"
          "  3. in scripts/prune_r2.py: the old file in KEPT, with the reason why it stays on the server\n"
          "  4. python scripts/build.py --layer buildings-dated --no-seam\n"
          "  5. commit all of it with the reason")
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
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}: {record['published_bytes'] / 1048576:.1f} MiB published")
    if before is not None and before != path.read_text():
        print("  the published sizes moved: the documents quoting them are synced by a full "
              "build, or by `python scripts/sync_docs.py`")
    return path


def write_version(name: str | None = None) -> int:
    """Name the data (`sensisat/data_version.py`), and say a new name in the catalogue too, which
    is written from every island's file and checked as always. 0 if all is well."""
    if not data_version.renew(PROCESSED, name):
        return 0
    remove_index()                                              # it says the name before
    if refuse_old_files(set()) or refuse_missing_islands(list(layers.LAYERS), []):
        return 1
    path = write_catalog(json.loads((STATS_DIR / "layers.json").read_text()))
    return report([qa.stac_valid(path), qa.assets_resolve(path)])


def _missing_rasters() -> list[str]:
    """The published rasters that are not on disk: one per layer."""
    wanted = [catalog.mosaic_path(PROCESSED, name) for name in sorted(layers.LAYERS)]
    return [str(path.relative_to(PROCESSED)) for path in wanted if not path.exists()]


def main() -> int:
    args = arguments()
    if IN_STAGING:
        return run(args)
    try:
        with staging.alone(PROCESSED) as lock:
            if args.accept_cadastre is not None:
                return accept_register(args.island or sorted(ISLAND_BBOX), args.accept_cadastre)
            program = code_hash()                       # before the copy, which takes a moment
            if staging.complete(PROCESSED):
                print(f"  the last build was interrupted while its files moved into {PROCESSED}: moved the rest")
            before = staging.start(PROCESSED)
            code = work(lock)
            if not code and code_hash() != program:
                print("  REFUSED: the code changed while the build ran (another branch, or an edit), so its "
                      "layers may not be of one version. Build again")
                code = 1
            if not code:
                staging.land(PROCESSED, before)
                return update_documents()
            print(f"  {PROCESSED} is as it was. The files of this build are in "
                  f"{staging.folder(PROCESSED)}, until the next one")
            return code
    except BlockingIOError:
        print("  REFUSED: another build is running, or a release is being prepared")
        return 1
    except staging.Edited as why:
        print(f"  REFUSED: {why}")
        return 1
    except OSError as why:
        if staging.to_move(PROCESSED).exists():
            print(f"  INCOMPLETE: {why}\n  Not every new file is in {PROCESSED}. {staging.folder(PROCESSED)} holds the "
                  "rest: do not delete it. The next build or release moves them, once this is solved")
            return 1
        if "No space left on device" not in str(why):
            raise
        print("  the disk is full: a build needs room for a copy of data/processed. Free some and build again")
        return 1


def code_hash() -> str:
    """The program that makes the layers, and the accepted reading of the register beside it."""
    root = Path(__file__).resolve().parents[1]
    files = [*(root / "sensisat").rglob("*.py"), *(root / "sensisat").rglob("*.json"),
             root / "scripts" / "build.py", root / "scripts" / "publish.py"]
    return hashlib.sha1(b"".join(f.read_bytes() for f in sorted(files))).hexdigest()


def load_everything() -> None:
    """Python reads a module when it is first used: a dataset's, when its layer starts. Read
    then, it could be another branch's, even if the first branch is back by the end."""
    for module in pkgutil.walk_packages(sensisat.__path__, "sensisat."):
        importlib.import_module(module.name)


#: Set for the process that does the work, where PROCESSED is the copy (`config.PROCESSED`).
IN_STAGING = "SENSISAT_PROCESSED" in os.environ


def work(lock: int) -> int:
    """Run this same command on the copy, in a process of its own, because every module takes
    the folder from `config` once. That process holds the lock too, so if only this one is
    killed no other build starts beside it."""
    sys.stdout.flush()
    return subprocess.run([sys.executable, __file__, *sys.argv[1:]], pass_fds=[lock],
                          env={**os.environ, "SENSISAT_PROCESSED": str(staging.folder(PROCESSED))}).returncode


def arguments() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layer", action="append", choices=sorted(layers.LAYERS), help="repeatable")
    ap.add_argument("--island", action="append", choices=sorted(ISLAND_BBOX), help="repeatable")
    ap.add_argument("--all", action="store_true", help="every layer on every island")
    ap.add_argument("--no-seam", action="store_true")
    ap.add_argument("--catalog-only", action="store_true",
                    help="rewrite the STAC catalogue from what is on disk (metadata changes such "
                         "as the licence); builds no layer, runs the catalogue gates and the "
                         "gates on the mosaics it rewrites")
    ap.add_argument("--seam-only", action="store_true",
                    help="measure the 2015/2016 seam again, for every --island given or all of them, "
                         "then refresh the sizes and the documents; builds no layer and leaves the "
                         "rasters and layers.json alone. Another seam is another version of the data, "
                         "and the catalogue is written again to say its name")
    ap.add_argument("--data-version", metavar="NAME",
                    help="name the data NAME and not after today, for a second version of one day: 2026-12-25-2. "
                         "With --catalog-only it names what is on disk")
    ap.add_argument("--accept-cadastre", nargs="*", metavar="CODE",
                    help="record the number of buildings in each municipality of the register on disk "
                         "as the accepted one, for every --island given or all of them; builds no layer. "
                         "A municipality that is gone, or lost many buildings, must be named by its code")
    args = ap.parse_args()

    accepting = args.accept_cadastre is not None
    if args.seam_only or accepting:
        refused = [flag for flag, given in (
            ("--all", args.all), ("--layer", args.layer), ("--no-seam", args.no_seam),
            ("--catalog-only", args.catalog_only), ("--data-version", accepting and args.data_version),
            ("--accept-cadastre", args.seam_only and accepting)) if given]
        if refused:
            ap.error(f"{'--seam-only' if args.seam_only else '--accept-cadastre'} builds nothing, "
                     f"so it cannot be combined with {', '.join(refused)}")
    elif not (args.all or args.layer or args.catalog_only):
        ap.error("give --layer/--island or --all")
    if args.data_version and not data_version.NAME.fullmatch(args.data_version):
        ap.error(f"--data-version is a day like 2026-12-25, or 2026-12-25-2, not {args.data_version}")
    return args


def run(args: argparse.Namespace) -> int:
    """The build itself, on the copy. 0 only if all of it may go into data/processed."""
    load_everything()
    if args.seam_only:
        # index.json stays, unless the seam has changed: it holds nothing from seam.json but the
        # name of the data, and `write_version` removes it when that is new (CLAUDE.md #20).
        print("Measuring the seam only: no layer is built, so its QA gates do not run")
        return finish(args.island or sorted(ISLAND_BBOX), args.data_version)
    if args.catalog_only:
        # The catalogue is assembled from disk anyway (CLAUDE.md #15); this is that
        # step alone, for changes to what the catalogue SAYS about unchanged files.
        # A layer with statistics and no files would be left out of the catalogue, and every check would pass.
        if refuse_old_files(set()) or refuse_missing_islands(list(layers.LAYERS), []):
            return 1
        stats = json.loads((STATS_DIR / "layers.json").read_text())
        # Mosaics first: every item's asset href names one, so assets-resolve would
        # fail against a file that does not exist yet. Rebuilt from the island COGs
        # on disk, which is exactly what a catalogue-only run has to work from.
        print("Archipelago mosaics:")
        _, gates = write_mosaics([], stats)
        catalog_path = write_catalog(stats)
        gates += [qa.stac_valid(catalog_path), qa.assets_resolve(catalog_path)]
        return report(gates) or finish([], args.data_version)

    chosen_layers = layers.build_order(layers.LAYERS if args.all else set(args.layer))
    chosen_islands = args.island or sorted(ISLAND_BBOX)
    if refuse_old_files({(a, b) for a in chosen_layers for b in chosen_islands}):
        return 1
    if refuse_missing_islands(chosen_layers, chosen_islands):
        return 1
    from sensisat.datasets import cadastre
    if "buildings-dated" in chosen_layers and refuse_changed_register(chosen_islands):
        return 1

    print(f"Building {len(chosen_layers)} layer(s) x {len(chosen_islands)} island(s) -> {PROCESSED}\n")
    records, all_gates, failed_builds = [], [], []
    for layer in chosen_layers:
        for island in chosen_islands:
            try:
                record = build_one(layer, island)
            except Exception as exc:
                print(f"  {layer:20s} {island:14s} FAILED {type(exc).__name__}: {exc}")
                failed_builds.append(f"{layer} / {island}")
                continue
            records.append(record)
            all_gates.extend(record["gates"])

    if failed_builds:
        # The others are built all the same, to name every failure at once.
        print(f"  INCOMPLETE: {len(failed_builds)} layer build(s) FAILED: {', '.join(failed_builds)}")
        return 1

    if "buildings-dated" in chosen_layers and (changed := cadastre.changed_since_read()):
        # The check above counted one reading, and the layer read the files again.
        print(f"  REFUSED: the building register changed while the build ran: {', '.join(changed)}. "
              "Build again: that is enough, and it checks the register from the start")
        return 1

    # Outputs first, then the gates — two of them (the COG check aside) can only be
    # run against what was actually written, and a gate that runs before the file
    # exists is a gate that never fails.
    stats = write_statistics(records)

    # The viewer does not read the STAC items. It reads data/processed/index.json,
    # a flattened runtime index written by scripts/publish.py so a cold page load
    # costs one request instead of a 64-file STAC walk. That index is a COPY of the
    # statistics, so a rebuild leaves it stale — and stale is worse than absent
    # here, because every gate still passes, every STAC item is correct, and the
    # only symptom is a viewer quietly showing yesterday's numbers. Without it the map on
    # this computer walks the catalogue written below, which takes more requests and shows
    # this build, until publish.py writes the index again. It looks there before it looks
    # online (issue #100). The documents do count an index, but at the size publish.py will
    # write it, which write_sizes() computes.
    remove_index()

    # Before the catalogue: every item's asset href points at the mosaic, so the
    # assets-resolve gate would fail against a file that does not exist yet.
    print("\nArchipelago mosaics:")
    _, mosaic_gates = write_mosaics(records, stats)
    all_gates.extend(mosaic_gates)
    catalog_path = write_catalog(stats)

    grids: dict[str, dict] = {}
    for r in records:
        parts = layers.LAYERS[r["layer"]].parts
        if not parts:                                   # not on the shared grid: GHSL, or 20 m
            continue
        its_grid = (r["built"].transform, r["built"].data.shape[-2:])
        if parts == 1:
            grids.setdefault(r["island"], {})[r["layer"]] = its_grid
        else:
            all_gates.append(qa.grid_nesting(r["layer"], r["island"], its_grid, for_island(r["island"]), parts))
    for island, g in grids.items():
        all_gates.extend(qa.grid_alignment(island, g))
    all_gates.append(qa.stac_valid(catalog_path))
    all_gates.append(qa.assets_resolve(catalog_path))

    return report(all_gates) or finish(chosen_islands if not args.no_seam else [], args.data_version)


def report(gates: list[qa.Gate]) -> int:
    """Print what the gates measured. 2 if one failed, else 0."""
    print("\nQA gates (plan section 7, level 1):")
    passed, measured, skipped = qa.summarise(gates)
    print(f"\n  {passed}/{measured} gates passed; {skipped} did not apply ({len(gates)} checks attempted)")
    by_gate: dict[str, list[int]] = {}
    for g in gates:
        row = by_gate.setdefault(g.gate, [0, 0])
        row[1 if g.skipped else 0] += 1
    print("  by gate:  " + " | ".join(
        f"{name} {m}" + (f" (+{s} n/a)" if s else "") for name, (m, s) in sorted(by_gate.items())))
    for g in gates:
        if not g.passed and not g.skipped:
            print(f"   {g}")
    return 0 if passed == measured else 2


def finish(islands: list[str], version: str | None = None) -> int:
    """The last of the published files: the seam of these islands, then the name of the data,
    which stands for the maps and the statistics, and then the sizes, which measure all the others."""
    if islands and (problems := write_seam(islands)):
        for text in problems:
            print(f"  INCOMPLETE: {text}. Build again, or leave the seam out with --no-seam")
        return 1
    # sizes.json is tracked and the rasters are not. In a clone that holds only some of them,
    # measuring the folder would replace the release's sizes with the weight of those.
    if not _missing_rasters():
        if code := write_version(version):
            return code
        write_sizes()
    return 0


def update_documents() -> int:
    """With the new files in place: the figures in the documents, and the check on all of them."""
    problems: list[tuple[int, str]] = []         # (exit code, what to say)
    if missing := _missing_rasters():
        problems.append((1, f"INCOMPLETE: {catalog.SIZES} was left alone, because {len(missing)} published "
                            f"raster(s) are not on disk to be measured: {', '.join(missing)}"))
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
    print(f"\nBuilt into {PROCESSED}")
    if not missing:
        # The published total, as the documents state it: not everything in the folder.
        published = json.loads((STATS_DIR / catalog.SIZES).read_text())["published_bytes"] / 1048576
        print(f"  {published:.1f} MiB of it is published (statistics/{catalog.SIZES})")
    # Every problem is printed, and the lowest code wins.
    for _, text in problems:
        print(f"  {text}")
    if problems:
        print(f"  exit {problems[0][0]}")
    return problems[0][0] if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
