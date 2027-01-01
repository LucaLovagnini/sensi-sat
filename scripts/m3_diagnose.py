"""M3, after scoring: why the map and the photographs disagreed.

`m3_score.py` produces the accuracy figures. It cannot say what caused a
disagreement, and the cause decides whether a number is publishable. Three
questions, each answered from data the interpreter never saw:

1. **How far is a disagreeing point from the nearest thing the map calls built?**
   A disagreement on a square touching a footprint is the interpreter and the map
   splitting one place; a disagreement 50 m from anything is a real miss.
   They carry the same weight in the estimator and mean opposite things.

2. **Does an independent product agree with the interpreter?** Copernicus
   Imperviousness measures *sealed* ground at 10 m from different sensors by a
   different method. It is not a truth, but where it agrees with the photographs
   against our map, two independent sources have lined up.

3. **Is a failure bunched in the most recent years?** If so the reference imagery
   predates the building and the map is right — an artefact of the reference, not
   an error. Spread evenly, it is a real failure mode.

The map asked is the one the sample was drawn from, with 10 m pixels, drawn again from
the register (`m3_old_map.py`): the published layer has had 5 m pixels since 2026-12-25.

    python scripts/m3_diagnose.py --labels docs/figures/data/m3_labels_30m.json \\
        --sample data/processed/m3_30m/map_claims.json --unit-px 3

`--unit-px` is the side of the judged square in 10 m pixels, as in `m3_sample.py`: 3 for the run
on 30 m squares, where the question is "is there a building ANYWHERE in the square", and 1, the
default, for the run on single pixels. Until 2027-01-01 the script had no such option and read
only the pixel in the middle of every square. Without the option it still does: that is how the
numbers of September 2026 come out again (docs/validation.md, section 6).
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_old_map import ten_metre_map  # noqa: E402
from m3_score import claim_holds, read_labels, reference_class, same_squares  # noqa: E402

from sensisat import encoding as enc  # noqa: E402
from sensisat.config import PROCESSED  # noqa: E402

_OPEN: dict[str, rasterio.DatasetReader] = {}


def _src(layer: str, island: str) -> rasterio.DatasetReader | None:
    slug = island.lower().replace(" ", "-")
    key = f"{layer}/{slug}"
    if layer == "buildings-dated":
        return ten_metre_map(island)
    if key not in _OPEN:
        path = PROCESSED / layer / f"{slug}.tif"
        _OPEN[key] = rasterio.open(path) if path.exists() else None
    return _OPEN[key]


def nearest_built_m(lon: float, lat: float, island: str, half: int = 20, unit_px: int = 1) -> float | None:
    """Metres from this square to the nearest pixel `buildings-dated` calls built: 0 when one is
    in the square. Counted from the square's outermost pixel on that side, centre to centre.

    The window is taken in integer pixels around the point's own row/col. Using
    `from_bounds` instead returns a fractional window whose transform is offset
    from the array actually read, which puts a spurious ~2.6 m floor under every
    distance — including points that ARE built, where the answer must be 0.
    """
    src = _src("buildings-dated", island)
    if src is None:
        return None
    r, c = src.index(lon, lat)
    a = src.read(1, window=Window(c - half, r - half, 2 * half + 1, 2 * half + 1),
                 boundless=True, fill_value=0)
    ys, xs = np.nonzero(a > 0)
    if not len(ys):
        return None
    beyond = [np.maximum(np.abs(v - half) - unit_px // 2, 0) for v in (xs, ys)]
    dx = beyond[0] * src.transform.a * 111320 * np.cos(np.radians(lat))
    dy = beyond[1] * src.transform.e * 110540
    return float(np.hypot(dx, dy).min())


def values_in(layer: str, lon: float, lat: float, island: str, unit_px: int = 1) -> np.ndarray | None:
    """Every pixel of the layer in the square around a point."""
    src = _src(layer, island)
    if src is None:
        return None
    r, c = src.index(lon, lat)
    half = unit_px // 2
    return src.read(1, window=Window(c - half, r - half, unit_px, unit_px), boundless=True, fill_value=0)


def claimed_year(codes: np.ndarray | None) -> int | None:
    """The year the map claims for a square: the oldest in it, as the sample was drawn
    (`coarsen` in m3_sample.py). None when nothing in it has a year."""
    dated = [] if codes is None else codes[(codes > 0) & (codes != enc.UNDATED)]
    return int(min(dated)) + enc.YEAR_OFFSET if len(dated) else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--labels", required=True, type=Path)
    ap.add_argument("--table", type=Path, help="for a second reader's answers: the table that m3_recheck.py "
                                               "--reader wrote (default: data/interim/judge-<reader>-table.json)")
    ap.add_argument("--sample", type=Path, default=PROCESSED / "m3" / "map_claims.json")
    ap.add_argument("--unit-px", type=int, default=1,
                    help="side of the judged square in 10 m pixels; 3 = the 30 m squares")
    args = ap.parse_args()
    if args.unit_px < 1 or args.unit_px % 2 == 0:
        ap.error("--unit-px must be odd: a point is the middle of its square's middle pixel")

    labels = read_labels(args.labels, args.table)
    same_squares(labels, args.sample)
    rows = list(labels.values())
    claims = json.loads(args.sample.read_text())["claims"]
    stratum = {c["id"]: c["stratum"] for c in claims}
    island = {c["id"]: c.get("island") for c in claims}

    judged = [r for r in rows
              if reference_class(r.get("label_2015"), r.get("label_2024"))
              and island.get(r["id"])]

    # -- 1. distance to the nearest built pixel -------------------------------
    print(f"1. DISTANCE from the sampled {'pixel' if args.unit_px == 1 else 'square'} to the nearest pixel the map calls built")
    print("   0.0 m means the point itself is built, so every agreement inside a")
    print("   built stratum must read 0.0 — that is the check on the sampling.\n")
    groups: dict[tuple[str, str], list[tuple[str, float | None]]] = {}
    right: dict[tuple[str, str], bool | None] = {}
    # A point whose island has no raster on disk was not measured at all. It must
    # not join the censored ones below, which WERE measured and found nothing.
    unmeasured = [r for r in judged if _src("buildings-dated", island[r["id"]]) is None]
    if unmeasured:
        print(f"   {len(unmeasured)} points not measured: no buildings-dated raster for "
              f"{', '.join(sorted({island[r['id']] for r in unmeasured}))}\n")
    for r in (r for r in judged if r not in unmeasured):
        key = stratum[r["id"]], reference_class(r["label_2015"], r["label_2024"])
        groups.setdefault(key, []).append(
            (r["id"], nearest_built_m(r["lon"], r["lat"], island[r["id"]], unit_px=args.unit_px)))
        # The same rule as the accuracy: "undated" says only that a building is there.
        right[key] = claim_holds(stratum[r["id"]], r["label_2015"], r["label_2024"])
    for said, saw in sorted(groups):
        key = said, saw
        v = groups[key]
        # None means "nothing built inside the search window" (about 200 m either
        # way): a censored distance, known only to be beyond the window. Coercing it
        # to 200.0 put a value nothing measured into the median, so the median is
        # over the real distances and the censored ones are counted beside it.
        ds = [d for _, d in v if d is not None]
        censored = len(v) - len(ds)
        mark = "" if right[key] else "   <-- DISAGREES"
        median = f"{np.median(ds):5.1f} m" if ds else "    — m"
        print(f"   {f'{said} -> {saw}':46s} n={len(v):3d}  median {median}"
              f"{f'  ({censored} beyond 200 m, excluded)' if censored else ''}{mark}")
        if not right[key] and len(v) <= 6:
            for pid, d in sorted(v, key=lambda x: (x[1] is None, x[1])):
                shown = "nothing within 200 m" if d is None else f"{d:5.1f} m"
                print(f"        {pid}  {shown}")

    # -- 2. does an independent product agree with the interpreter? -----------
    print("\n2. INDEPENDENT CHECK on the undated class (Copernicus sealing %, and the")
    print("   greenhouse parcels M0 proposed as the explanation)\n")
    # A point where the photographs show a building in 2024 and none in 2015 is in neither group.
    # Left as it is, because its results are history: docs/validation.md §6 quotes the medians of
    # the run on 10 m squares, which had no such point. The run on 30 m squares had one, of 85.
    for name, pick in (
        ("photos show a building", lambda r: r["label_2015"] == "built"),
        ("photos show NOTHING built",
         lambda r: r["label_2015"] == "not" and r["label_2024"] == "not"),
    ):
        grp = [r for r in judged if stratum[r["id"]] == "undated" and pick(r)]
        # The most sealed pixel, and any pixel of a greenhouse: the question is "anywhere in it".
        seal, gh = ([int(v.max()) for r in grp
                     if (v := values_in(layer, r["lon"], r["lat"], island[r["id"]], args.unit_px)) is not None]
                    for layer in ("density-current", "covered-agriculture"))
        med = sorted(seal)[len(seal) // 2] if seal else "—"
        print(f"   undated, {name} (n={len(grp)}):")
        print(f"      median Copernicus sealing      : {med} %")
        print(f"      inside a mapped greenhouse     : {sum(1 for v in gh if v)} / {len(gh)}")
        print(f"      islands                        : {dict(Counter(island[r['id']] for r in grp))}\n")

    # -- 3. are the new-construction failures bunched in recent years? --------
    print("3. YEAR the map claims, for each outcome of the new-construction class.")
    print("   Bunching at 2023-24 would mean the reference imagery predates the")
    print("   building; spread evenly, the failure is real.\n")
    for name, pick in (
        ("photos AGREE",
         lambda r: r["label_2015"] == "not" and r["label_2024"] == "built"),
        ("photos show it ALREADY BUILT in 2015", lambda r: r["label_2015"] == "built"),
        ("photos show NOTHING at either date",
         lambda r: r["label_2015"] == "not" and r["label_2024"] == "not"),
    ):
        yrs = [y for r in judged if stratum[r["id"]] == "new_2015_2024" and pick(r)
               if (y := claimed_year(values_in("buildings-dated", r["lon"], r["lat"], island[r["id"]], args.unit_px)))]
        print(f"   map says new, {name} (n={len(yrs)}):")
        print(f"      {dict(sorted(Counter(yrs).items()))}\n")


if __name__ == "__main__":
    main()
