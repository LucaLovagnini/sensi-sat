"""A blind second pass over whole strata, by the same interpreter or by a second one.

Why whole strata and not just the disagreements. Showing someone only the points a
map disputed, while telling them these are the disputed ones, finds errors in one
direction: a wrong "not built" gets caught and a wrong "built" never does, because
nobody goes looking for it. Corrections made that way do not clean the reference
data, they tilt it toward the map. So the recheck contains every judged point in the
chosen strata, shuffled, with no marking of any kind.

What it buys beyond corrections. Two independent passes by the same reader measure
**repeatability**, which the assessment has never had. No accuracy figure can be
tighter than the interpreter's own consistency, so if the two passes disagree on 8 %
of points then 8 % is the floor under every number in docs/validation.md. The plan
listed a second interpreter as optional and none was available; a second pass by the
same person is weaker -- it shares any systematic bias -- but it does bound the
random part.

The output is an ordinary sample directory, so the normal tool labels it:

    python scripts/m3_recheck.py --strata new_2015_2024 undated
    # then open /viewer/label.html?sample=m3_30m_recheck

Labels are keyed by a fingerprint of the point list, so the recheck starts empty
rather than inheriting the first pass -- which is the point.

For a second person, `--reader B` writes the whole tool as one file instead, `judge-B.html`, to
send to them: it opens with a double click, and holds the places of the squares and nothing
else, neither what the map says nor what anybody answered. The squares have new ids, in an order
drawn anew, because the sample's own were given class by class. The table that leads back to them
is `judge-B-table.json`: it stays with the owner. docs/validation.md, section 12:

    python scripts/m3_recheck.py --labels docs/figures/data/m3_labels_30m.json \\
        --strata not_built built_before_2015 --reader B

Both go to data/interim and not to data/processed, where every file counts in the published size.

Afterwards (`--sample` names the sample of the first pass, which knows every square's class):

    python scripts/m3_recheck.py --compare --sample m3_30m --pass1 <first.json> --pass2 <second.json>
"""

from __future__ import annotations

import argparse
import json
import random
import re
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from m3_score import claim_holds, read_labels, same_squares, table_of  # noqa: E402

from sensisat.config import INTERIM, PROCESSED, ROOT  # noqa: E402


def judged(rows: dict, pid: str) -> bool:
    r = rows.get(pid)
    return bool(r and (r.get("label_2015") or r.get("label_2024")))


def reader_label(text: str) -> str:
    """A letter or a short word for who judges, never a name: it goes into a file that is published."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", text):
        raise argparse.ArgumentTypeError("1 to 20 letters, digits, - or _")
    return text


def for_reader(points: list[dict], reader: str, table: Path) -> dict:
    """The squares under ids that tell nothing, and the table that leads back to the real ones.

    The order is drawn from the computer's own chance and not from --seed, which is public and
    would give the old order, class by class, to whoever undoes it. So it cannot be drawn again:
    while the table is there, the same squares give the same file, and others are refused.
    """
    if table.exists():
        key = json.loads(table.read_text())
        there = {p["real"]: (p["lon"], p["lat"]) for p in key["points"]}
        if key["reader"] != reader or there != {p["id"]: (p["lon"], p["lat"]) for p in points}:
            raise SystemExit(f"{table} is about other squares or another reader, whose answers need it. "
                             "Nothing was written: give another --reader or --table")
        return key
    order = random.SystemRandom().sample(points, len(points))
    key = {"about": "Leads from the ids a second reader saw to those of the sample. Not for the reader.",
           "reader": reader, "sample": secrets.token_hex(4),
           "points": [{"id": f"s{n:04d}", "real": p["id"], "lon": p["lon"], "lat": p["lat"]}
                      for n, p in enumerate(order, 1)]}
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text(json.dumps(key, indent=1))
    return key


def one_file(sample: dict, reader: str) -> str:
    """The labelling tool as a single page with its squares inside, for somebody without the project."""
    page, style, script = ((ROOT / "viewer" / f"label.{kind}").read_text() for kind in ("html", "css", "js"))
    # Only the places. "</" would end the script early, so it is written in another way.
    squares = json.dumps({"reader": reader, "sample": sample["sample"], "island": sample.get("island", ""),
                          "points": [{k: p[k] for k in ("id", "lon", "lat")} for p in sample["points"]]}).replace("</", "<\\/")
    for tag, inside in (('<link rel="stylesheet" href="label.css">', f"<style>\n{style}</style>"),
                        ('<script src="label.js"></script>', f"<script>window.M3 = {squares};</script>\n<script>\n{script}</script>")):
        if page.count(tag) != 1:
            raise SystemExit(f"viewer/label.html does not hold {tag} once")
        page = page.replace(tag, inside)
    return page


def build(args) -> None:
    src = PROCESSED / args.sample
    pts = {p["id"]: p for p in json.loads((src / "points.json").read_text())["points"]}
    doc = json.loads((src / "map_claims.json").read_text())
    rows = read_labels(args.labels)
    same_squares(rows, PROCESSED / args.sample / "map_claims.json")

    keep = [c for c in doc["claims"]
            if c["stratum"] in args.strata and judged(rows, c["id"])]
    random.Random(args.seed).shuffle(keep)

    head = json.loads((src / "points.json").read_text())
    sample = {**{k: v for k, v in head.items() if k != "points"}, "points": [pts[c["id"]] for c in keep]}
    out = (args.file or INTERIM / f"judge-{args.reader}.html") if args.reader else PROCESSED / args.out
    if not args.reader:
        write_sample(out, sample, {**{k: v for k, v in doc.items() if k != "claims"}, "claims": keep})

    from collections import Counter
    print(f"{len(keep)} points -> {out}")
    for s, n in Counter(c["stratum"] for c in keep).most_common():
        print(f"   {s:22s} {n:4d}")
    if args.reader:
        table = args.table or table_of(args.reader)
        out.write_text(one_file({"island": head.get("island", ""), **for_reader(sample["points"], args.reader, table)}, args.reader))
        print("\nSend this file to the reader, who opens it in a browser. It holds no class and no answer.")
        print(f"Keep this one, and do not send it: without it the answers cannot be read. {table}")
        return
    print(f"\nOpen /viewer/label.html?sample={args.out}")
    print("Shuffled, unmarked, and the store starts empty — judge them as if new.")


def write_sample(out: Path, sample: dict, claims: dict) -> None:
    """A folder that the labelling tool opens, and the answer key beside it."""
    # Answers were given about the sample that is there. Another one never takes its place.
    there = out / "points.json"
    if there.exists() and json.loads(there.read_text())["points"] != sample["points"]:
        raise SystemExit(f"{out} holds another sample. Nothing was written: give another --out")
    out.mkdir(parents=True, exist_ok=True)
    there.write_text(json.dumps(sample, indent=1))
    (out / "map_claims.json").write_text(json.dumps(claims, indent=1))


def compare(args) -> None:
    a, b = read_labels(args.pass1), read_labels(args.pass2, args.table)
    for labels in (a, b):
        same_squares(labels, PROCESSED / args.sample / "map_claims.json")
    doc = json.loads((PROCESSED / args.sample / "map_claims.json").read_text())
    stratum = {c["id"]: c["stratum"] for c in doc["claims"]}

    both = [p for p in b if p in a and judged(a, p) and judged(b, p)]
    print(f"{len(both)} points judged in both passes\n")
    if not both:
        print("nothing to compare: no point was judged in both passes.")
        return

    from collections import Counter
    changed: list[tuple] = []
    same = 0
    for p in both:
        x = (a[p].get("label_2015"), a[p].get("label_2024"))
        y = (b[p].get("label_2015"), b[p].get("label_2024"))
        if x == y:
            same += 1
        else:
            changed.append((p, stratum.get(p, "?"), x, y))
    print(f"identical in both passes : {same:4d}  ({100 * same / len(both):.1f} %)")
    print(f"changed                  : {len(changed):4d}  ({100 * len(changed) / len(both):.1f} %)")
    print("\nThe change rate is the floor under every figure in docs/validation.md:")
    print("no accuracy can be measured more tightly than the reader repeats himself.\n")

    by = Counter(s for _, s, _, _ in changed)
    for s, n in by.most_common():
        tot = sum(1 for p in both if stratum.get(p) == s)
        print(f"   {s:22s} {n:3d} of {tot:3d} changed ({100 * n / tot:4.1f} %)")

    # Did the changes move toward the map or away from it? A blind pass should be
    # roughly even; a strong tilt either way would mean the blinding leaked. An answer is
    # on the map's side when it makes the claim of that class true, by the rule the
    # accuracy is scored with. "Unsure" is on no side, so those changes are counted apart.
    moves = Counter((claim_holds(s, *x), claim_holds(s, *y)) for _, s, x, y in changed)
    print("\nDirection of the changes (a blind pass should be roughly even):")
    print(f"   toward what the map claims : {moves[False, True]}")
    print(f"   away from it               : {moves[True, False]}")
    print(f"   neither                    : {moves[True, True] + moves[False, False]}")
    print(f"   and {sum(n for pair, n in moves.items() if None in pair)} with an unsure answer in one of the passes")

    # Where the doubts went. A class whose doubts all end on the map's side has a figure that
    # rises without any new evidence: docs/validation.md, section 7.
    print("\nThe answers with a doubt in one pass, by the side of the other one:")
    print(f"   {'':22s} {'unsure, then decided':>32s}   {'decided, then unsure':>32s}")
    for s in by:
        doubts = Counter((claim_holds(s, *x), claim_holds(s, *y)) for _, t, x, y in changed if t == s)
        then, before = ((doubts[None, True], doubts[None, False]), (doubts[True, None], doubts[False, None]))
        print(f"   {s:22s} " + "   ".join(f"{on:3d} for the map, {off:3d} against".rjust(32) for on, off in (then, before)))
    if args.verbose:
        print("\nEvery change:")
        for p, s, x, y in sorted(changed, key=lambda t: t[1]):
            print(f"   {p}  {s:20s} {x[0]}/{x[1]}  ->  {y[0]}/{y[1]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", default=None,
                    help="sample directory under data/processed (default: m3_30m; with "
                         "--compare, the recheck in --out when it exists)")
    ap.add_argument("--labels", help="the first pass, to know which points were judged")
    ap.add_argument("--strata", nargs="+", default=["new_2015_2024", "undated"])
    ap.add_argument("--out", default="m3_30m_recheck")
    ap.add_argument("--reader", type=reader_label,
                    help="a letter for a second person: write the tool as one file to send to them")
    ap.add_argument("--file", type=Path, help="with --reader: where to write it (default: data/interim/judge-<reader>.html)")
    ap.add_argument("--table", type=Path, help="with --reader, and with --compare for the answers of --pass2: the table "
                                               "of the reader's ids (default: data/interim/judge-<reader>-table.json)")
    ap.add_argument("--seed", type=int, default=31, help="of the order; a second reader's is not drawn from it")
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--pass1")
    ap.add_argument("--pass2")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    if args.compare:
        # An explicit --sample wins; only when it is absent is the recheck's own
        # directory preferred, falling back to the first pass's sample.
        if args.sample is None:
            args.sample = args.out if (PROCESSED / args.out).exists() else "m3_30m"
        compare(args)
    else:
        args.sample = args.sample or "m3_30m"
        build(args)


if __name__ == "__main__":
    main()
