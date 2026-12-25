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

    R    = Σ_h N_h ȳ_h / Σ_h N_h x̄_h                                  (his eq. 27)
    V(R) = 1/X² Σ_h N_h² (s²_y + R² s²_x - 2 R s_xy) / n_h             (his eq. 28)

where ȳ_h, x̄_h are the means in h, s²_y, s²_x, s_xy their variances and covariance (each
divided by n_h - 1) and X the denominator of R. The ± is 1.96 √V. His V also has a factor
for having judged part of a finite population; it is left out, as `m3_score.py` leaves it
out, because at most 1 square in 43 was judged: it would narrow the widest ± by 1 %. When
no square changes class this is `m3_score.py`'s formula, and the script checks that it is.

**What the formula cannot see, and why three classes are not given one number.** We know
the whole new map, not only the judged squares, so we know what each new class is made of:
how much of its area came from each old class. The estimator does not use that. Where an
old class put land into the new class but no judged square, it counts that land as
absent, and its ± says nothing about it. So for every part of every new class this prints
the area and the usable squares in it, and calls a part scored only with 30 or more, the
floor `m3_score.py` already uses for "too few to say anything". A class is scored as a
whole only if its scored parts cover 99 % of it. For the others the result is: the
accuracy of the scored part, how much of the class that part is, and the two extremes the
whole class can reach (the rest all wrong, the rest all right).

The old map is drawn again here from the register, at 10 m. It has to give back every one
of the 911 claims and the four areas recorded when the sample was drawn, or this stops.

Outputs (counts only: no list of which square moved, so that a second reader can still
judge the squares blind)
  docs/figures/data/m3_rescore_areas.csv      km² and 30 m squares, old class by new class
  docs/figures/data/m3_rescore_counts.csv     judged squares: old class, new class, photographs, reading

    python scripts/m3_rescore.py                  # needs the sample and the published layer
    python scripts/m3_rescore.py --from-counts    # the arithmetic alone, from the two CSVs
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


def compare_maps() -> tuple[pd.DataFrame, dict[str, str]]:
    """Areas by (old class, new class) over the land the sample was drawn from, and the
    new map's claim for each judged square."""
    import rasterio
    from affine import Affine

    from sensisat import encoding as enc
    from sensisat.datasets import cadastre
    from sensisat.derive import island_mask
    from sensisat.grid import for_island
    from sensisat.raster import row_areas_m2

    sample = PROCESSED / "m3_30m"
    claims = json.loads((sample / "map_claims.json").read_text())["claims"]
    points = {p["id"]: p for p in json.loads((sample / "points.json").read_text())["points"]}
    n, m = len(CLASSES), len(CLASSES) + 1
    km2, squares, now, wrong = np.zeros((n, m)), np.zeros((n, m), int), {}, []
    for island in sorted(ISLAND_BBOX):
        transform, shape = for_island(island)
        year, _, crs = cadastre.year_first_built(island, transform=transform, shape=shape, progress=False)
        land = island_mask(island, transform, shape, crs)
        old, frame = claims_on(np.where(land, year, enc.NOT_BUILT), land, transform)
        frame &= old < n

        path = PROCESSED / "buildings-dated" / f"{island.lower().replace(' ', '-')}.tif"
        with rasterio.open(path) as src:
            fine, at = src.read(1), src.transform
        new, _ = claims_on(fine, np.ones(fine.shape, bool), at)
        assert new.shape == old.shape, f"{island}: the two maps do not cut into the same squares"

        squares_at = transform * Affine.scale(UNIT_PX, UNIT_PX)
        cell = np.broadcast_to(row_areas_m2(old.shape, squares_at), old.shape) / 1e6
        both = old[frame] * m + new[frame]
        km2 += np.bincount(both, weights=cell[frame], minlength=n * m).reshape(n, m)
        squares += np.bincount(both, minlength=n * m).reshape(n, m)
        for c in (c for c in claims if c["island"] == island):
            col, row = (int(v) for v in ~squares_at * (points[c["id"]]["lon"], points[c["id"]]["lat"]))
            now[c["id"]] = [*CLASSES, LATER][new[row, col]]
            # By class only: the sample's own `map_year` is 0 for every square, a fault of
            # the script that drew it (repaired since).
            if [*CLASSES, LATER][old[row, col]] != c["stratum"]:
                wrong.append(c["id"])

    recorded = {c["stratum"]: c["stratum_km2"] for c in claims}
    off = {c: (recorded[c], a) for c, a in zip(CLASSES, km2.sum(axis=1), strict=True) if abs(recorded[c] - a) > 0.001}
    if wrong or off:
        raise SystemExit(f"the old map is not the one the sample was drawn from: {len(wrong)} claims differ, areas {off}")
    print(f"The old map, drawn again, gives back all {len(claims)} claims and the four areas.\n")
    return pd.DataFrame([{"old": a, "new": b, "km2": round(km2[i, j], 4), "squares": squares[i, j]}
                         for i, a in enumerate(CLASSES) for j, b in enumerate([*CLASSES, LATER])]), now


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
    return {"class": cls, "km2": total, "estimate": R, "ci": 1.96 * se, "km2_estimated": X, "parts": parts,
            "covered": covered, "whole": covered >= WHOLE, "lowest": low, "highest": low + 1 - covered}


def report(areas: pd.DataFrame, counts: pd.DataFrame) -> None:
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
                  "before any sampling error")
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-counts", action="store_true", help="read the two CSVs instead of the maps")
    if ap.parse_args().from_counts:
        areas, counts = pd.read_csv(AREAS), pd.read_csv(COUNTS)
    else:
        areas, now = compare_maps()
        counts = count_judgements(now)
        areas.to_csv(AREAS, index=False)
        counts.to_csv(COUNTS, index=False)
    report(areas, counts)


if __name__ == "__main__":
    main()
