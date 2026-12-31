"""Score the 5 m building layer with the judgements made for the 10 m one (M3, issue #86).

The photographs were judged once, on 911 squares of 30 m, and what they show on the
ground does not depend on our map. What changed is the map: with 5 m pixels it draws
buildings the 10 m layer dropped, so some squares now carry another claim. This asks the
new map for its claim in each judged square and scores that.

**Why `m3_score.py` cannot simply be run again.** The squares were drawn separately from
each class of the OLD map (its *strata*), and a square's chance of being drawn depended
on that class: one square in every 32 for `undated`, one in 15,800 for `not_built`. A
square that moves from `not_built` to `built_before_2015` still stands for 12.8 km² of
land, not for the 3 km² of its new neighbours. Stehman (2014) gives the estimator for
exactly this case, a sample drawn by the classes of one map and used to score another
("Estimating area and map accuracy for stratified random sampling when the strata are
different from the map classes", Int. J. Remote Sensing 35, 4923-4939).

**The formula**, for the user's accuracy of a class k of the new map. In each old class h,
with area N_h and n_h usable squares, square u gets

    x_u = 1 if the new map calls it k, else 0
    y_u = 1 if the new map calls it k AND the photographs agree, else 0

    R    = Σ_h N_h ȳ_h / Σ_h N_h x̄_h
    V(R) = 1/X² Σ_h N_h² (s²_y + R² s²_x - 2 R s_xy) / n_h             (his eq. 28)

where ȳ_h, x̄_h are the means in h, s²_y, s²_x, s_xy their variances and covariance (each
divided by n_h - 1) and X the denominator of R. The ± is 1.96 √V. His V also has a factor
for having judged part of a finite population; it is left out, as `m3_score.py` leaves it
out, because at most 1 square in 43 was judged: it would narrow the widest ± by 1 %. When
no square changes class this is `m3_score.py`'s formula, and the script checks that it is.
The paper itself was not opened. Both formulas were compared with the source of the CRAN
package `mapaccuracy` 0.1.2, which numbers the second one 28 and reproduces the paper's
worked example, and an independent program found the same results (2026-12-25).

**What the formula cannot see, and why three classes are not given one number.** We know
the whole new map, not only the judged squares, so we know what each new class is made of:
how much of its area came from each old class. The estimator does not use that. Where an
old class put land into the new class but no judged square, it counts that land as
absent, and its ± says nothing about it. So for every part of every new class this prints
the area and the usable squares in it, and calls a part scored only with 30 or more, the
floor `m3_score.py` already uses for "too few to say anything". A class is scored as a
whole only if its scored parts cover 99 % of it. For the others the result is: the
accuracy of the scored part, how much of the class that part is, and how far the whole class
could be from it: with the rest all wrong or all right, and then with every unsure square
counted the same way too. Neither range holds the luck of the draw, so the truth can lie
outside even the wider one.

**Why squares changed.** For the land the old map called empty and the new one does not,
and for the squares whose older building only the new map shows, this also asks the
register whether that building was on the old map at all. If it was, only its edge has
come into the square; if it covered no centre of a 10 m pixel, the old map had lost it.

The old map is drawn again here from the register, at 10 m. It has to give back every one
of the 911 claims and the four areas recorded when the sample was drawn, or this stops.

Outputs (counts only: no list of which square moved, so that a second reader can still
judge the squares blind)
  docs/figures/data/m3_rescore_areas.csv      km² and 30 m squares, old class by new class
  docs/figures/data/m3_rescore_counts.csv     judged squares: old class, new class, photographs, reading
  docs/figures/data/m3_rescore_reasons.csv    why squares changed: an edge, or a building the old map lost

    python scripts/m3_rescore.py                  # needs the sample and the published layer
    python scripts/m3_rescore.py --from-counts    # the arithmetic alone, from the CSVs
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_score import reference_class  # noqa: E402

from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED  # noqa: E402

OUT = FIGURES / "data"
AREAS, COUNTS = OUT / "m3_rescore_areas.csv", OUT / "m3_rescore_counts.csv"
REASONS = OUT / "m3_rescore_reasons.csv"
READINGS = {"first": OUT / "m3_labels_30m.json", "second": OUT / "m3_labels_30m_pass2.json"}
CLASSES = ["not_built", "built_before_2015", "new_2015_2024", "undated"]
#: A square whose only buildings are dated after the newest photographs. It was never part
#: of the assessment: the sample was not drawn from such squares, and no claim about them
#: is scored. A few squares move into it, so the new map needs a name for it.
LATER = "after_2024"
#: What the photographs must show for the claim to hold. "undated" says only that a
#: building is there, so a building of either age makes it right (as in m3_score.py).
HOLDS = {"undated": {"built_before_2015", "new_2015_2024"}}
UNIT_PX = 3                 # a judged square is 3 x 3 shared 10 m pixels
FEWEST = 30                 # usable squares below which a part is not scored
WHOLE = 0.99                # share of a class its scored parts must cover


# ------------------------------------------------------------------- the maps
def claims_on(year: np.ndarray, land: np.ndarray, transform) -> tuple[np.ndarray, np.ndarray]:
    """(class number, land) for every 30 m square of one map.

    The class ignores `land`, so that one definition of land can be applied to two maps.
    """
    from m3_sample import coarsen, strata_masks

    from sensisat.grid import parts_of
    oldest, mostly_land = coarsen(year, land, UNIT_PX * parts_of(transform))
    masks = strata_masks(oldest, np.ones_like(mostly_land))
    return np.select([masks[c] for c in CLASSES], range(len(CLASSES)), default=len(CLASSES)), mostly_land


def covers_a_centre(shapes: np.ndarray, transform, shape: tuple[int, int]) -> np.ndarray:
    """Which outlines cover the centre of a pixel of this grid, so that they are drawn."""
    import shapely
    from rasterio.features import rasterize

    ids = rasterize(zip(shapes, range(1, len(shapes) + 1), strict=True),
                    out_shape=shape, transform=transform, fill=0, dtype="int32")
    drawn = np.isin(np.arange(1, len(shapes) + 1), ids)
    # Two outlines can share a pixel and only one keeps it, so the rest are tried alone.
    for i in np.flatnonzero(~drawn):
        x0, y0, x1, y1 = shapes[i].bounds
        cols = np.arange(int((x0 - transform.c) / transform.a) - 1, int((x1 - transform.c) / transform.a) + 2)
        rows = np.arange(int((y1 - transform.f) / transform.e) - 1, int((y0 - transform.f) / transform.e) + 2)
        x, y = np.meshgrid(transform.c + (cols + .5) * transform.a, transform.f + (rows + .5) * transform.e)
        drawn[i] = shapely.contains_xy(shapes[i], x.ravel(), y.ravel()).any()
    return drawn


def reasons(island: str, coarse, fine, wanted: np.ndarray, built_by: int | None = None) -> np.ndarray:
    """For each `wanted` 30 m square: 1 if every building the 5 m map draws in it was on
    the 10 m map too, 2 if none was, 3 if some were. 0 elsewhere. `coarse` and `fine` are
    (transform, shape); `built_by` leaves out buildings with a later year or none."""
    from rasterio.features import rasterize

    from sensisat.datasets import cadastre

    side = UNIT_PX * 2
    old = np.zeros(wanted.shape, bool)
    lost = np.zeros(wanted.shape, bool)
    for code in cadastre.codes_for(island):
        g = cadastre.buildings(code).to_crs("EPSG:4326")
        g = g[~(g.geometry.isna() | g.geometry.is_empty)]
        if built_by:
            g = g[(g["year"] > 0) & (g["year"] <= built_by)]
        if g.empty:
            continue
        shapes = g.geometry.to_numpy()
        on_old = covers_a_centre(shapes, *coarse)
        for target, chosen in ((old, shapes[on_old]), (lost, shapes[~on_old])):
            if len(chosen):
                rows, cols = np.nonzero(rasterize(chosen, out_shape=fine[1], transform=fine[0], dtype="uint8"))
                target[rows // side, cols // side] = True
    return np.where(wanted, old + 2 * lost, 0)


def new_map(island: str, was) -> tuple[np.ndarray, object]:
    """The published 5 m layer of one island, as (year codes, transform).

    Refused when it is not cut exactly two by two from the 10 m grid of `was`. A checkout
    that was not rebuilt still holds the 10 m files under the same island names, and
    scoring one of those would find that nothing changed and overwrite the results.
    """
    import rasterio

    from sensisat.grid import nests

    path = PROCESSED / "buildings-dated" / f"{island.lower().replace(' ', '-')}.tif"
    with rasterio.open(path) as src:
        if not nests((src.transform, src.shape), (was.transform, was.shape), parts=2):
            raise SystemExit(f"{path} is not the 5 m layer (its pixels are {src.transform.a:.3e} degrees wide): "
                             "rebuild it with python scripts/build.py --layer buildings-dated --no-seam, or --all if that "
                             "says that other layers are old too")
        return src.read(1), src.transform


def compare_maps() -> tuple[pd.DataFrame, dict[str, str], pd.DataFrame]:
    """Areas by (old class, new class) over the land the sample was drawn from, the new
    map's claim for each judged square, and why squares changed."""
    from affine import Affine
    from m3_old_map import ten_metre_map

    from sensisat.derive import island_mask
    from sensisat.raster import row_areas_m2

    sample = PROCESSED / "m3_30m"
    claims = json.loads((sample / "map_claims.json").read_text())["claims"]
    seen = {r["id"]: reference_class(r["label_2015"], r["label_2024"])
            for r in json.loads(READINGS["first"].read_text())["labels"]}
    points = {p["id"]: p for p in json.loads((sample / "points.json").read_text())["points"]}
    n, m = len(CLASSES), len(CLASSES) + 1
    km2, squares, now, wrong = np.zeros((n, m)), np.zeros((n, m), int), {}, []
    empty, before, recent = (CLASSES.index(c) for c in ("not_built", "built_before_2015", "new_2015_2024"))
    kinds = ["only the edge of a building the old map draws", "only a building the old map lost", "both"]
    why = {(what, k): [0.0, 0] for what in ("no building before, a building now",
                                            "judged: new before, older now, and older in the photographs") for k in kinds}
    small = {k: 0 for k in ("1", "2", "3 or more")}
    for island in sorted(ISLAND_BBOX):
        was = ten_metre_map(island)
        transform, shape = was.transform, was.shape
        land = island_mask(island, transform, shape, was.crs)
        old, frame = claims_on(was.read(1), land, transform)
        frame &= old < n

        fine, at = new_map(island, was)
        fine_shape = fine.shape
        new, _ = claims_on(fine, np.ones(fine.shape, bool), at)
        assert new.shape == old.shape, f"{island}: the two maps do not cut into the same squares"

        squares_at = transform * Affine.scale(UNIT_PX, UNIT_PX)
        cell = np.broadcast_to(row_areas_m2(old.shape, squares_at), old.shape) / 1e6
        both = old[frame] * m + new[frame]
        km2 += np.bincount(both, weights=cell[frame], minlength=n * m).reshape(n, m)
        squares += np.bincount(both, minlength=n * m).reshape(n, m)
        gained = frame & (old == empty) & (new != empty)
        found = reasons(island, (transform, shape), (at, fine.shape), gained)
        assert (found[gained] > 0).all(), f"{island}: a square gained a building the register does not have"
        for i, k in enumerate(kinds, 1):
            entry = why["no building before, a building now", k]
            entry[0] += cell[found == i].sum()
            entry[1] += int((found == i).sum())
        side = UNIT_PX * 2
        fine = np.pad(fine, [(0, s * side - f) for s, f in zip(old.shape, fine.shape, strict=True)])
        pixels = (fine > 0).reshape(old.shape[0], side, old.shape[1], side).sum(axis=(1, 3))[gained]
        for k, hit in (("1", pixels == 1), ("2", pixels == 2), ("3 or more", pixels > 2)):
            small[k] += int(hit.sum())
        disputed = np.zeros(old.shape, bool)
        for c in (c for c in claims if c["island"] == island):
            col, row = (int(v) for v in ~squares_at * (points[c["id"]]["lon"], points[c["id"]]["lat"]))
            now[c["id"]] = [*CLASSES, LATER][new[row, col]]
            # By class only: the sample's own `map_year` is 0 for every square, a fault of
            # the script that drew it (repaired since).
            if [*CLASSES, LATER][old[row, col]] != c["stratum"]:
                wrong.append(c["id"])
            disputed[row, col] |= (old[row, col] == recent and new[row, col] == before
                                   and seen[c["id"]] == "built_before_2015")
        if disputed.any():
            found = reasons(island, (transform, shape), (at, fine_shape), disputed, built_by=2015)
            for i, k in enumerate(kinds, 1):
                why["judged: new before, older now, and older in the photographs", k][1] += int((found == i).sum())

    recorded = {c["stratum"]: c["stratum_km2"] for c in claims}
    off = {c: (recorded[c], a) for c, a in zip(CLASSES, km2.sum(axis=1), strict=True) if abs(recorded[c] - a) > 0.001}
    if wrong or off:
        raise SystemExit(f"the old map is not the one the sample was drawn from: {len(wrong)} claims differ, areas {off}")
    print(f"The old map, drawn again, gives back all {len(claims)} claims and the four areas.\n")
    table = [{"what": what, "how": k, "km2": round(a, 4), "squares": s} for (what, k), (a, s) in why.items()]
    table += [{"what": "no building before: 5 m pixels now drawn in the square", "how": k, "km2": np.nan, "squares": s}
              for k, s in small.items()]
    return pd.DataFrame([{"old": a, "new": b, "km2": round(km2[i, j], 4), "squares": squares[i, j]}
                         for i, a in enumerate(CLASSES) for j, b in enumerate([*CLASSES, LATER])]), now, pd.DataFrame(table)


def count_judgements(now: dict[str, str]) -> pd.DataFrame:
    claims = json.loads((PROCESSED / "m3_30m" / "map_claims.json").read_text())["claims"]
    rows = []
    for reading, path in READINGS.items():
        labels = {r["id"]: r for r in json.loads(path.read_text())["labels"]}
        for c in claims:
            lab = labels.get(c["id"], {})
            a, b = lab.get("label_2015"), lab.get("label_2024")
            if a or b:
                rows.append((reading, c["stratum"], now[c["id"]], reference_class(a, b) or "unsure"))
    d = pd.DataFrame(rows, columns=["reading", "old", "new", "photographs"])
    return d.groupby([*d.columns]).size().rename("squares").reset_index()


# -------------------------------------------------------------- the arithmetic
def ratio(strata: list[tuple[float, np.ndarray, np.ndarray]]) -> tuple[float, float, float]:
    """Stehman's R, its standard error and X. One (N_h, x, y) per old class."""
    X = sum(N * x.mean() for N, x, _ in strata)
    R = sum(N * y.mean() for N, _, y in strata) / X
    # s²_y + R² s²_x - 2 R s_xy is the variance of y - R x.
    v = sum(N ** 2 * (y - R * x).var(ddof=1) / len(x) for N, x, y in strata)
    return R, math.sqrt(v) / X, X


def share(k: int, n: int) -> tuple[float, float]:
    """A plain share and its 95 % half-width, for squares that all come from one old class."""
    p = k / n
    return p, 1.96 * math.sqrt(p * (1 - p) / (n - 1))


def score(areas: pd.DataFrame, counts: pd.DataFrame, cls: str, unsure: str = "left out") -> dict:
    """Everything known about one class of the new map. `unsure`: "left out", "against", "for"."""
    holds = HOLDS.get(cls, {cls})
    strata, parts = [], []
    total = areas.loc[areas["new"] == cls, "km2"].sum()
    for old in CLASSES:
        of = areas[areas["old"] == old]
        x, y = [], []
        for r in counts[counts["old"] == old].itertuples():
            if r.photographs == "unsure" and unsure == "left out":
                continue
            right = unsure == "for" if r.photographs == "unsure" else r.photographs in holds
            x += [float(r.new == cls)] * r.squares
            y += [float(r.new == cls and right)] * r.squares
        x, y = np.array(x), np.array(y)
        if not len(x):          # a reading that left this class out
            return {}
        strata.append((of["km2"].sum(), x, y))
        parts.append({"old": old, "km2": of.loc[of["new"] == cls, "km2"].iloc[0],
                      "usable": int(x.sum()), "right": int(y.sum())})
    R, se, X = ratio(strata)
    scored = [p for p in parts if p["usable"] >= FEWEST]
    covered = sum(p["km2"] for p in scored) / total
    low = sum(p["km2"] * p["right"] / p["usable"] for p in scored) / total
    for p in parts:
        d = counts[(counts["old"] == p["old"]) & (counts["new"] == cls)]
        p["judged"] = int(d["squares"].sum())
    # The same two ends with the unsure squares of the scored parts all wrong, all right.
    low_all = sum(p["km2"] * p["right"] / p["judged"] for p in scored) / total
    high_all = sum(p["km2"] * (p["right"] + p["judged"] - p["usable"]) / p["judged"] for p in scored) / total
    return {"lowest_all": low_all, "highest_all": high_all + 1 - covered, "class": cls, "km2": total, "estimate": R, "ci": 1.96 * se, "km2_estimated": X, "parts": parts,
            "covered": covered, "whole": covered >= WHOLE, "lowest": low, "highest": low + 1 - covered}


def report(areas: pd.DataFrame, counts: pd.DataFrame, why: pd.DataFrame) -> None:
    print("km² by old class (rows) and new class (columns)")
    print(areas.pivot(index="old", columns="new", values="km2").loc[CLASSES, [*CLASSES, LATER]].round(3).to_string(), "\n")

    first, second = (counts[counts["reading"] == r] for r in ("first", "second"))
    unchanged = first.assign(new=first["old"])
    same = areas.assign(km2=areas.groupby("old")["km2"].transform("sum").where(areas["old"] == areas["new"], 0.0))
    for cls in CLASSES:
        s = score(same, unchanged, cls)
        p = next(p for p in s["parts"] if p["old"] == cls)
        k, half = share(p["right"], p["usable"])
        if not (math.isclose(s["estimate"], k) and math.isclose(s["ci"], half)):
            raise SystemExit(f"with no change of map, {cls} gives {s['estimate']} ± {s['ci']}, not {k} ± {half}")
    print("With no change of map the formula gives back the published figures.\n")

    for cls in CLASSES:
        s = score(areas, first, cls)
        against, favour = (score(areas, first, cls, u) for u in ("against", "for"))
        print(f"{cls}: {s['km2']:.2f} km² on the new map")
        print(f"  Stehman's estimate {100 * s['estimate']:.1f} % ± {100 * s['ci']:.1f} "
              f"(it takes the class for {s['km2_estimated']:.1f} km²); unsure squares all against / all for: "
              f"{100 * against['estimate']:.1f} % / {100 * favour['estimate']:.1f} %")
        for p in s["parts"]:
            if not p["km2"]:
                continue
            both = first[(first["old"] == p["old"]) & (first["new"] == cls)]
            unsure = both.loc[both["photographs"] == "unsure", "squares"].sum()
            line = f"  from {p['old']:18s} {p['km2']:9.3f} km² ({100 * p['km2'] / s['km2']:5.1f} %)  "
            line += f"{p['right']:3d} right of {p['usable']:3d} usable, {unsure:2d} unsure"
            if p["usable"] >= FEWEST:
                k, half = share(p["right"], p["usable"])
                line += f"  {100 * k:.1f} % ± {100 * half:.1f}; unsure all against / all for: " \
                        f"{100 * p['right'] / (p['usable'] + unsure):.1f} % / " \
                        f"{100 * (p['right'] + unsure) / (p['usable'] + unsure):.1f} %"
            print(line)
        if s["whole"]:
            print(f"  -> SCORED: the parts with {FEWEST} squares or more are {100 * s['covered']:.2f} % of the class")
        else:
            print(f"  -> NOT SCORED AS A WHOLE: only {100 * s['covered']:.1f} % of its area has {FEWEST} squares or more. "
                  f"The whole class can be anywhere from {100 * s['lowest']:.1f} % to {100 * s['highest']:.1f} %, "
                  f"or {100 * s['lowest_all']:.1f} % to {100 * s['highest_all']:.1f} % with the unsure squares "
                  "counted the same way; both before any sampling error")
        print()

    def of(d: pd.DataFrame, seen: str | None = None) -> int:
        d = d[(d["old"] == "new_2015_2024") & (d["new"] == "new_2015_2024") & (d["photographs"] != "unsure")]
        return int(d.loc[d["photographs"] == seen, "squares"].sum() if seen else d["squares"].sum())

    standing, n = of(first, "built_before_2015"), of(first)
    k, half = share(standing, n)
    print(f"Squares new on both maps that already held a building in 2015: {standing} of {n}, "
          f"{100 * k:.1f} % ± {100 * half:.1f}")
    print("\nSecond reading (the two weak classes only, not blind), squares with the same class on both maps:")
    for cls in ("new_2015_2024", "undated"):
        d = second[(second["old"] == cls) & (second["new"] == cls) & (second["photographs"] != "unsure")]
        right = d.loc[d["photographs"].isin(HOLDS.get(cls, {cls})), "squares"].sum()
        k, half = share(right, d["squares"].sum())
        print(f"  {cls:18s} {right:3d} of {d['squares'].sum():3d}  {100 * k:.1f} % ± {100 * half:.1f}")


    moved = second[(second["old"] == "new_2015_2024") & (second["new"] == "built_before_2015")]
    print("Squares that went from new to before 2015, in the second reading: "
          + ", ".join(f"{r.photographs} {r.squares}" for r in moved.itertuples()))

    print("\nWhy squares changed, asked of the register")
    for what, d in why.groupby("what", sort=False):
        print(f"  {what}: {d['squares'].sum():,} squares")
        for r in d.itertuples():
            area = "" if np.isnan(r.km2) or not r.km2 else f"  {r.km2:6.2f} km² ({100 * r.km2 / d['km2'].sum():.0f} %)"
            print(f"    {r.how:46s} {r.squares:7,d} ({100 * r.squares / d['squares'].sum():.0f} %){area}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-counts", action="store_true", help="read the two CSVs instead of the maps")
    if ap.parse_args().from_counts:
        areas, counts, why = (pd.read_csv(p) for p in (AREAS, COUNTS, REASONS))
    else:
        areas, now, why = compare_maps()
        counts = count_judgements(now)
        areas.to_csv(AREAS, index=False)
        counts.to_csv(COUNTS, index=False)
        why.to_csv(REASONS, index=False)
    report(areas, counts, why)


if __name__ == "__main__":
    main()
