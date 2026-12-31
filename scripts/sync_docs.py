"""Regenerate — or verify — every live figure embedded in the documents.

The documents do not contain hand-typed numbers where it matters. They contain a
call to `sensisat.facts` inside an HTML comment, and cog writes the answer next to
it. This script is the only place that knows which files carry such figures.

    python scripts/sync_docs.py            # rewrite the numbers from the build
    python scripts/sync_docs.py --check    # fail if any is stale, change nothing

Where it runs, and why each one differs:

  * `scripts/build.py` REGENERATES, because a rebuild is what makes documents
    stale. The thing that breaks them should fix them, and the change then shows up
    as a reviewable git diff rather than a silent drift.
  * `pytest` CHECKS, so the normal edit loop catches it in under a second.
  * `scripts/publish.py` CHECKS and refuses to assemble `dist/`, because a stale
    number only does harm once it is published, and that is the last moment to stop
    it.

Markers are comments in whatever syntax the file uses — HTML comments in Markdown
and the page, `//` line comments in JavaScript — so a reader sees only the number.
In code a marker can never sit INSIDE a string literal (there, "//" is text), so it
generates the entire line that carries the figure.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sensisat.figures import PAGES, spanish_notation, spanish_pages  # noqa: E402

#: Files carrying live figures. Adding one here is all it takes for its numbers to
#: be regenerated and guarded; a file not listed is simply never touched.
DOCUMENTS = [
    # published, token-level
    *PAGES,
    *spanish_pages(),        # none yet; their numbers are printed the Spanish way, below
    "README.md",
    # NOT the viewer's modules: cog cannot parse JavaScript whose nested array literals end
    # in "]]]" (its own end-of-code token), and a marker can never sit inside a
    # string. The viewer instead imports viewer/facts.generated.js, written below.
    # section-level
    "docs/pipeline.md",
    "docs/validation.md",
    "docs/data-evaluation.md",
    "docs/concepts.md",
    "docs/viewer.md",
    "docs/design/scaling.md",
    "docs/design/seam-harmonization.md",
    "docs/design/figure-provenance.md",
    "CLAUDE.md",
    "CITATION.cff",
    # NOT sensisat/layers.py: its STAC descriptions are templates filled by
    # catalog.py at write time, because a figure written into the module lags the
    # build that produced it by one run (see catalog._fill).
]

PRELUDE = ("import sensisat.facts as f; "
           "from sensisat.facts import km2, area, area_by")
#: A Spanish page holds the same calls as the English one, and what they print is put in
#: Spanish notation on its way out, unless it is a Spanish sentence. cog.out is new for every region, so it is wrapped
#: once each time.
SPANISH_PRELUDE = PRELUDE + ("; from sensisat.translation import spanish_output as _es; "
                             "_out, _outl = cog.out, cog.outl; "
                             "cog.out = lambda s='', **kw: _out(_es(s), **kw); "
                             "cog.outl = lambda s='', **kw: _outl(_es(s), **kw)")


FACTS_JS = ROOT / "viewer" / "facts.generated.js"


def render_facts_js() -> str:
    """The viewer's key store: every live figure the UI shows, as one ES module.

    Formatted here, in English, because these values are spliced into English
    sentences (the layer notes); the viewer's numeric readouts use the reader's
    locale separately. Strings, not numbers, so the formatting is decided once.
    `FACTS_ES` holds the same figures written the Spanish way, for viewer/text.es.js.

    `DATA_VERSION` is no figure: it says which copy of the data the map reads online. It is
    here because these figures were taken from that version.
    """
    from sensisat import data_version
    from sensisat import facts as f
    rows = {
        "undated_pct": f"{f.undated_share():.0f}",
        "sealed_vs_built": f"{f.sealed_vs_built_ratio():.1f}",
        "gc_growth_1995_2015_pct": f"{f.growth_pct('settlement-era-a', 'Gran Canaria', 1995, 2015):.0f}",
        # Archipelago-wide, because the note it fills sits on an archipelago-wide
        # layer: the typed 72 % it replaces was Gran Canaria's share alone.
        "greenhouse_flagged_pct": f"{f.greenhouse_flagged_share():.0f}",
        # The cadastre's range ends wherever the register did: never typed (issue #31).
        "cadastre_last_year": str(f.last_year("buildings-dated")),
        "cadastre_unsettled_from": str(f.unsettled_years("buildings-dated")[0]),
        "cadastre_read_date": f.cadastre_read_date(),
        # The warning on the GHSL layer: what it gains in its last decade, and what the
        # register does (issue #63).
        **{f"land_share_{key}_pct": f"{f.land_share(layer):.1f}" for key, layer in (
            ("buildings", "buildings-dated"), ("settlement_to_2015", "settlement-era-a"),
            ("settlement_from_2016", "settlement-era-b"), ("greenhouses", "covered-agriculture"))},
        "ghsl_unreliable_from": str(f.GHSL_UNRELIABLE[0]),
        "ghsl_unreliable_to": str(f.GHSL_UNRELIABLE[1]),
        "ghsl_recent_growth_km2": f"{f.recent_growth_ghsl():.0f}",
        "cadastre_recent_growth_km2": f"{f.recent_growth_cadastre():.0f}",
    }

    def table(name: str, values: dict[str, str]) -> str:
        body = "\n".join(f'  {k}: "{v}",' for k, v in values.items())
        return f"export const {name} = {{\n{body}\n}};\n"

    return ("// GENERATED by scripts/sync_docs.py from sensisat/facts.py — do not edit.\n"
            "// One definition of each live figure the viewer shows, shared with the prose\n"
            "// page and the STAC descriptions, so a number cannot be right in one place\n"
            "// and wrong in another. Regenerate: python scripts/sync_docs.py\n"
            + table("FACTS", rows)
            + "\n// The same figures as Spanish writes them. A date is the same in both.\n"
            + table("FACTS_ES", {k: spanish_notation(v) for k, v in rows.items()})
            + "\n// The version of the data that all of this was taken from, and that the map reads online.\n"
            + f'export const DATA_VERSION = "{data_version.name()}";\n')


def sync_facts_js(check: bool) -> int:
    want = render_facts_js()
    have = FACTS_JS.read_text() if FACTS_JS.exists() else ""
    if want == have:
        return 0
    if check:
        print(f"  FAIL: {FACTS_JS.relative_to(ROOT)} is stale — run `python scripts/sync_docs.py`")
        return 5
    FACTS_JS.write_text(want)
    return 0


def run(check: bool) -> int:
    if (rc := sync_facts_js(check)):
        return rc
    present = [d for d in DOCUMENTS if (ROOT / d).exists()]
    spanish = [d for d in present if d in spanish_pages()]
    out, returncode = "", 0
    for prelude, docs in ((PRELUDE, [d for d in present if d not in spanish]), (SPANISH_PRELUDE, spanish)):
        if docs:
            proc = subprocess.run([sys.executable, "-m", "cogapp", "-p", prelude,
                                   *(["--check", "--diff"] if check else ["-r"]),
                                   *(str(ROOT / d) for d in docs)],
                                  cwd=ROOT, capture_output=True, text=True)
            out += (proc.stdout + proc.stderr).strip()
            returncode = returncode or proc.returncode

    if returncode == 0:
        print(f"  documents {'verified' if check else 'synced'}: {len(present)} files")
        return 0
    if check:
        print("  FAIL: a document's numbers no longer match the build.\n")
        print(out)
        print("\n  Either the document is stale — run `python scripts/sync_docs.py` —")
        print("  or the pipeline changed and the surrounding prose needs rewriting.")
        print("  This check cannot tell which; it only knows they disagree.")
    else:
        print(out)
    return returncode


#: The figure gate is one file of the suite; `whole_suite` runs it beside all the others.
GATE = "tests/test_documented_numbers.py"


def _as_a_gate(*selection: str, without_maps: bool = False) -> subprocess.CompletedProcess:
    """pytest over `selection`, under the rules of a gate, its output kept.

    SENSISAT_NO_SKIPS=1 makes any skipped or deselected test a failure
    (tests/conftest.py). Without it, a checkout that lacks the local build skipped the
    checks that compare the documents with the build, and this printed "passed" for
    checks that never ran. PYTEST_ADDOPTS is dropped, so a developer's own pytest
    options cannot narrow or weaken the gate.

    `without_maps`: on a computer that has no map files the tests that read them must skip.
    The rule is then the one of GitHub's test run, SENSISAT_CI=1: those skips and no other.
    """
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "SENSISAT_NO_SKIPS", "SENSISAT_CI")}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *selection],
                          cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**env, "SENSISAT_CI" if without_maps else "SENSISAT_NO_SKIPS": "1"})


def _last_lines(proc: subprocess.CompletedProcess, count: int) -> str:
    """The end of what pytest said. When it cannot start, over a broken conftest.py or a
    missing package, it says so on stderr and prints nothing else."""
    return "\n".join((proc.stdout.strip() or proc.stderr.strip()).splitlines()[-count:])


def _figures_passed(proc: subprocess.CompletedProcess) -> bool:
    if proc.returncode == 0:
        print("  figure gate: passed")
        return True
    print("  FAIL: the figure gate. Either a number has no accounted source, or a check")
    print("  could not run here (a skip, refused in a gate); the lines below say which.\n")
    print(_last_lines(proc, 25))
    print(f"\n  Full report: python -m pytest {GATE}")
    return False


def figure_gate() -> int:
    """Run the whole figure gate — tests/test_documented_numbers.py — as a subprocess.

    One entry point, so `build.py` and `publish.py` cannot drift from what `pytest`
    checks: the same file, the same tests, the same exit code. Zero means every figure
    on every surface is generated, declared or excepted, no live value is typed by
    hand, and every quantity word carries its digits.
    """
    proc = _as_a_gate(GATE)
    _figures_passed(proc)
    return proc.returncode


def whole_suite(without_maps: bool = False) -> int:
    """Every pytest test, the figure gate among them, for `publish.py`. Zero if all passed.
    `without_maps`: but those that read the map files, on a computer without them. Those are
    counted (tests/conftest.py), which takes the suite in one piece.

    In two halves at the same time, each about 16 seconds on Luca's machine (measured
    2026-12-26), so the whole suite takes no longer than the figure gate alone did. The
    second half is named by what it leaves out, so a new test file is in it by itself.
    Not the browser tests (`npm run test:browser`): they need a downloaded browser, and
    GitHub runs them on every pull request.
    """
    if without_maps:
        passed, others = True, _as_a_gate(without_maps=True)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            figures, others = pool.map(_as_a_gate, (GATE, f"--ignore={GATE}"))
        passed = _figures_passed(figures)
    if others.returncode == 0:
        print(f"  {'the tests' if without_maps else 'all the other tests'}: {_last_lines(others, 1)}")
    else:
        passed = False
        print(f"  FAIL: the tests{'' if without_maps else ' outside the figure gate'}, or one of them could not run here.\n")
        print(_last_lines(others, 40))
        print(f"\n  Full report: {'SENSISAT_CI=1 python -m pytest' if without_maps else f'python -m pytest --ignore={GATE}'}")
    return 0 if passed else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="verify without writing; non-zero exit if anything is stale")
    return run(ap.parse_args().check)


if __name__ == "__main__":
    raise SystemExit(main())
