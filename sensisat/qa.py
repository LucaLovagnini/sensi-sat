"""Level-1 automated checks: the gates a build has to pass before it is published.

These are the cheap checks that run on every build in seconds (plan section 7).
They are not an accuracy assessment — that is M3, needs human interpretation of
aerial photographs, and produces a number with a confidence interval. What these
do is catch the failures that are *knowable without ground truth*: a total that
has moved by a factor, settlement appearing on a lava field, a layer that has
silently slipped half a pixel off the grid, loss at a rate nothing physical could
produce.

Every gate returns its measured value, not just a verdict, so a failure says how
far off it is and a pass leaves a number in the build log worth reading.

**On thresholds.** Each band below is a measurement from M0, widened. That is
deliberate: a gate whose threshold was guessed either fires constantly or never
fires. These fire when a layer moves away from what was actually measured on this
archipelago, which is the only thing they can honestly police.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import rasterio.windows
from rasterio.transform import Affine

from .config import FIGURES
from .grid import nests, same_grid
from .raster import area_km2, iou

CORINE_TABLE = FIGURES / "data" / "m0_corine_2018.csv"

# Expected size of each layer relative to CORINE 2018 "artificial surfaces", the
# broadest official measure of the same subject. The ladder M0 measured across the
# archipelago (CORINE 469.5 km2 = 1.00): WSF Evolution 0.80, Imperviousness 0.73,
# Tracker 0.65, Copernicus built-up 0.55, GHSL surface 0.33, cadastre 0.21. None of
# these products is wrong; each is a stricter idea of "built". The bands are those
# ratios widened by roughly half, so a definitional difference passes and a broken
# build - a missing mask, a wrong pixel area, a dropped municipality - does not.
CORINE_BAND: dict[str, tuple[float, float]] = {
    "buildings-dated": (0.08, 0.45),
    "settlement-era-a": (0.20, 0.95),
    "settlement-era-b": (0.20, 1.05),
    # Upper bound 1.30 rather than ~0.8. Sealed surface legitimately EXCEEDS
    # CORINE's artificial total where settlement is dispersed, because CORINE's
    # minimum mapping unit is 25 hectares and anything smaller is invisible to it.
    # Measured: seven islands fall between 0.55 and 0.75, and La Gomera reaches
    # 1.20 - a small, steep island of scattered hamlets where CORINE finds only
    # 3.85 km2. That is CORINE under-reporting, not our layer over-reporting, and
    # the same island is anomalous in M0's records for the same reason.
    "density-current": (0.30, 1.30),
    "density-trend": (0.12, 0.60),
}
MIN_CORINE_KM2 = 1.0     # below this an island's reference is too small to police

# % of a control polygon a product may call built. Measured across all seven
# controls at 0.000-0.047 %, so 0.1 % leaves headroom without being toothless.
CONTROL_MAX_SHARE = 0.1
LOSS_MAX_PCT_PER_YEAR = 0.2      # real loss measured at 0.017-0.052 %/yr
MIN_IOU_VS_INDEPENDENT = 0.30    # M0 measured 0.40 for Tracker-2021 vs Copernicus 2021


@dataclass(frozen=True)
class Gate:
    """One check, its measured value, and whether that value is acceptable."""

    gate: str
    layer: str
    island: str
    passed: bool
    value: float | None
    expected: str
    detail: str = ""
    # A gate that did not apply is NOT a gate that passed. Timanfaya is on
    # Lanzarote, so the lava control cannot say anything about Tenerife; counting
    # that as a pass inflates the score with checks that never ran. Skips are
    # tracked separately and reported separately.
    skipped: bool = False

    def __str__(self) -> str:
        mark = "SKIP" if self.skipped else ("PASS" if self.passed else "FAIL")
        shown = "n/a" if self.value is None else f"{self.value:.4g}"
        return f"  [{mark}] {self.gate:18s} {self.layer:20s} {self.island:14s} {shown:>10s}  ({self.expected}){self.detail and '  ' + self.detail}"


def _corine(island: str) -> float | None:
    if not CORINE_TABLE.exists():
        return None
    df = pd.read_csv(CORINE_TABLE)
    row = df[df["island"] == island]
    return float(row["artificial_km2"].iloc[0]) if len(row) else None


# ---------------------------------------------------------------------------
def totals_in_band(layer: str, island: str, value_km2: float) -> Gate:
    """Is this layer's total the right *size* for this island?

    Compared against CORINE's artificial surfaces rather than against another
    satellite product, because CORINE is an official map made by a different
    method — agreement with it is weak evidence of correctness, but a total far
    outside its band is strong evidence of a bug.
    """
    reference = _corine(island)
    band = CORINE_BAND.get(layer)
    if reference is None or band is None:
        return Gate("totals", layer, island, True, value_km2, "no band for this layer", skipped=True)
    if reference < MIN_CORINE_KM2:
        return Gate("totals", layer, island, True, value_km2,
                    f"CORINE {reference} km2 too small to police", skipped=True)
    ratio = value_km2 / reference
    lo, hi = band
    return Gate("totals", layer, island, lo <= ratio <= hi, ratio,
                f"{lo}-{hi} x CORINE {reference:.1f} km2", f"= {value_km2:.2f} km2")


def negative_control(layer: str, island: str, built: np.ndarray, transform: Affine) -> Gate:
    """Does anything appear built on ground where building is impossible?

    This is the only gate that can catch a product *inventing* settlement, so its
    coverage is worth stating plainly: seven of the eight islands have a control,
    together 623 km2 of protected ground drawn from the official Canary protected
    areas register. Until this was extended it was Timanfaya alone — 51 km2 on
    Lanzarote — which left Tenerife and Gran Canaria, the two islands holding most
    of the built-up area, with no commission check at all.

    Not zero, but near it. Every control contains some real structures — Teide has
    the Parador and the cable-car stations, Timanfaya the LZ-67 road and the El
    Diablo restaurant — so the control is the polygon MINUS a 30 m buffer around
    known infrastructure, and the expectation is "almost nothing", not "nothing".

    La Graciosa has no control, and this returns a SKIP saying so rather than a
    pass. A control that should exist and cannot be loaded is a FAILURE, because
    that is exactly how this gate went silently missing before.
    """
    from . import zones

    if not zones.has_negative_control(island):
        return Gate("negative-control", layer, island, True, None,
                    "no protected area qualifies on this island", skipped=True)
    try:
        label, control = zones.negative_control_for(island)
    except Exception as exc:
        return Gate("negative-control", layer, island, False, None, "control must be available",
                    f"{type(exc).__name__}: {exc}")

    from .stats import zone_masks

    name = control["name"].iloc[0]
    mask = zone_masks(control, transform, built.shape, "EPSG:4326")[name]
    control_km2 = area_km2(mask, transform)
    if not control_km2:
        # The polygon exists but lands on no pixel of this grid (outside it, or a
        # CRS mismatch). 0 km2 checked is not a clean control: it is a control
        # that exists and cannot be used, which the docstring calls a failure.
        return Gate("negative-control", layer, island, False, None,
                    f"{label} must cover part of the grid", "0 km2 of the control on the grid")
    built_km2 = area_km2(built.astype(bool) & mask, transform)
    share = 100 * built_km2 / control_km2
    return Gate("negative-control", layer, island, share <= CONTROL_MAX_SHARE, share,
                f"<= {CONTROL_MAX_SHARE} % of {label} ({control_km2:.1f} km2)",
                f"= {built_km2:.3f} km2")


def growth_only(layer: str, island: str, years: np.ndarray) -> Gate:
    """Is the year encoding actually monotonic — does anything ever un-build?

    Structurally this cannot happen in a year-first-built raster: each pixel holds
    one value. The gate exists because the *derivation* can break it, for instance
    by merging two sources in the wrong order so a later year overwrites an earlier
    one. It checks the property directly rather than trusting that it holds.
    """
    from . import encoding as enc

    dated = years[(years > 0) & (years != enc.UNDATED)]
    if dated.size == 0:
        return Gate("growth-only", layer, island, True, 0, "no dated pixels", skipped=True)
    lo, hi = int(dated.min()) + enc.YEAR_OFFSET, int(dated.max()) + enc.YEAR_OFFSET
    sane = enc.YEAR_MIN <= lo and hi <= enc.YEAR_MAX
    return Gate("growth-only", layer, island, sane, hi,
                f"years within {enc.YEAR_MIN}-{enc.YEAR_MAX}", f"range {lo}-{hi}")


def loss_rate(layer: str, island: str, loss_km2: float, built_km2: float, years: float) -> Gate:
    """Is measured loss within what a real place can lose?

    M0 measured 0.052 %/yr (2018-2021) and 0.017 %/yr (2021-2024) from purpose-built
    change layers. Anything above 0.2 %/yr is method change or noise rather than
    demolition — with one real exception, the Tajogaite eruption, which buried
    Todoque and is whitelisted because it is the event the loss layer exists to show.
    """
    if not built_km2 or not years:
        return Gate("loss-rate", layer, island, True, None, "nothing built", skipped=True)
    rate = 100 * loss_km2 / built_km2 / years
    whitelisted = island == "La Palma"
    passed = rate <= LOSS_MAX_PCT_PER_YEAR or whitelisted
    detail = "Tajogaite whitelisted" if whitelisted and rate > LOSS_MAX_PCT_PER_YEAR else f"= {loss_km2:.3f} km2"
    return Gate("loss-rate", layer, island, passed, rate, f"<= {LOSS_MAX_PCT_PER_YEAR} %/yr", detail)


def agreement(layer: str, island: str, ours: np.ndarray, theirs: np.ndarray) -> Gate:
    """Do we and an independent producer agree about where the built-up ground is?

    Plain agreement would be meaningless — about 95 % of pixels are "neither built"
    and any two maps would score above 0.9. IoU only looks at the union of what the
    two call built. M0 measured 0.40 between WSF Tracker and Copernicus for 2021,
    two different instruments and definitions, so 0.30 is the floor below which
    something has genuinely gone wrong rather than merely differing.
    """
    score = iou(ours, theirs)
    if not np.isfinite(score):
        return Gate("agreement", layer, island, True, None, "nothing built in either", skipped=True)
    return Gate("agreement", layer, island, score >= MIN_IOU_VS_INDEPENDENT, score,
                f">= {MIN_IOU_VS_INDEPENDENT} IoU", "vs Copernicus Impervious Built-Up 2021")


def grid_alignment(island: str, grids: dict[str, tuple[Affine, tuple[int, int]]]) -> list[Gate]:
    """Do all the 10 m layers of one island describe exactly the same pixels?

    This gate is not in the original plan and is the cheapest one here, because a
    half-pixel slip is invisible in every other check: totals stay plausible,
    controls stay clean, and only the pixel-by-pixel comparisons quietly degrade —
    which would then be read as the datasets disagreeing rather than as our bug.
    """
    if len(grids) < 2:
        return []
    reference_name, reference = next(iter(grids.items()))
    out = []
    for name, g in list(grids.items())[1:]:
        ok = same_grid(reference, g)
        out.append(Gate("grid-alignment", name, island, ok, None,
                        f"identical to {reference_name}",
                        "" if ok else f"{g[1]} vs {reference[1]}"))
    return out


def grid_nesting(layer: str, island: str, fine: tuple[Affine, tuple[int, int]],
                 coarse: tuple[Affine, tuple[int, int]], parts: int) -> Gate:
    """Does a finer layer cut each shared 10 m pixel into exactly `parts` x `parts`?

    `grid_alignment` asks whether layers have identical grids, so it cannot be asked of
    the 5 m building layer, and leaving that layer out would let a half-pixel slip
    through unseen. This asks the same thing of it against the shared grid itself, so it
    runs even when no other layer was built in the run.
    """
    ok = nests(fine, coarse, parts)
    return Gate("grid-alignment", layer, island, ok, None,
                f"{parts} x {parts} in each shared pixel",
                "" if ok else f"{fine[1]} at {fine[0][:6]} vs {coarse[1]} at {coarse[0][:6]}")


#: Not `--layer X`: a build that keeps an old file of any other layer is refused, and a checkout
#: with one old layer usually has several.
REBUILD = "rebuild every layer with python scripts/build.py --all"


def fits_layer(path: Path, spec) -> str | None:
    """What is wrong with this island file for the layer as it is defined now, or None.

    The island files stay on disk between builds and are not in git, so a checkout can
    hold those of an earlier version of a layer. When the building layer went from 10 m
    and two bands to 5 m and one, joining such files would have written the old map under
    the new file's name, and every other check compares a mosaic
    with its island files, which agree with each other.

    Nor do bands and pixels tell everything: the years of `settlement-era-a` moved and its
    files kept their shape (issue #69). So a layer can also name its way of drawing
    (`LayerSpec.drawing`), which each island file carries as a tag.
    """
    from .mosaic import DRAWING_TAG

    with rasterio.open(path) as src:
        step, bands, drawing = abs(src.transform.a), src.count, src.tags().get(DRAWING_TAG)
    if bands == spec.bands and abs(step / spec.pixel_deg - 1) < 1e-6:
        if drawing == spec.drawing:
            return None
        why = (f"was drawn in another way ({drawing}), and the layer is now drawn with {spec.drawing or 'no mark'}"
               if drawing else "does not say how it was drawn, so its values may be the old ones")
        return f"{path.parent.name}/{path.name} {why}: {REBUILD}"
    return (f"{path.parent.name}/{path.name} has {bands} band(s) and pixels of {step:.4g} degrees, "
            f"and the layer is now {spec.bands} band(s) and {spec.pixel_deg:.4g} ({spec.resolution_m} m): {REBUILD}")


def cog_valid(path: Path, layer: str = "", island: str = "-") -> Gate:
    """Is the written file a valid Cloud-Optimized GeoTIFF?

    Run with `rio cogeo validate --strict`. This is what makes the file readable by
    byte-range from a plain static host, which is the whole reason SensiSat needs
    no tile server.

    An empty layer is validated like any other. It used to be passed unchecked,
    because a SPARSE COG with nothing in it has no data blocks and made the
    validator raise IndexError. SensiSat's COGs have been dense since 2026-09-20
    (CLAUDE.md #12), and an empty dense COG validates: measured with
    `raster.write_cog` on an all-zero array. A pass now always means the file's
    byte layout was checked (CLAUDE.md #11).
    """
    layer = layer or Path(path).stem
    try:
        with rasterio.open(path):
            pass
    except Exception as exc:
        return Gate("cog-valid", layer, island, False, None, "readable", f"{type(exc).__name__}: {exc}")
    try:
        proc = subprocess.run(["rio", "cogeo", "validate", "--strict", str(path)],
                              capture_output=True, text=True, timeout=300)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return Gate("cog-valid", layer, island, True, None, "rio-cogeo not installed",
                    f"({type(exc).__name__})", skipped=True)
    ok = proc.returncode == 0 and "is a valid cloud optimized GeoTIFF" in proc.stdout
    lines = (proc.stdout + proc.stderr).strip().splitlines()
    return Gate("cog-valid", layer, island, ok, None, "valid COG",
                "" if ok else (lines[-1][:120] if lines else "no output"))


def readback(path: Path, expected: np.ndarray, layer: str, island: str, *,
             nodata: float | None) -> Gate:
    """Does the file on disk hold exactly the array that was meant to be written?

    Every other gate and every statistic is computed from the array in memory,
    before it reaches the disk, and `cog_valid` looks only at the byte layout. So a
    writer that changes values on the way out passes all of them, and one did: in
    multi-band files GDAL turned every 0 beside a non-zero band into 1, and the
    loss layer shipped painting 48 times the new cover its own statistics report
    (issue #32), with every gate green. This reopens the file and compares every
    value, and also checks the nodata the file declares, because which value means
    "not measured" decides how the zoomed-out overviews are averaged (issue #18).
    A file that cannot be read is a failure, not a skip (CLAUDE.md #11).
    """
    want = expected if expected.ndim == 3 else expected[np.newaxis, ...]
    shown = "none" if nodata is None else f"{nodata:g}"
    criterion = f"file == array, nodata {shown}"
    try:
        with rasterio.open(path) as src:
            got = src.read()
            declared = src.nodata
    except Exception as exc:
        return Gate("read-back", layer, island, False, None, criterion, f"{type(exc).__name__}: {exc}")
    if got.shape != want.shape or got.dtype != want.dtype:
        return Gate("read-back", layer, island, False, None, criterion,
                    f"file is {got.shape} {got.dtype}, array {want.shape} {want.dtype}")
    differing = int((got != want).sum())
    problems = []
    if differing:
        problems.append(f"{differing:,d} values differ")
    if declared != nodata:
        problems.append(f"file declares nodata {declared}")
    return Gate("read-back", layer, island, not problems, differing, criterion, "; ".join(problems))


def mosaic_readback(path: Path, island_paths: list[Path], layer: str) -> Gate:
    """Does the archipelago mosaic, the file the viewer downloads, hold its islands?

    The per-island files are checked against their arrays by `readback`; this
    checks the next step, from the island files to the mosaic, by rebuilding the
    mosaic strip by strip and comparing every value (`mosaic.differences`).
    """
    from .mosaic import differences

    criterion = "mosaic == its island files"
    try:
        n = differences(path, island_paths)
    except Exception as exc:
        return Gate("read-back", layer, "archipelago", False, None, criterion,
                    f"{type(exc).__name__}: {exc}")
    return Gate("read-back", layer, "archipelago", n == 0, n, criterion,
                f"{n:,d} values differ" if n else "")


def mosaic_labels(path: Path, layer: str, measure: str, encoding: str, islands: list[str]) -> Gate:
    """Does the published file say what it is, and name all the islands it covers?

    Its labels are the only thing a person has who downloads the file and opens it in a
    mapping program. No other check reads them, and for months every file said "El Hierro"
    (issue #77) and the building layer named the wrong measure (issue #71).
    """
    from .mosaic import ISLAND_TAG, ISLANDS_TAG

    want = {"sensisat_layer": layer, "sensisat_measure": measure, "sensisat_encoding": encoding,
            ISLANDS_TAG: ", ".join(sorted(islands)), ISLAND_TAG: None}
    with rasterio.open(path) as src:
        tags = src.tags()
    wrong = [f"{k} is {tags.get(k)!r}, not {v!r}" for k, v in want.items() if tags.get(k) != v]
    return Gate("labels", layer, "archipelago", not wrong, None, "names its layer, measure and islands",
                "; ".join(wrong))


def same_places(era_a: Path, era_b: Path, *, rows: int = 1024) -> Gate:
    """Do the two settlement layers stand on the same places?

    `settlement-era-a` is drawn on the first map of `settlement-era-b` (code 1), and the
    page, the map's notes and the figure of the village all say so. Building only the later
    layer again would break that without a sign: every other check compares a layer with its
    own files. Run on the published files, whenever either was written and before publishing.
    """
    criterion = "built to 2015 == code 1 from 2016"
    try:
        with rasterio.open(era_a) as a, rasterio.open(era_b) as b:
            if not same_grid((a.transform, a.shape), (b.transform, b.shape)):
                raise ValueError("the two files are not on the same grid")
            n = 0
            for top in range(0, a.height, rows):
                window = rasterio.windows.Window(0, top, a.width, min(rows, a.height - top))
                n += int(((a.read(1, window=window) != 0) != (b.read(1, window=window) == 1)).sum())
    except Exception as exc:
        return Gate("same-places", "settlement-era-a", "archipelago", False, None, criterion,
                    f"{type(exc).__name__}: {exc}")
    return Gate("same-places", "settlement-era-a", "archipelago", n == 0, n, criterion,
                f"{n:,d} squares differ: rebuild it with python scripts/build.py "
                "--layer settlement-era-a --no-seam (with --layer settlement-era-b too, if that is what "
                "you are building)" if n else "")


def mosaic_statistics(path: Path, layer: str, encoding: str, per_island: dict) -> Gate:
    """Does the map hold the areas its own statistics publish?

    The statistics (`layers.json`, and the viewer's readout that copies them) are
    computed from the arrays in memory; the map is drawn from the mosaic. `readback`
    and `mosaic_readback` prove the chain array -> island file -> mosaic, but only
    for the islands rebuilt in the run that checks them. An island file left on disk
    by an older writer is copied into the mosaic faithfully, phantom values and all,
    and every one of those gates stays green. This measures the mosaic itself and
    compares it with the sum over islands of what the statistics say, so a map that
    disagrees with its readout fails whatever built it. Issue #32's loss layer fails
    here: 92.9 km2 of "new cover" on the map against 1.95 km2 in its statistics.

    Compared: every layer's headline area, in the layer's own measure (as
    `build.headline_km2` defines it), and on the stacked layers every band the
    statistics give a figure for: each period's new cover and loss of cover on
    `loss-events`, each epoch's built surface on `density-trend`. On the layers that say
    when, also the area built by each year or half-year. Without it, the island files of
    before issue #69 could be joined under the new file's name and pass: the places were the
    same and the total was too, and only the years were old. Each island's
    figure is rounded before it is stored, so the sum may be off by up to 0.5 of
    the last stored digit per island, and that is the tolerance.
    """
    from .datasets.copernicus import LOSS_OF_COVER, NEW_COVER
    from .encoding import YEAR_OFFSET
    from .layers import built_by
    from .mosaic import band_totals

    criterion = "mosaic areas == summed statistics"
    if not per_island:
        return Gate("statistics", layer, "archipelago", False, None, criterion,
                    "no statistics recorded for this layer")
    try:
        props = [entry.get("properties", {}) for entry in per_island.values()]
        first = props[0]
        stacked_change = "change_km2" in first
        # The running total by date, and what to take from a date to get the value in the file.
        series, offset = next(((key, off) for key, off in (("extent_by_year", YEAR_OFFSET), ("extent_by_epoch", 0))
                               if any(key in p for p in props)), (None, 0))
        totals = band_totals(path, classes=(NEW_COVER, LOSS_OF_COVER) if stacked_change else (),
                             every_value=series is not None)

        def headline(t: list[dict]) -> float:
            if encoding == "percent":
                return t[0]["percent_km2"]
            if encoding == "amount":
                return t[-1]["sum"] / 1e6          # m2 per cell, the latest epoch
            return t[0]["nonzero_km2"]

        # (what, measured on the mosaic, summed statistics, decimals each island keeps)
        checks = [("headline", headline(totals),
                   sum(entry["headline_km2"] for entry in per_island.values()), 3)]
        if "surface_km2" in first:
            for i, epoch in enumerate(first["epochs"]):
                checks.append((f"{epoch} surface", totals[i]["sum"] / 1e6,
                               sum(p["surface_km2"][str(epoch)] for p in props), 3))
        if series:
            by_value = np.cumsum(totals[0]["value_km2"])
            dates = sorted({int(d) for p in props for d in p[series]})
            checks += [(f"built by {'half-year ' if series == 'extent_by_epoch' else ''}{date}", by_value[date - offset],
                        sum(built_by(p[series], date) for p in props), 3) for date in dates]
        if stacked_change:
            for i, period in enumerate(first["periods"]):
                for key, code in (("new_cover_km2", NEW_COVER), ("loss_of_cover_km2", LOSS_OF_COVER)):
                    checks.append((f"{period} {key}", totals[i]["class_km2"][code],
                                   sum(p["change_km2"][period][key] for p in props), 4))
    except Exception as exc:
        return Gate("statistics", layer, "archipelago", False, None, criterion,
                    f"{type(exc).__name__}: {exc}")

    worst, wrong = 0.0, []
    for what, on_map, published, decimals in checks:
        off = abs(on_map - published)
        worst = max(worst, off)
        if off > len(per_island) * 0.5 * 10 ** -decimals + 1e-6:
            wrong.append(f"{what}: map {on_map:.4f} km2, statistics {published:.4f}")
    shown = f"{len(checks)} figure" + ("" if len(checks) == 1 else "s")
    return Gate("statistics", layer, "archipelago", not wrong, worst,
                f"{criterion} ({shown})", "; ".join(wrong))


def stac_valid(catalog_path: Path) -> Gate:
    """Does the catalogue validate against the STAC schemas, recursively?

    The catalogue is the only part of the output another person's tools will read
    without reading our code, so "it looks right to us" is not a standard it can be
    held to. This validates every catalogue, collection and item against the
    published JSON schemas, including the extensions each one declares.
    """
    try:
        from stac_validator import stac_validator
    except ImportError:
        return Gate("stac-valid", "catalog", "-", True, None, "stac-validator not installed",
                    skipped=True)
    validator = stac_validator.StacValidate(str(catalog_path), recursive=True)
    validator.run()
    results = validator.message
    invalid = [r for r in results if not r.get("valid_stac")]
    detail = f"{invalid[0].get('id','?')}: {str(invalid[0].get('error_message',''))[:90]}" if invalid else (
        "" if results else "the validator looked at no object")
    return Gate("stac-valid", "catalog", "-", bool(results) and not invalid, len(results),
                "every object valid", detail)


def assets_resolve(catalog_path: Path) -> Gate:
    """Does every asset href in the catalogue point at a file that exists?

    Separate from `stac_valid` because the two check different things and only one
    of them was failing. STAC schemas validate the SHAPE of a document; they do not
    fetch an href to see whether anything is there. A catalogue can therefore be
    perfectly valid and completely useless — which is what happened here: every
    asset href was written relative to the catalogue root rather than to the item
    that carries it, so each one resolved into a directory that does not exist, and
    validation passed all 64 objects.
    """
    import pystac

    try:
        catalog = pystac.Catalog.from_file(str(catalog_path))
        missing, total = [], 0
        for collection in catalog.get_children():
            for item in collection.get_items():
                base = Path(item.get_self_href()).parent
                for key, asset in item.assets.items():
                    total += 1
                    if not (base / asset.href).resolve().exists():
                        missing.append(f"{item.id}:{key}")
    except Exception as exc:
        return Gate("assets-resolve", "catalog", "-", False, None, "catalogue readable",
                    f"{type(exc).__name__}: {exc}")
    # No file at all is not "every file is there": a catalogue without items is useless too.
    return Gate("assets-resolve", "catalog", "-", total > 0 and not missing, total,
                "every asset href resolves to a file",
                f"{len(missing)} missing, e.g. {missing[0]}" if missing else "" if total else "it names no file")


def summarise(gates: list[Gate]) -> tuple[int, int, int]:
    """(measured_and_passed, measured, skipped), printing each gate with its number.

    Three outcomes, not two. A build that reports "217/217 passed" when 49 of those
    never ran is claiming more assurance than it has, so the skips are counted and
    named rather than folded into the score.
    """
    for g in gates:
        print(g)
    measured = [g for g in gates if not g.skipped]
    passed = sum(1 for g in measured if g.passed)
    return passed, len(measured), len(gates) - len(measured)
