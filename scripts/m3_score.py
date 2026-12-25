"""Turn the interpreter's labels into an accuracy figure (M3, plan §7 level 3).

The estimator is Olofsson et al. 2014, and the reason it is not just "count the
right answers" is worth stating. The sample is stratified, so the classes are
deliberately NOT represented in proportion to their real extent: "new built"
covers 0.69 km² of Gran Canaria and "not built" covers 1,530, yet both get the
same number of points. Counting raw agreement would therefore weight a
half-square-kilometre class as heavily as half the island.

Every cell of the matrix is instead weighted back by the true area share of the
map class it came from. That yields three things worth having:

  user's accuracy      of the area we CALL X, how much really is X
  producer's accuracy  of the area that really IS X, how much did we find
  error-adjusted area  what the area of X actually is, with a confidence interval
                       — which is usually NOT what the map says it is

    python scripts/m3_score.py --labels ~/Downloads/m3-labels.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat.config import PROCESSED  # noqa: E402


# What the pair of photo judgements implies about the ground.
#
# "Built" here means A BUILDING — a roofed structure — and deliberately not "any
# artificial surface". The layer under test is the cadastre, which rasterises
# `building.gml` and nothing else: it holds no roads, and its open-air structures
# (87 swimming pools in the one municipality checked) are in a file we do not use.
# Labelling a road or a paved yard as built would score an omission against a map
# that never claimed them, measuring the definition rather than the accuracy.
#
# Partial cover is judged at the CENTRE, because that is the rule the map itself
# was drawn by: `rasterize(..., all_touched=False)` marks a pixel built when a
# footprint covers its centre point, not when it merely overlaps the pixel. Scoring
# by how much of the square is filled would compare against a quantity the map
# never claimed.
def reference_class(l2015: str, l2024: str) -> str | None:
    if l2015 == "unsure" or l2024 == "unsure" or not l2015 or not l2024:
        return None                       # excluded, and reported separately
    if l2015 == "built" and l2024 == "built":
        return "built_before_2015"
    if l2015 == "not" and l2024 == "built":
        return "new_2015_2024"
    if l2015 == "not" and l2024 == "not":
        return "not_built"
    if l2015 == "built" and l2024 == "not":
        return "lost_2015_2024"           # real demolition, or an error
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--claims", default="data/processed/m3/map_claims.json")
    ap.add_argument("--tolerance-px", type=int, default=0,
                    help="count a point as agreeing if the map holds the reference "
                         "class within this many 10 m pixels (0 = strict)")
    args = ap.parse_args()

    labels = {r["id"]: r for r in json.loads(Path(args.labels).read_text())["labels"]}
    claims_doc = json.loads(Path(args.claims).read_text())
    claims = {c["id"]: c for c in claims_doc["claims"]}

    strata = sorted({c["stratum"] for c in claims.values()})
    areas = {s: next(c["stratum_km2"] for c in claims.values() if c["stratum"] == s)
             for s in strata}
    total_km2 = sum(areas.values())

    # counts[map class][reference class]
    # --- optional 1-pixel tolerance ------------------------------------------
    # The median Canary building is 121 m2 against a 100 m2 pixel, so 78-87 % of
    # sampled built points sit directly against a class boundary: the layer has
    # almost no interior to sample. The photograph shows a ROOF and the map encodes
    # a GROUND footprint, and orthorectification corrects terrain, not buildings, so
    # a tall roof is displaced several metres. Judging which side of a 10 m line the
    # truth falls on is beyond both sources.
    #
    # With a tolerance, a point counts as agreeing when the map holds the reference
    # class anywhere within N pixels — the map has the right thing, misplaced. This
    # gives MORE chances to agree for every point, so it is an upper bound, and the
    # strict run is the lower bound. The honest statement is the pair.
    nearby: dict[str, set[str]] = {}
    if args.tolerance_px:
        import rasterio
        from rasterio.windows import Window

        from sensisat import encoding as enc2
        from sensisat.grid import parts_of
        pts_f = Path(args.claims).parent / "points.json"
        coords = {p["id"]: p for p in json.loads(pts_f.read_text())["points"]}
        opened: dict[str, object] = {}
        k = args.tolerance_px
        for c in claims.values():
            p = coords.get(c["id"])
            if not p:
                continue
            slug = c["island"].lower().replace(" ", "-")
            if slug not in opened:
                opened[slug] = rasterio.open(PROCESSED / "buildings-dated" / f"{slug}.tif")
            src = opened[slug]
            r, col = src.index(p["lon"], p["lat"])
            # The tolerance is in 10 m pixels. On a finer layer, take the whole 10 m
            # pixel the point is in and the k around it, not k of the layer's own.
            parts = parts_of(src.transform)
            r, col, side = (r // parts - k) * parts, (col // parts - k) * parts, (2 * k + 1) * parts
            a = src.read(1, window=Window(col, r, side, side),
                         boundless=True, fill_value=0)
            found = set()
            for v in np.unique(a):
                if v == 0:
                    found.add("not_built")
                elif v == enc2.UNDATED:
                    found.add("undated")
                else:
                    found.add("built_before_2015" if int(v) + 1899 <= 2015 else "new_2015_2024")
            nearby[c["id"]] = found

    # The three classes a photograph can actually return. "undated" is not one:
    # it is a statement about our knowledge, not about the ground.
    OBSERVABLE = ("built_before_2015", "new_2015_2024", "not_built")

    counts: dict[str, dict[str, int]] = {s: {} for s in strata}
    n: dict[str, int] = {s: 0 for s in strata}
    excluded = []          # judged, but the photographs could not settle it
    unlabelled = 0         # simply not reached yet — not an exclusion
    for pid, claim in claims.items():
        lab = labels.get(pid)
        if not lab or not (lab.get("label_2015") or lab.get("label_2024")):
            unlabelled += 1
            continue
        ref = reference_class(lab.get("label_2015"), lab.get("label_2024"))
        if ref is None:
            excluded.append((pid, claim["stratum"], lab.get("label_2015"), lab.get("label_2024")))
            continue
        # Tolerance applies only where the stratum is a class the photographs can
        # actually return. "undated" is a statement about OUR knowledge, never an
        # observation, so reassigning to it would manufacture agreement from nothing.
        if (args.tolerance_px and claim["stratum"] in OBSERVABLE
                and ref != claim["stratum"] and ref in nearby.get(pid, ())):
            ref = claim["stratum"]          # right class, misplaced by a pixel
        s = claim["stratum"]
        counts[s][ref] = counts[s].get(ref, 0) + 1
        n[s] += 1

    ref_classes = sorted({r for row in counts.values() for r in row})

    design = claims_doc.get("design", {})
    planned = design.get("usable", {})
    total_planned = sum(planned.values()) if planned else 0

    judged = sum(n.values()) + len(excluded)
    print(f"Reference: {judged} points judged, {sum(n.values())} usable, "
          f"{len(excluded)} unsure; {unlabelled} not reached yet")
    if judged:
        print(f"Unsure rate among judged points: {100 * len(excluded) / judged:.1f} % "
              f"(the sample was drawn assuming 20 %)")
    if total_planned:
        pct = 100 * sum(n.values()) / total_planned
        print(f"Progress against the design: {sum(n.values())}/{total_planned} usable "
              f"({pct:.0f} %)\n")
        print(f"{'stratum':22s} {'usable':>7s} {'planned':>8s}  status")
        for st in strata:
            want = planned.get(st, 0)
            enough = n[st] >= 30
            note = ("fine" if n[st] >= want else
                    "usable, interval still wide" if enough else
                    "TOO FEW to say anything")
            print(f"{st:22s} {n[st]:7d} {want:8d}  {note}")
        print()
    else:
        print()

    # With a tolerance, `counts` is no longer what the photographs showed: a point
    # judged one class was moved to the map's class above, because the map holds that
    # class within N pixels. Every line that names the columns says which it is.
    if args.tolerance_px:
        columns = (f"the class after the {args.tolerance_px}-pixel tolerance "
                   f"(TOLERANCE-ADJUSTED agreement, not what the photos show)")
        row_word = "counted as "            # as wide as "photos show", so rows align
    else:
        columns = "what the PHOTOS show"
        row_word = "photos show"
    print(f"Confusion matrix — rows are what the MAP says, columns {columns}")
    head = f"{'map class':22s} {'n':>3s} " + " ".join(f"{c[:14]:>15s}" for c in ref_classes)
    print(head)
    for s in strata:
        row = " ".join(f"{counts[s].get(c, 0):15d}" for c in ref_classes)
        print(f"{s:22s} {n[s]:3d} {row}")

    # ---- Olofsson: weight each row by the map class's true area share ----------
    W = {s: areas[s] / total_km2 for s in strata}
    p: dict[str, dict[str, float]] = {}
    for s in strata:
        p[s] = {c: (W[s] * counts[s].get(c, 0) / n[s]) if n[s] else 0.0 for c in ref_classes}

    overall = sum(p[s].get(s, 0.0) for s in strata if s in ref_classes)
    print(f"\nOverall accuracy (area-weighted): {100 * overall:.1f} %")

    print(f"\n{'class':22s} {'users % 95%CI':>12s} {'prod % 95%CI':>12s} "
          f"{'map km2':>10s} {'adjusted km2':>14s} {'95% CI':>14s}")
    for c in ref_classes:
        p_dot_c = sum(p[s].get(c, 0.0) for s in strata)
        users = (p[c][c] / sum(p[c].values())) if c in p and sum(p[c].values()) else None
        producers = (p[c][c] / p_dot_c) if c in p and p_dot_c else None
        # SE of the area proportion, stratified (Olofsson eq. 10)
        var = 0.0
        for s in strata:
            if n[s] < 2:
                continue
            phat = counts[s].get(c, 0) / n[s]
            var += W[s] ** 2 * phat * (1 - phat) / (n[s] - 1)
        se_km2 = total_km2 * math.sqrt(var)

        # User's accuracy is estimated from ONE stratum's points, so the stratum
        # weight cancels and it is a plain binomial: UA = n_cc / n_c (Olofsson
        # eq. 6). This is the well-determined half of the assessment — it does not
        # depend on the huge "not built" stratum at all.
        ua_ci = None
        if users is not None and n.get(c, 0) > 1:
            ua_ci = 1.96 * math.sqrt(users * (1 - users) / (n[c] - 1))

        # Producer's accuracy mixes every stratum that produced a point of class c,
        # so its variance carries the big stratum's rare errors at full area weight
        # (Olofsson eq. 7). This is why PA can be far less certain than UA.
        pa_ci = None
        if producers is not None and p_dot_c > 0 and n.get(c, 0) > 1:
            N_dot_c = total_km2 * p_dot_c
            term = areas[c] ** 2 * (1 - producers) ** 2 * users * (1 - users) / (n[c] - 1)
            for st in strata:
                if st == c or n[st] < 2:
                    continue
                phat = counts[st].get(c, 0) / n[st]
                term += producers ** 2 * areas[st] ** 2 * phat * (1 - phat) / (n[st] - 1)
            pa_ci = 1.96 * math.sqrt(term) / N_dot_c

        def fmt(v, ci):
            if v is None:
                return "          —"
            return f"{100 * v:5.1f}" + (f" ±{100 * ci:4.1f}" if ci is not None else "      ")
        print(f"{c:22s} {fmt(users, ua_ci):>12s} {fmt(producers, pa_ci):>12s} "
              f"{areas.get(c, 0):10.2f} {total_km2 * p_dot_c:14.2f} "
              f"{'±' + format(1.96 * se_km2, '.2f'):>14s}")

    import collections
    by_stratum = collections.Counter(st for _, st, _, _ in excluded)
    if excluded:
        print("\nUnsure, by what the map claimed — a class that is hard to judge is "
              "itself a finding:")
        for st, k in by_stratum.most_common():
            base = k + n[st]
            print(f"  {st:22s} {k:3d} of {base:3d} judged ({100 * k / base:4.1f} %)")

    # What each map class turned out to hold, as plain shares of that class's own
    # usable points. Within one stratum the area weight cancels (as for user's
    # accuracy above), so each share is a plain binomial with the same 95 % interval:
    # 1.96 standard errors, the margin that the luck of the draw alone could explain.
    #
    # Then the second kind of uncertainty, which that interval does not cover: the
    # points the interpreter could not call. They are left out of every figure above,
    # so the bound below says how far the claim's figure could move if every one of
    # them had gone against the map, or every one for it. The public page quotes a
    # weak class with both: the interval, and this bound.
    #
    # "undated" claims only that a building is there, so a building of either age
    # makes it right; every other class claims one reference class.
    claim_holds = {"undated": {"built_before_2015", "new_2015_2024"}}

    def share(k: int, m: int) -> str:
        p_ = k / m
        ci = 1.96 * math.sqrt(p_ * (1 - p_) / (m - 1)) if m > 1 else float("nan")
        return f"{100 * p_:.1f} % ± {100 * ci:.1f}"

    print("\nWhat each map class holds — shares of its own usable points, 95 % interval"
          + (f"; columns are {columns}:" if args.tolerance_px else ":"))
    for s in strata:
        if not n[s]:
            continue
        print(f"  {s}")
        for c in ref_classes:
            if counts[s].get(c):
                print(f"    {row_word} {c:20s} {counts[s][c]:4d} of {n[s]:3d}  "
                      f"{share(counts[s][c], n[s])}")
        right = sum(counts[s].get(c, 0) for c in claim_holds.get(s, {s}))
        print(f"    the map's claim holds          {right:4d} of {n[s]:3d}  {share(right, n[s])}")
        if (u := by_stratum.get(s, 0)):
            lo, hi = 100 * right / (n[s] + u), 100 * (right + u) / (n[s] + u)
            print(f"    with its {u} unsure points counted all against / all for the claim: "
                  f"{lo:.1f} % / {hi:.1f} %")

    # How much narrower the interval gets if the sample is finished. The standard
    # error falls as 1/sqrt(n), so this is the honest projection rather than a promise.
    if total_planned and sum(n.values()) < total_planned:
        ratio = math.sqrt(sum(n.values()) / total_planned)
        print(f"\nFinishing the sample would narrow these intervals by roughly "
              f"{1 / ratio:.1f}x — the standard error falls as 1/sqrt(n), so the "
              f"remaining {total_planned - sum(n.values())} usable points are worth "
              f"about that much.")

    print("\nA caution about scoring part-way. Checking progress is sound: every "
          "stratum's labelled points are still a random subset of that stratum, so "
          "the estimator is valid at any n. What is NOT sound is deciding to stop "
          "because the number currently looks good — that turns an honest estimate "
          "into a chosen one. Look in order to catch problems, not to pick a moment.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
