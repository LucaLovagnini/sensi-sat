"""The judgement checks the figure gate cannot make — listed, then attested.

Three questions only a reader can answer, per `docs/design/figure-provenance.md`:

  1. Is each GENERATED figure generated from the right fact? `area("buildings-dated")`
     in a sentence about sealed surface passes every mechanical check and carries
     the authority of being generated. The most dangerous hole in the design.
  2. Is anything in the REGISTRY (`sensisat/provenance.HISTORICAL`) actually a live
     claim about our layers, mis-filed as a historical measurement? That is how
     "43 %" survived two builds.
  3. Does each section DECLARATION name a source that plausibly produces the
     section's numbers?

    python scripts/review_figures.py --list         # everything to read, side by side
    python scripts/review_figures.py --attest --reviewer "…" \
        --read full|changes --by person|automated \
        --generated "…" --registry "…" --declarations "…"
    python scripts/review_figures.py --check        # exit 5 if the review is stale
    python scripts/review_figures.py --fingerprint

The attestation, `docs/figures-review.json`, carries a hash over the SET of figures
(tokens, generated regions, the facts the map's texts use, registry keys,
declarations, live values) — so
rewording prose leaves it valid and changing one figure expires it. `publish.py`
refuses to assemble dist/ while it is stale; `.githooks/pre-push` refuses to push.
Neither can force the reading to have been careful: this records that somebody looked,
at what, if that was everything or only what had changed since the review before, and if
it was a person or an automated session. The last two were added on 2027-01-01 (issue #76):
a record from before that says "not recorded" there, and stays valid. They are not part of
the hash, which is about the figures and not about who read them.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat.config import ROOT  # noqa: E402
from sensisat.figures import (  # noqa: E402
    COG_REGION,
    PROSE_SURFACES,
    SECTION_SURFACES,
    as_english,
    declaration,
    figure_set,
    figures_in,
    fingerprint,
    generated_regions,
    is_spanish,
    live_values,
    read,
    sections,
)
from sensisat.provenance import HISTORICAL, PAGE_REGISTRIES  # noqa: E402
from sensisat.translation import read_js  # noqa: E402

REVIEW = ROOT / "docs" / "figures-review.json"


def _context(text: str, start: int, end: int, width: int = 160) -> tuple[str, str]:
    """The prose either side of a region, tags and newlines removed — the sentence
    the figure lands in, which is what judgement 1 is about."""
    clean = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()  # noqa: E731
    return clean(text[max(0, start - width):start])[-width:], clean(text[end:end + width])[:width]


def listing() -> str:
    out = ["# 1. GENERATED figures — is each one generated from the RIGHT fact?", ""]
    for rel in PROSE_SURFACES:
        # A Spanish page is shown without the English it carries in comments.
        text = as_english(read(rel)) if is_spanish(rel) else read(rel)
        for m, (code, output) in zip(COG_REGION.finditer(text), generated_regions(text), strict=True):
            before, after = _context(text, m.start(), m.end())
            out += [f"## {rel}", "    code:   " + code.replace("\n", "\n            "),
                    "    output: " + output.replace("\n", "\n            ")[:400],
                    f"    in:     …{before} [[{output[:60]}]] {after}…", ""]
    out += ["## The map's texts: is each FACTS key the one its sentence is about?", ""]
    for rel, entries in figure_set()["bindings"].items():
        sentences = read_js(read(rel))[0]
        for path, facts in entries.items():
            out += [f"    {rel} :: {path}", *(f"        {fact} = {value}" for fact, value in facts),
                    f"        in:     {sentences[path].body}", ""]
    out += ["# 2. REGISTRY — is any of these a LIVE claim about our layers?", ""]
    out += [f"    {k!r:22} {v}" for k, v in HISTORICAL.items()] + [""]
    for rel, own in PAGE_REGISTRIES.items():
        out += [f"## The list of {rel}, which counts for no other file", ""]
        out += [f"    {k!r:22} {v}" for k, v in own.items()] + [""]
    # A registry key equal to a current live value is a blind spot: the collision
    # check trusts the registry, so a hand-typed copy of that live value would pass
    # as the historical figure. Shown every review, so the reviewer knows to look.
    try:
        unit_of = {"km2": "km²", "mib": "MiB", "pct": "%", "x": "×"}
        coincide = []
        for k in dict.fromkeys([*HISTORICAL, *(k for own in PAGE_REGISTRIES.values() for k in own)]):
            m = re.fullmatch(r"(.+?)\s?(km²|%|×|MiB)?", k)
            number, unit = m.group(1), m.group(2)
            for name, v, u in live_values():
                same_unit = unit is None or unit == unit_of[u]      # a bare key can be anything
                if same_unit and number in {f"{v:,.0f}", f"{v:,.1f}", f"{v:,.2f}"}:
                    coincide.append(f"    {k!r} = {name} ({v:.2f})")
    except FileNotFoundError:
        coincide = ["    (no build on disk — cannot compare)"]
    out += ["## Registry keys that coincide with a live value today — a hand-typed copy of the live",
            "## figure would hide behind them; check each use in the prose is the historical one", ""]
    out += (coincide or ["    none"]) + [""]
    out += ["# 3. DECLARATIONS — does each source plausibly produce the section's numbers?", ""]
    for rel in SECTION_SURFACES:
        md = (ROOT / rel).read_text()
        for heading, body in sections(md):
            m = declaration(body)
            if m:
                # The section's figures beside its sources: judgement 3 asks whether
                # these sources could produce THESE numbers, so both must be in view.
                figs = ", ".join(sorted(figures_in(body, html=False))) or "(none)"
                out += [f"    {rel} :: {heading[:60]}", f"        {m.group('sources')} @ {m.group('date')}",
                        f"        figures: {figs}"]
    return "\n".join(out)


#: The three judgements an attestation must carry, by the key it records them under.
JUDGEMENTS = ("generated_from_right_fact", "registry_holds_no_live_claim", "declarations_plausible")


#: How much was read and by whom: field of the record, its values, and what `--check` says for
#: each. `.claude/skills/verify-figures/SKILL.md` says when reading only the changes is enough.
READ = {"full": "everything", "changes": "only the changes"}
BY = {"person": "a person", "automated": "an automated session"}
DETAILS = {"read": READ, "by": BY}


def incomplete(reviewer: str | None, judgements: dict | None) -> list[str]:
    """What an attestation lacks: a named reviewer and all three judgements written
    out. Whitespace is not a judgement. Empty when the attestation is complete."""
    judgements = judgements or {}
    missing = [] if (reviewer or "").strip() else ["reviewer"]
    return missing + [k for k in JUDGEMENTS if not str(judgements.get(k) or "").strip()]


def details(rec: dict) -> str:
    """How much was read and by whom, in words. A record from before the two fields has neither,
    and nobody can add them now: it says "not recorded"."""
    return ", ".join(f"{field}: {words.get(rec[field], rec[field]) if field in rec else 'not recorded'}"
                     for field, words in DETAILS.items())


def counts(fs: dict) -> dict:
    return {
        "token_level_figures": sum(len(v) for v in fs["tokens"].values()),
        "sections_with_figures": sum(len(v) for v in fs["sections"].values()),
        "generated_regions": sum(len(v) for v in fs["generated"].values()),
        "registry_entries": len(fs["registry"]) + sum(map(len, fs["page_registries"].values())),
        "declarations": sum(len(v) for v in fs["declarations"].values()),
    }


def check() -> int:
    if not REVIEW.exists():
        print(f"  no figure review on record ({REVIEW.relative_to(ROOT)} missing) — run /verify-figures")
        return 5
    rec = json.loads(REVIEW.read_text())
    # A hash that matches proves the figures have not moved since the record was
    # written, not that anyone judged them: a record without its reviewer or its
    # three judgements attests nothing, so it is as stale as a moved figure.
    gaps = incomplete(rec.get("reviewer"), rec.get("judgements"))
    gaps += [field for field, words in DETAILS.items() if field in rec and rec[field] not in words]
    if gaps:
        print(f"  STALE: the figure review on record is incomplete (missing: {', '.join(gaps)})"
              " — run /verify-figures")
        return 5
    # The live values are the build's own figures. Without the build on disk they
    # cannot be read, so figure_set() stores None; and a record written that way
    # hashes None too, so the two would "match" having compared nothing. That is a
    # skipped check, which must never read as a passed one (CLAUDE.md #11).
    live_now = figure_set()["live"]      # read once: a second read could see another build
    if live_now is None or rec.get("figures", {}).get("live") is None:
        side = "this checkout has no build" if live_now is None else \
            "the record was attested without a build"
        print(f"  NOT CHECKED: the live values could not be compared ({side};"
              " data/processed/statistics/layers.json is what they come from)")
        return 5
    now = fingerprint()
    if rec.get("fingerprint") == now:
        print(f"  figure review current: {rec['reviewed']} by {rec['reviewer']}")
        print(f"    {details(rec)}")
        return 0
    print(f"  STALE: the figure review of {rec['reviewed']} no longer describes the documents.")
    print(f"    that review: {details(rec)}")
    then, fs = rec.get("figures", {}), figure_set()
    for kind in ("tokens", "generated", "declarations"):
        for rel in sorted(set(then.get(kind, {})) | set(fs[kind])):
            a, b = then.get(kind, {}).get(rel), fs[kind].get(rel)
            if a != b:
                print(f"    {kind} changed in {rel}")
    for rel in sorted(set(then.get("bindings", {})) | set(fs["bindings"])):
        a, b = then.get("bindings", {}).get(rel, {}), fs["bindings"].get(rel, {})
        for path in sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p)):
            print(f"    facts used changed: {rel} :: {path}: {a.get(path, 'not recorded')} -> {b.get(path, 'none')}")
    for rel in sorted(set(then.get("sections", {})) | set(fs["sections"])):
        a, b = then.get("sections", {}).get(rel, {}), fs["sections"].get(rel, {})
        for h in sorted(set(a) | set(b)):
            if a.get(h) != b.get(h):
                print(f"    section figures changed: {rel} :: {h[:60]}")
    if then.get("registry") != fs["registry"]:
        print("    registry entries changed")
    if then.get("page_registries", {}) != fs["page_registries"]:
        print("    entries of a page's own registry changed")
    if then.get("live") != fs["live"]:
        print("    live values changed (a rebuild)")
    print("  Re-run the three judgements and attest again: see .claude/skills/verify-figures")
    return 5


def attest(reviewer: str | None, judgements: dict[str, str | None], how_much: str | None, who: str | None) -> int:
    gaps = incomplete(reviewer, judgements) + [
        f"--{field} ({' or '.join(words)})" for (field, words), said in zip(DETAILS.items(), (how_much, who), strict=True)
        if said not in words]
    if gaps:
        print(f"  REFUSING to attest: missing {', '.join(gaps)}. Name the reviewer, say how much was read"
              " and if a person read it, and write out all three judgements.")
        return 5
    fs = figure_set()
    rec = {"fingerprint": fingerprint(), "reviewed": dt.date.today().isoformat(), "reviewer": reviewer,
           "read": how_much, "by": who, "judgements": judgements, "counts": counts(fs), "figures": fs}
    REVIEW.write_text(json.dumps(rec, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"  attested {rec['fingerprint'][:12]}… on {rec['reviewed']} by {reviewer} ({details(rec)}): {counts(fs)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true")
    g.add_argument("--fingerprint", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--attest", action="store_true")
    ap.add_argument("--reviewer")
    ap.add_argument("--read", choices=list(READ), help="everything in --list, or only what changed since the last review")
    ap.add_argument("--by", choices=list(BY), help="who read it")
    ap.add_argument("--generated", help="judgement 1: generated figures come from the right facts")
    ap.add_argument("--registry", help="judgement 2: nothing in the registry is a live claim")
    ap.add_argument("--declarations", help="judgement 3: declared sources plausibly produce their numbers")
    a = ap.parse_args()
    if a.list:
        print(listing())
        return 0
    if a.fingerprint:
        print(fingerprint())
        return 0
    if a.check:
        return check()
    return attest(a.reviewer, dict(zip(JUDGEMENTS, (a.generated, a.registry, a.declarations), strict=True)), a.read, a.by)


if __name__ == "__main__":
    raise SystemExit(main())
