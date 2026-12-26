"""The figure gate as tests — every number a reader can see is accounted for.

The mechanism lives in `sensisat/figures.py` (one definition, so `build.py`,
`publish.py`, the review script and the pre-push hook cannot check different
things). This file turns it into tests and holds the fixtures that keep the
exceptions honest: a shape that once exempted `"reached 12."`, a rule that once
swallowed the ladder table, each pinned so it cannot come back.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sync_docs import DOCUMENTS, FACTS_JS, run  # noqa: E402

from sensisat.facts import STATS  # noqa: E402
from sensisat.figures import (  # noqa: E402
    COLLISIONS_ALLOWED,
    DATA_DIR,
    EXEMPTIONS_BASELINE,
    LIST_MARKER_AT_LINE_START,
    MANIFEST,
    PAGE,
    PAGES,
    PROSE_SURFACES,
    README,
    SECTION_SURFACES,
    TOKEN,
    YEAR,
    _prose,
    _without_code,
    code_referring_to,
    current_exemptions,
    declaration,
    declaration_problems,
    declarations,
    figures_in,
    fingerprint,
    hand_typed_live_figures,
    is_spanish,
    js_user_facing_strings,
    quantity_words_without_digits,
    read,
    spanish_pages,
    token_level_figures,
    unaccounted,
    viewer_js_sources,
    viewer_js_surfaces,
)

# The tests that read the local build carry `needs_rasters`, a marker defined in
# tests/conftest.py: the one that reads STAC items, and the one that checks the
# tracked sizes against the files. Everything else here reads tracked files only, so
# it runs on a fresh clone and in CI; the size figures come from the tracked
# statistics/sizes.json, which the build writes. Wherever this file runs as a gate
# (build.py, publish.py, the pre-push hook) SENSISAT_NO_SKIPS=1 makes a skip fail.


# ---------------------------------------------------------------------------
# The generated figures match the build
# ---------------------------------------------------------------------------

def test_no_generated_region_publishes_an_unfilled_placeholder() -> None:
    """A cog line that loses its f-prefix prints `{lo}–{hi}` instead of the years, and
    every digit-based gate passes it, because the broken text has no digits to check.
    It reached docs/pipeline.md on 2026-12-02 and only CodeRabbit saw it. Reads the
    committed text, so it needs no build."""
    from sensisat.figures import generated_regions

    unfilled = [f"{rel}: {out[:80]!r}"
                for rel in DOCUMENTS
                for _code, out in generated_regions((ROOT / rel).read_text())
                if re.search(r"\{\w+\}", out)]
    assert not unfilled, "generated text with an unfilled placeholder:\n" + "\n".join(unfilled)


def test_documents_match_the_build() -> None:
    assert run(check=True) == 0, (
        "a generated figure no longer matches the build — run `python "
        "scripts/sync_docs.py`, then check the prose around each changed number "
        "still says something true.")


def test_the_spanish_says_what_the_english_says() -> None:
    """Here, and not only in tests/test_translation.py, so that build.py, publish.py and
    the pre-push hook run it with the rest of the gate. With no Spanish yet it checks
    nothing, and tests/conftest.py says so at the end of the run."""
    from sensisat.translation import check
    report = check()
    assert not report.problems, (
        f"{report.summary}:\n" + "\n".join(f"  {p}" for p in report.problems)
        + "\n\nUpdate the Spanish, then run `python scripts/translation.py accept <file> <text>` "
          "(docs/viewer.md, \"The Spanish texts\").")


def test_the_statistics_file_is_not_git_ignored() -> None:
    """The whole arrangement rests on this file being in the repo (CLAUDE.md #11)."""
    out = subprocess.run(["git", "check-ignore", str(STATS)], cwd=ROOT, capture_output=True)
    assert out.returncode != 0, (
        "data/processed/statistics/layers.json is git-ignored again, so every check "
        "here silently starts skipping. Restore '!/data/processed/statistics/'.")


def test_every_listed_document_exists() -> None:
    missing = [d for d in DOCUMENTS if not (ROOT / d).exists()]
    assert not missing, f"listed in sync_docs.DOCUMENTS but absent: {missing}"


# ---------------------------------------------------------------------------
# Token-level surfaces: the page, the viewer, the README
# ---------------------------------------------------------------------------

def test_exemption_counts_match_the_baseline() -> None:
    """The exceptions are the fail-open surface of this gate; pin what they do.

    A year rule that one day also matches `2015.5`, or a reference rule widened to
    swallow `section 7 %`, would exempt real figures without any test failing —
    exactly how the ladder table vanished twice. So the number of tokens each
    exception removes, per file, is recorded and any change has to be made on
    purpose: python tests/test_documented_numbers.py --write-baseline
    """
    assert EXEMPTIONS_BASELINE.exists(), "tests/fixtures/figure_exemptions.json missing"
    baseline = json.loads(EXEMPTIONS_BASELINE.read_text())
    now = current_exemptions()
    # Over the UNION of both sides: a surface or rule that stops producing counts
    # (a viewer module no longer imported) is a silent loss of coverage, and must
    # fail just as a changed count does.
    diffs = [f"  {f}.{k}: baseline {baseline.get(f, {}).get(k)} -> now {now.get(f, {}).get(k)}"
             for f in sorted(set(baseline) | set(now))
             for k in sorted(set(baseline.get(f, {})) | set(now.get(f, {})))
             if baseline.get(f, {}).get(k) != now.get(f, {}).get(k)]
    assert not diffs, (
        "an exception exempts a different number of tokens than it did:\n"
        + "\n".join(diffs)
        + "\n\nIf you edited the prose and the change is what you meant, run\n"
          "  python tests/test_documented_numbers.py --write-baseline\n"
          "and review the diff of tests/fixtures/figure_exemptions.json. If you did "
          "NOT touch that file, an exception pattern has widened — look there first.")


def test_no_unaccounted_figure_on_any_published_surface() -> None:
    """Per file, so a regression names where it is rather than that it exists."""
    problems = [f"  {surface}: {', '.join(toks)}" for surface, toks in unaccounted().items()]
    assert not problems, (
        "figures with no declared source:\n" + "\n".join(problems) + "\n\n"
        "Every number a reader sees must be one of two things. If it comes from the "
        "current build, generate it (a cog marker calling sensisat/facts.py in prose; "
        "a key in viewer/facts.generated.js for the viewer). If it is a historical "
        "measurement, add it to sensisat/provenance.HISTORICAL (or to the page's own list, "
        "if it has one there) saying what it is and which analysis produced it.")


@pytest.mark.parametrize("figure", ["37 %", "43 %", "5 %", "22 %", "50", "64", "248", "15", "0.13 MiB"])
def test_the_list_of_one_page_accounts_for_nothing_elsewhere(figure: str) -> None:
    """"How SensiSat works" may say "37 %", what a layer held on one day. While its figures
    were in the shared list, anyone could type today's 37 % by hand on the other pages,
    which is how the site came to say 43 %."""
    from sensisat.provenance import PAGE_REGISTRIES

    page = "viewer/how-it-works.html"
    assert figure in PAGE_REGISTRIES[page] and unaccounted() == {}
    for rel, before in (("viewer/about-the-data.html", "</p>"), ("README.md", "\n## Licence"),
                        ("viewer/text.en.js", "Removed from the settlement")):
        typed = read(rel).replace(before, f" It is {figure} here. {before}", 1)
        assert typed != read(rel)
        assert unaccounted({rel: typed}) == {rel: [figure]}
    typed = read(page).replace("</p>", f" It is {figure} here, and 41.7 %.</p>", 1)
    assert unaccounted({page: typed}) == {page: ["41.7 %"]}


def test_the_registry_has_no_dead_entries() -> None:
    """An entry for a figure on no surface is a claim nobody makes any more."""
    from sensisat.provenance import HISTORICAL, PAGE_REGISTRIES

    figures = token_level_figures()
    present = set().union(*(toks for rel, toks in figures.items() if rel not in PAGE_REGISTRIES))
    dead = sorted(set(HISTORICAL) - present)
    dead += [f"{k} ({rel})" for rel, own in PAGE_REGISTRIES.items() for k in sorted(set(own) - figures[rel])]
    assert not dead, ("registered in sensisat/provenance but on no published surface: "
                      + ", ".join(dead) + " — delete the entries.")


def test_quantity_words_carry_their_digits() -> None:
    """CLAUDE.md #23: "three in ten (31 %)", never "three in ten".

    The figure gate would otherwise create a perverse incentive — a number written
    as words is invisible to it, so the path of least resistance under a strict gate
    is to stop writing digits. This closes that path. Applied to every prose surface
    and to the viewer's strings; comments and code are not prose.
    """
    problems = []
    for rel in PROSE_SURFACES:
        hits = quantity_words_without_digits(read(rel), html=rel.endswith(".html"), spanish=is_spanish(rel))
        problems += [f"  {rel} {h}" for h in hits]
    # Every hand-written viewer module. It was app.js alone until C4 moved the
    # readout's captions into count.js, where nothing was looking at them.
    for rel, js in viewer_js_surfaces().items():
        for s in js_user_facing_strings(js, rel):
            problems += [f"  {rel} {h}" for h in
                         quantity_words_without_digits(s, html=False, spanish=is_spanish(rel))]
    assert not problems, (
        "a quantity word with no figure beside it:\n" + "\n".join(problems)
        + "\n\nWrite the digits next to the word — \"a quarter to a third (24–33 %)\" — or "
          "replace the word with the figure. If it is an ordinal or an idiom "
          "(\"a third party\"), add it to NOT_A_QUANTITY in this file.")


@pytest.mark.parametrize("js", [
    "{note: '41.7 % of it'}",
    '{note: "41.7 % of it"}',
    "{legend: {deep: {er: '41.7 % of it'}}}",
    "{note: `41.7 % of ${FACTS.area}`}",
    "{by: (year) => `41.7 % by ${year}`}",
    "{by: ({year}) => { const x = {a: year}; return `41.7 % by ${x.a}`; }}",
    "{note: 'of the footprint, '\n + '41.7 % has no year'}",
    "{area: ({n}) => `built${n ? ` and 41.7 % of ${n}` : ''}`}",       # a clause in a clause
    "{area: ({n}) => `built${n ? '41.7 %' : ''}`}",
    "{area: ({n}) => `built${f({n, s: `${n ? '41.7 %' : ''}`})}`}",
    "{note: `${41.7} % of it`}",                                       # printed as it stands
    "{a: 1, // the reader's word\n note: '41.7 % of it'}",              # an apostrophe in a comment
    "{a: /['\"`]/.test(x), note: '41.7 % of it'}",                      # quotes that open nothing
    "{a: 'it\\'s', note: '41.7 % of it'}",
    "{a: n / 2, b: m / 3, note: '41.7 % of it'}",                      # division, not a pattern
    "{a: i++ / 2, c: x['a'] / 4, note: '41.7 % of it'}",
    "{b: (m) / 3, note: '41.7 % of it'}",
    "const a = obj . return / 2, note = '41.7 % of it', b = 4 / 2;",   # a name after a dot
    "if (a) f(); else /'/.test(b); switch (a) { case /'/.test(b): g('41.7 % of it'); }",
    "f(typeof /'/, '41.7 % of it')",
    "const of = 8, x = of / 2, note = '41.7 % of it', y = 4 / 2;",     # `of` is a name here
    "{a: b\n                              / 2, note: '41.7 % of it / b'}",   # a line that starts with "/"
    "const a = x\n" + " " * 60 + "/ 2; g('41.7 % of it'); h(4 / 2);",    # further than the look-back
    "{note: (a) => `${a ? 41.7 : b} % of it`}",                        # one side of a choice
    "{note: (a) => `${a ? b : 41.7} % of it`}",
    "{note: (a) => `${a ?? 41.7} % of it`}",
])
def test_a_figure_is_seen_wherever_a_text_can_hold_it(js: str) -> None:
    """The map's texts are plain strings, templates and functions, nested in objects.
    The first extractor lost a string inside the `${…}` of another one."""
    found = {t for s in js_user_facing_strings(js) for t in figures_in(s, html=False)}
    assert found == {"41.7 %"}


@pytest.mark.parametrize("js,line,what", [
    ("f('a');\n}\ng('41.7 %')", 2, "closes nothing"),
    ("f('a');\nconst x = {a: {b: 1};\ng('41.7 %')", 1, "never closed"),
    ("f('a');\ng('it's 41.7 %')\nh('b')", 2, "not closed on its line"),
    ("f('a');\n\ng(`41.7 %)", 3, "template literal"),
    ("f(`a ${b`);", 1, "never closed"),
    ("f('a'); /* 41.7 %\ng('b')", 1, "comment"),
    ("f('a');\nconst x = /a;\ng('41.7 %')", 2, "regular expression"),
    ("if (a) /'/.test(b);\ng('41.7 %')", 1, "could be a division or a pattern"),
    ("if (a) /[//]/.test(b); g('41.7 %')", 1, "could be a division or a pattern"),
    ("if (a) /'x'/.test(b);\ng('41.7 %')", 1, "could be a division or a pattern"),
    ("f('a');\n`${", 2, "never closed"),
    ("if (a) /}/.test(b);\ng('41.7 %')", 1, "closes nothing"),             # not understood
    ("for (const m of /'/.exec(b)) f();\ng('41.7 %')", 1, "could be a division or a pattern"),
    ("for (const m of /[//]/.exec(b)) f('41.7 %');", 1, "could be a division or a pattern"),
])
def test_a_file_the_reader_cannot_follow_is_an_error(js: str, line: int, what: str) -> None:
    """It used to stop at a "}" it could not place and return what it had, so every text
    after that point left the gate with no sign of it."""
    with pytest.raises(ValueError, match=rf"^viewer/x\.js, line {line}: .*{what}"):
        js_user_facing_strings(js, "viewer/x.js")


@pytest.mark.parametrize("js", [
    "// 41.7 % of it", "/* 41.7 % of it */ f('x')", "f('x') // the reader's 41.7 %",
    "`${n * 41.7} km`",         # code: a computed value, not a printed one
    "`${names.slice(0, -1).join()} ${names.at(-1)} ${n === 1 ? a : b} ${x[41]} ${f(41)}`",
])
def test_code_and_comments_are_not_texts(js: str) -> None:
    assert not {t for s in js_user_facing_strings(js) for t in figures_in(s, html=False)}


def test_the_file_with_the_map_s_texts_is_read() -> None:
    """It is reached by following imports from app.js. A table built some other way
    would take every text of the map out of the gate at once."""
    surfaces = viewer_js_surfaces()
    texts = {p.relative_to(ROOT).as_posix() for p in (ROOT / "viewer").glob("text.*.js")
             if not p.name.endswith(".test.js")}
    assert "viewer/text.en.js" in texts
    assert texts <= set(surfaces), f"never read by the figure gate: {texts - set(surfaces)}"
    strings = js_user_facing_strings(surfaces["viewer/text.en.js"])
    assert any("33.8 %" in s for s in strings), "the note on the cadastre's round years is not read"


def test_no_text_for_a_visitor_is_written_outside_the_text_file() -> None:
    """A sentence typed into app.js would stay English on the Spanish page. Two words in
    a row are taken for a sentence. What is left is not translated: the credits, in each
    provider's own words, one CSS selector, and messages only a developer sees."""
    allowed = {"viewer/app.js": ("Mapa Base ©", "PNOA ©", "PNOA histórico ©", "Source: Esri",
                                 "#basemaps button.on", "no decode pool"),
               "viewer/count.js": ("pixelAreaM2: ", "rowAreas: ", "areaHistogram: ", "statsFromHistogram: ",
                                   "dated by the source")}
    found = []
    for rel, js in viewer_js_surfaces().items():
        if re.fullmatch(r"viewer/text\.\w+\.js", rel):
            continue
        for s in js_user_facing_strings(js, rel):
            shown = re.sub(r"<[^>]*>|\$\{[^}]*\}", " ", s[1:-1])
            if (re.search(r"[^\W\d_]{2,}[,;:.]? [^\W\d_]{2,}", shown)
                    and not shown.startswith(allowed.get(rel, ()))):
                found.append(f"  {rel}: {s}")
    assert not found, "text outside viewer/text.en.js:\n" + "\n".join(found)


@pytest.mark.parametrize("text,ok", [
    ("the undated class is about a quarter empty.", False),
    ("about a quarter (28 %) empty.", True),
    ("three in ten (31 %) cells are missing", True),
    ("three in ten cells are missing", False),
    ("31 % — three in ten — are missing", True),           # digits before the word
    ("that is a third party on the critical path", True),  # idiom
    ("the mode as a third number", True),                   # ordinal
    ("a third of these already stood in 2015", False),      # a year is not the figure
    ("gain is 0.394 %/yr, about a third of Tracker's rate", True),
    ('write "three in ten (31 %)", not "three in ten".', True),  # mentioned, not used
    ("six-fold (2,700 m² against 450 m²)", True),
    ("overstates it six-fold.", False),
    ("the number froze across a tenfold zoom range", False),   # unhyphenated, same claim
    ("a tenfold (10×) zoom range", True),
    ("a hundredfold increase", False),
    ("the manifold of possible grids", True),      # -fold inside a word is not a figure
    ("wrapped in scaffolding", True),
    ("unfold the panel", True),
    # CodeRabbit on PR #11: hand-enumerating the number words left eleven of them
    # out, so these three walked through the gate carrying a claim and no digits.
    ("an elevenfold increase", False),
    ("a thirteenfold rise", False),
    ("a thirtyfold jump", False),
    ("a twenty-twofold rise", False),
    ("an elevenfold (11x) increase", True),
    ("Growth ×7.5 in the table.\n\nOverstates it six-fold.", False),  # not across paragraphs
])
def test_quantity_word_rule_fixtures(text: str, ok: bool) -> None:
    assert (quantity_words_without_digits(text, html=False) == []) is ok, text


@pytest.mark.parametrize("name", ["index.html", *(p.removeprefix("viewer/") for p in PAGES),
                                  *(p.removeprefix("viewer/") for p in spanish_pages())])
def test_the_link_preview_states_no_figure(name: str) -> None:
    """What a shared link shows is written in `<meta content="…">`. The gate removes
    tags before it reads a page, so a number typed there would reach readers with
    nothing accounting for it. Years pass, as they do in prose; the picture's size is
    markup, not a claim, and tests/test_publish.py checks it against the file."""
    texts = [c for key, c in re.findall(r'<meta (?:name|property)="([^"]+)"\s+content="([^"]*)"',
                                        (ROOT / "viewer" / name).read_text())
             if key != "viewport" and not key.endswith((":width", ":height"))]
    assert len(texts) >= 8, "the page has lost its description or its link preview"
    for text in texts:
        assert not figures_in(text, html=False), f"{name}: a figure in the page head: {text!r}"
        assert not quantity_words_without_digits(text, html=False, spanish=name.startswith("es/")), (
            f"{name}: {text!r}")


def test_the_preview_picture_draws_one_figure_the_access_date() -> None:
    """Nothing can check a number once it is pixels. The date the cadastre was read is
    the exception, because the licence asks for it beside the source; it is generated,
    and tests/test_publish.py finds a picture drawn with an older one."""
    from social_image import WORDS, WORDS_ES

    from sensisat.facts import cadastre_read_date
    assert WORDS.keys() == WORDS_ES.keys()
    for words, credit in ((WORDS, "Catastro), accessed"), (WORDS_ES, "Catastro, consultados el")):
        text = " ".join(w for v in words.values() for w in ([v] if isinstance(v, str) else v))
        assert f"{credit} {cadastre_read_date()}" in text
        assert not re.search(r"\d", text.replace(cadastre_read_date(), "", 1))


def test_page_headings_are_numbered_by_css_not_by_hand() -> None:
    """A typed "3." in a heading is a digit the gate must either except or account
    for. Rendered by a CSS counter it is neither — it is not in the source at all."""
    for rel in PAGES:
        assert not re.search(r"<h2>\s*\d", read(rel)), f"{rel}: a heading carries a typed number"
    css = (ROOT / "viewer" / "about.css").read_text()
    assert "counter-increment: section" in css and "content: counter(section)" in css


def test_no_cog_marker_inside_a_string_literal() -> None:
    """In code, "//" or "#" inside a string is TEXT the user would see.

    The first design put cog markers "inside the note: strings". Tested, that would
    have rendered the marker to the reader — and cog cannot parse JavaScript at all
    when a nested array literal ends in its own "]]]" token. Hence the generated
    module. This keeps anyone from reintroducing either.
    """
    for path in (*viewer_js_sources(), ROOT / "sensisat" / "layers.py"):
        text = path.read_text()
        assert "[[[cog" not in text, f"{path.name} carries a cog marker; use facts.generated.js / catalog._fill"


def test_generated_facts_module_is_current() -> None:
    from sync_docs import render_facts_js
    assert FACTS_JS.exists(), "viewer/facts.generated.js missing — run scripts/sync_docs.py"
    assert FACTS_JS.read_text() == render_facts_js(), (
        "viewer/facts.generated.js is stale — run scripts/sync_docs.py, then npm run build")


# ---------------------------------------------------------------------------
# The catalogue: descriptions filled at write time, from that run's own numbers
# ---------------------------------------------------------------------------

@pytest.mark.needs_rasters      # measures the published files under data/processed
def test_the_tracked_sizes_still_describe_the_build() -> None:
    """The size figures are read from statistics/sizes.json, so that a clone without
    the rasters can check the documents. The price is that the record can go stale
    while the files move: an M3 script rewriting its folder under data/processed, or
    a mosaic rewritten by hand, changes what is published and not the record. Where
    the files exist, they are measured again here, exactly as `build.py` measures
    them, so a stale record fails the gate in build.py, publish.py and the pre-push
    hook before a figure built on it is published."""
    from publish import index_json, runtime_index

    from sensisat.catalog import published_sizes
    from sensisat.config import PROCESSED
    from sensisat.facts import SIZES

    measured = published_sizes(PROCESSED, len(index_json(runtime_index()).encode()))
    assert json.loads(SIZES.read_text()) == measured, (
        f"{SIZES.relative_to(ROOT)} no longer describes the files under data/processed. "
        "Rewrite it with `python scripts/build.py --catalog-only`, then run "
        "`python scripts/sync_docs.py` and review the diff.")


@pytest.mark.needs_rasters      # reads the settlement layer from 2016
def test_the_zoomed_out_copies_are_still_what_the_file_holds() -> None:
    """The table on "How SensiSat works" comes from a measurement of the file itself.
    `facts.zoomed_out` refuses it when the layer's area has moved; this is the rest: the
    smaller copies, which a change in how they are made would alter with the area equal."""
    import pandas as pd
    from analysis_26_zoomed_out_copies import OUT, measure
    pd.testing.assert_frame_equal(measure(), pd.read_csv(OUT))


@pytest.mark.needs_rasters      # reads the STAC items under data/processed
def test_stac_descriptions_are_filled_from_the_same_run() -> None:
    """The item states ITS island's figure; the collection the archipelago's.

    `LayerSpec.description` is read from the module imported when the build began,
    so a number written into layers.py lags the build by one run forever. The
    description is therefore a template that `catalog._fill` completes from the
    statistics this run just computed. This checks the number in the text equals
    the number in the same item's `sensisat:statistics` — same file, same run.
    """
    items = sorted((ROOT / "data/processed/settlement-era-a").glob("*/settlement-era-a-*.json"))
    assert items, "no settlement-era-a items on disk"
    for item_path in items:
        item = json.loads(item_path.read_text())
        desc = item["properties"]["description"]
        assert "{" not in desc, f"{item_path.name}: unfilled placeholder in description"
        stats = item["properties"]["sensisat:statistics"]
        expected = round(100 * stats["pre-2016, undated"] / stats["footprint_km2"])
        stated = int(re.search(r"The (\d+) % that cannot inherit", desc).group(1))
        assert stated == expected, f"{item_path.name}: description says {stated} %, its own statistics give {expected} %"

    coll = json.loads((ROOT / "data/processed/settlement-era-a/collection.json").read_text())
    assert "{" not in coll["description"]
    for name in ("density-trend",):
        c = json.loads((ROOT / f"data/processed/{name}/collection.json").read_text())
        assert "{" not in c["description"], f"{name}: unfilled placeholder"



# ---------------------------------------------------------------------------
# Section-level surfaces: docs/*.md and CLAUDE.md declare where their numbers came from
# ---------------------------------------------------------------------------

def test_every_section_with_a_figure_declares_its_source() -> None:
    """docs/ holds ~1,700 figures, overwhelmingly historical; a registry entry each
    would be abandoned in a week. So the unit is the section: every section that
    states a figure names the script or data file that produced it, under its heading.
    The declaration records origin — what verifies digits is cog and the collision
    check below. A historical digit mis-typed once is caught by nothing mechanical."""
    problems = [f"  {rel}: {p}" for rel in SECTION_SURFACES
                for p in declaration_problems((ROOT / rel).read_text())]
    assert not problems, (
        "sections stating figures with no declared source, or a source that does not exist:\n"
        + "\n".join(problems)
        + "\n\nAdd under the heading: <!-- figures: scripts/analysis_NN_x.py; "
          "docs/figures/data/m0_x.csv @ YYYY-MM-DD -->  (or external:<what> / measured:<how>)")


@pytest.mark.parametrize("md,ok", [
    ("# T\n\nintro\n\n## A\n<!-- figures: scripts/build.py @ 2026-09-19 -->\n12 km² built\n", True),
    ("# T\n\n## A\n\n12 km² built with no declaration\n", False),
    ("# T\n\n12 km² in the preamble, undeclared\n\n## A\ntext\n", False),           # H1 preamble
    ("# T\n<!-- figures: scripts/build.py @ 2026-09-19 -->\n12 km²\n\n## A\ntext\n", True),
    ("## A\n<!-- figures: scripts/nope.py @ 2026-09-19 -->\n12 km²\n", False),          # missing file
    ("## A\n<!-- figures: external:Cloudflare price list, read 2026-09-20; scripts/build.py @ 2026-09-20 -->\n$4\n", True),
    ("## A\n<!-- figures: scripts/build.py, scripts/nope.py @ 2026-09-20 -->\n$4\n", False),  # comma is not a separator
    ("## A\n<!-- figures: measured:Chrome DevTools @ 2026-09-20 -->\n150 KiB\n", True),
    ("## A\n\nno figures, no declaration needed\n", True),
    ("## A\n\nyears alone: 1985 to 2015, decision 7\n", True),                          # excepted only
])
def test_section_declaration_fixtures(md: str, ok: bool) -> None:
    assert (declaration_problems(md) == []) is ok, declaration_problems(md)


def test_markdown_cog_regions_stand_alone() -> None:
    """In Markdown a comment line ends the paragraph it interrupts, so a region set
    mid-sentence renders as three paragraphs. A region must be preceded and followed
    by a blank line (or a file boundary) and generate whole lines."""
    problems = []
    for rel in [d for d in DOCUMENTS if d.endswith(".md")]:
        lines = (ROOT / rel).read_text().splitlines()
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith("<!--[[[cog") and i > 0 and lines[i - 1].strip():
                problems.append(f"  {rel}:{i + 1} region opens mid-paragraph")
            if ln.strip() == "<!--[[[end]]]-->" and i + 1 < len(lines) and lines[i + 1].strip():
                problems.append(f"  {rel}:{i + 1} region closes mid-paragraph")
    assert not problems, "Markdown cog regions must stand alone:\n" + "\n".join(problems)


# ---------------------------------------------------------------------------
# The collision check: a live value typed by hand anywhere in prose
# ---------------------------------------------------------------------------

def test_no_live_figure_is_typed_by_hand() -> None:
    """The check that closes the docs/ drift hole without 1,700 registry entries.
    A figure the build computes, found typed in prose, is a copy that the next build
    will silently orphan — unless a human has decided, once, that it is a historical
    measurement which happens to coincide (recorded with its reason in the fixture)."""
    allowed = {(e["file"], e["figure"]): e["why"] for e in json.loads(COLLISIONS_ALLOWED.read_text())}
    hits = hand_typed_live_figures()
    new = [f"  {rel}: {fig}  (= {', '.join(names)})" for (rel, fig), names in sorted(hits.items())
           if (rel, fig) not in allowed]
    dead = [f"  {rel}: {fig}" for (rel, fig) in allowed if (rel, fig) not in hits]
    assert not new, (
        "a figure the build computes is typed by hand in prose:\n" + "\n".join(new)
        + "\n\nEither generate it (a cog region calling sensisat/facts.py) or, if it is a "
          "historical measurement that coincides with the current build, add it to "
          "tests/fixtures/figure_collisions.json saying why.")
    assert not dead, "allowed collisions no longer present — delete them:\n" + "\n".join(dead)


# ---------------------------------------------------------------------------
# The evidence files: every table under docs/figures/data has a known origin
# ---------------------------------------------------------------------------

def test_every_data_file_has_a_producer_or_a_manifest_entry() -> None:
    """The declarations above point at these files as evidence. A CSV that nothing
    writes cannot be regenerated, so it must at least say which commit introduced it
    and what it is — eight M0 tables and the four label files are of that kind."""
    manifest = {e["file"]: e for e in json.loads(MANIFEST.read_text())}
    problems = []
    for p in sorted(DATA_DIR.iterdir()):
        if p.suffix not in (".csv", ".json") or p.name == MANIFEST.name:
            continue
        if code_referring_to(p.name):
            continue
        e = manifest.get(p.name)
        if not e:
            problems.append(f"  {p.name}: no code names it and no manifest entry")
        elif not re.fullmatch(r"[0-9a-f]{7,40}", e.get("introduced", "")) or not e.get("why"):
            problems.append(f"  {p.name}: manifest entry needs 'introduced' (a commit) and 'why'")
    for name in manifest:
        if not (DATA_DIR / name).exists():
            problems.append(f"  {name}: in the manifest but not on disk — delete the entry")
    assert not problems, ("data files with no known origin:\n" + "\n".join(problems)
                          + "\n\nName the file in the script that writes it, or add it to "
                            "docs/figures/data/manifest.json with the commit that introduced it.")


# ---------------------------------------------------------------------------
# The attestation fingerprint moves with figures, not with prose
# ---------------------------------------------------------------------------

def test_fingerprint_ignores_rewording_and_notices_a_figure() -> None:
    """The human review is attested with a hash over the SET of figures. Rewording a
    sentence must leave it valid; changing one figure, one declaration or one
    registry key must expire it — otherwise the attestation is either nagging or
    meaningless."""
    page = PAGE.read_text()
    base = fingerprint()
    reworded = page.replace("This page explains that", "This page describes that", 1)
    assert reworded != page
    assert fingerprint({"viewer/about-the-data.html": reworded}) == base, "rewording changed the hash"
    with_figure = page.replace("</p>", " Another 42.7 km² here.</p>", 1)
    assert fingerprint({"viewer/about-the-data.html": with_figure}) != base, "a new figure left the hash unchanged"
    md = (ROOT / "docs/pipeline.md").read_text()
    redeclared = md.replace("@ 2026-09-19 -->", "@ 2026-09-20 -->", 1)
    assert redeclared != md
    assert fingerprint({"docs/pipeline.md": redeclared}) != base, "an edited declaration left the hash unchanged"


def test_the_review_notices_a_sentence_of_the_map_that_uses_another_fact() -> None:
    """`${FACTS.a}` changed to `${FACTS.b}` moves no token, and both facts exist, so
    only the record of which entry uses which fact can show it."""
    from sensisat.figures import fact_bindings

    rel = "viewer/text.en.js"
    js, base = read(rel), fingerprint()
    note = "layers.covered-agriculture.note"
    assert [fact for fact, _ in fact_bindings(rel)[note]] == ["FACTS.greenhouse_flagged_pct"]
    assert all(value for uses in fact_bindings(rel).values() for _, value in uses), "a fact that prints nothing"
    assert sum(map(len, fact_bindings(rel).values())) == js.count("FACTS.")
    [[_, printed]] = fact_bindings(rel, {rel: js.replace("FACTS.greenhouse_flagged_pct", "FACTS.undated_pct")})[note]
    for other in ("FACTS.undated_pct", "FACTS['undated_pct']", 'FACTS["undated_pct"]'):
        swapped = js.replace("FACTS.greenhouse_flagged_pct", other)
        assert swapped != js
        assert fact_bindings(rel, {rel: swapped})[note] == [[other, printed]]
        assert fingerprint({rel: swapped}) != base
    reworded = js.replace("Removed from the settlement", "Taken out of the settlement")
    assert reworded != js and fingerprint({rel: reworded}) == base


def _facts_out_of_sight(js: str) -> list[str]:
    """Uses of the generated figures that the review would record under another name than
    the sentence they end up in: through a constant, or under a renamed table."""
    from sensisat.translation import _without_js_comments, read_js

    code = re.sub(r"(?m)^import \{ (?:FACTS|FACTS_ES as FACTS) \} from '\./facts\.generated\.js';$", "",
                  _without_js_comments(js))
    found = re.findall(r"\bFACTS\w*[^\n]{0,20}", re.sub(r"\$\{\s*FACTS(?:\.\w+|\[[^\]]*\])\s*\}", "", code))
    constants = set(re.findall(r"(?m)^const (\w+)", code))
    return found + [path for path, entry in read_js(js)[0].items()
                    if "FACTS" in entry.body and path.split(".")[0] in constants]


def test_every_generated_figure_of_the_map_stands_in_its_sentence() -> None:
    """With `const N = FACTS.undated_pct` and `${N}` in a note, the review records the fact
    under N, so a note changed from `${N}` to `${M}` would leave it current."""
    for path in (ROOT / "viewer").glob("text.*.js"):
        if not path.name.endswith(".test.js"):
            assert not _facts_out_of_sight(path.read_text()), (
                f"{path.name}: write ${{FACTS.name}} inside the sentence that shows it")


@pytest.mark.parametrize("old,new", [
    ("export default {", "const N = FACTS.undated_pct;\nexport default {"),
    ("export default {", "const N = FACTS['undated_pct'];\nexport default {"),
    ("export default {", "const N = `${FACTS.undated_pct}`;\nexport default {"),
    ("export default {", "const G = FACTS;\nexport default {"),
    ("import { FACTS } from", "import { FACTS as G } from"),
    ("${FACTS.undated_pct}", "${number(FACTS.undated_pct)}"),
])
def test_a_generated_figure_taken_elsewhere_first_is_found(old: str, new: str) -> None:
    js = read("viewer/text.en.js")
    assert js.count(old) == 1
    assert _facts_out_of_sight(js.replace(old, new))


# ---------------------------------------------------------------------------
# The exceptions stay narrow
# ---------------------------------------------------------------------------

def test_no_exception_matches_a_token_carrying_a_unit() -> None:
    """If it has km² or % beside it, it is a measurement whatever its shape."""
    for surface, text, html in (*((rel, read(rel), True) for rel in PAGES),
                                ("README", README.read_text(), False)):
        for m in TOKEN.finditer(_prose(text, html=html)):
            tok = m.group().strip()
            if re.search(r"(km²|km2|m²|MiB|%|×)$", tok):
                assert not YEAR.match(tok), f"{surface}: year rule swallowed {tok!r}"


@pytest.mark.parametrize("text,kept", [
    ("see section 7 for the numbers", set()),          # cross-reference
    ("Table 12 % and Table 12.5 and Table 3 km²", {"12 %", "12.5", "3 km²"}),   # an amount after it
    ("Table 12 ha, Figure 15 metres, Table 7 years", {"12 ha", "15 m", "7 years"}),
    ("Epoch 1 is a baseline", set()),                   # an index
    ("projected to EPSG:4326", set()),                  # a coordinate system
    ("recorded with a SHA-256", set()),                 # a hash length
    ("it was M3 that found it", set()),                 # an identifier
    ("doi:10.1016/j.rse.2014.02.015 .", set()),         # a DOI
    ("rgba(255,190,90,.9) and 90deg", set()),           # CSS
    ("a 30-metre square, 30 metres wide", {"30 m"}),   # one figure, three spellings
    ("released under CC BY 4.0", set()),                # a licence version
    ("right 6 to 7 times in 10", {"6 to 7 times in 10"}),
    ("about 463 ± 83 km² of land", {"463 ± 83 km²"}),
    ("drops by 26–52 % at the join", {"26–52 %"}),
    ("between 1985-2015 and 2016", set()),               # a year range, a year
    ("status: proposal, 2026-09-19.", set()),            # a date
    ("decision 7 says; guardrail G6 holds", set()),      # references
    ("maplibre-gl-js#4479 is open", set()),              # an issue number
    ("see analysis_01_totals.py", set()),                # an identifier
    ("<!-- figures: scripts/analysis_01_totals.py; x.csv @ 2026-09-19 --> 12 km²", {"12 km²"}),
    ("under Regulation (EU) 1159/2013 and licence v1.0", set()),   # a law and a version
])
def test_structure_is_not_a_figure_and_composites_are_one_token(text: str, kept: set) -> None:
    assert figures_in(text, html=False) == kept


@pytest.mark.parametrize("html,kept", [
    ('<a href="#table-4">Table 4</a> says how often', set()),
    ('<a href="#figure-1">Figure\n  1</a>', set()),
    ('<caption id="table-4">Table 4. How well</caption>', set()),
    ("<figcaption>Figure 1. It grows</figcaption>", set()),
    ("Table 4 says how often", {"4"}),                       # a citation must be a link
    ('<a href="#table-4">Table 5</a>', {"5"}),               # to the table it names
    ('<a href="#table-1">Figure 1</a>', {"1"}),
    ('<a href="#table-4">Table 4 %</a>', {"4 %"}),
    ("<caption>Table 12.5 of land</caption>", {"12.5"}),
    ("Table 12–15 %", {"12–15 %"}),                          # an amount after the word
    ("Table 12 <em>%</em>", {"12"}),
    ("Table 12 &#37;, Figure 13&nbsp;%", {"12", "13"}),
    ("Figure 12 km, Table 13 percent", {"12", "13"}),
])
def test_only_a_link_or_a_caption_names_a_table(html: str, kept: set) -> None:
    assert figures_in(html, html=True) == kept


@pytest.mark.parametrize("text,exempt", [
    ("1. There is no single number", True),
    ("## 3. The result", True),
    ("   2. a nested list item", True),
    ("the total reached 12.", False),      # the case the shape rule got wrong
    ("it fell to 7.", False),
    ("the ratio was 1.234", False),
])
def test_list_marker_rule_is_positional(text: str, exempt: bool) -> None:
    exempt_at = {m.start(1) for m in LIST_MARKER_AT_LINE_START.finditer(text)}
    toks = list(TOKEN.finditer(text))
    assert toks, text
    assert (toks[0].start() in exempt_at) is exempt, f"{text!r}: exempt={not exempt} — wrong"


def test_data_version_ignores_hook_environment(monkeypatch: pytest.MonkeyPatch,
                                               tmp_path: Path) -> None:
    """Git exports GIT_DIR to the pre-push hook. Inherited, it made `data_version()`'s
    `git log` come back empty, and the mtime fallback supplied the checkout date —
    so the hook passed only in a clone old enough for the two to coincide.

    The statistics live in a throwaway repository committed on a date no file
    modification time can match, so the fallback cannot pass by coincidence."""
    import os

    from sensisat import facts
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    stats = tmp_path / "data" / "processed" / "statistics" / "layers.json"
    stats.parent.mkdir(parents=True)
    stats.write_text("{}\n")
    dated = clean | {"GIT_AUTHOR_DATE": "2000-01-02T00:00:00Z",
                     "GIT_COMMITTER_DATE": "2000-01-02T00:00:00Z"}
    for cmd in (["init", "-q"], ["add", "."],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "stats"]):
        subprocess.run(["git", *cmd], cwd=tmp_path, env=dated, check=True, capture_output=True)
    monkeypatch.setattr(facts, "STATS", stats)
    # What a hook sees: GIT_DIR pointing at the repository whose hook is running.
    git_dir = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=ROOT, env=clean,
                             capture_output=True, text=True, check=True).stdout.strip()
    monkeypatch.setenv("GIT_DIR", git_dir)
    assert facts.data_version().endswith("data of 2000-01-02")


#: Every way a document can SHOW the declaration syntax instead of using it. Four
#: variants of one bug have been found here, three of them by review after the fix
#: that was meant to close it — so the list is the test, and a new construct is one
#: row rather than one more assertion buried in a function.
#:
#: What makes this family dangerous: NONE of the four ever changed the declaration
#: COUNT. A quoted example that is read as real either adds an entry nobody wrote or,
#: because DECLARATION is non-greedy and spans newlines, swallows the real one that
#: follows and takes its place. The total looks right either way, which is how the
#: first variant survived two attestations of CLAUDE.md and figure-provenance.md.
#: So every row asserts the CONSEQUENCE — the section fails the gate — and not just
#: that the parse came back empty.
DECL = "<!-- figures: scripts/build.py @ 2026-09-21 -->"
SHOWN_NOT_USED = [
    ("inline span, one backtick", f"`{DECL}`"),
    # Variant 4 (CodeRabbit, PR #11): a code span is a run of N backticks closed by a
    # run of N. The pattern assumed N was 1, so only the delimiters were blanked.
    ("inline span, two backticks", f"``{DECL}``"),
    ("inline span, three backticks", f"```{DECL}```"),
    ("fenced block, backticks", f"```\n{DECL}\n```"),
    # Variant 2: Markdown fences with ``` or ~~~; the first fix masked only ```.
    ("fenced block, tildes", f"~~~\n{DECL}\n~~~"),
    ("fenced block, with an info string", f"~~~python\n{DECL}\n~~~"),
    # Variant 3: the mask closed on ANY later run of the same character, so a fence
    # that is only a PREFIX of a longer word ended it and exposed what followed.
    ("closing fence is only a prefix of a word",
     f"~~~python\nx = 1\n~~~notaclosingfence\n{DECL}\n~~~"),
    ("a ``` block is not closed by ~~~", f"```\n{DECL}\n~~~"),
    ("closing fence longer than the opener", f"~~~\n{DECL}\n~~~~~"),
    ("fence indented up to three spaces", f"   ~~~\n{DECL}\n   ~~~"),
]


@pytest.mark.parametrize("name,shown", SHOWN_NOT_USED, ids=[n for n, _ in SHOWN_NOT_USED])
def test_a_declaration_shown_as_an_example_is_not_read_as_a_real_one(name: str, shown: str):
    """A document that explains the syntax must not thereby declare itself."""
    md = f"## A section\n\nWrite it like this:\n\n{shown}\n\nThe total is 12 km².\n"
    assert declarations(md) == [], f"{name}: the example was read as a declaration"
    assert declaration_problems(md), (
        f"{name}: the section passed the gate on an example as its source")
    assert len(_without_code(md)) == len(md), f"{name}: masking shifted the offsets"


def test_masking_examples_does_not_hide_a_real_declaration():
    """The other direction, and the one that would be caught late: mask too much and a
    real declaration disappears, which reads as "undeclared figures" — fail-closed and
    noisy. Mask too little and an example stands in for it — fail-open and silent. The
    gate is only useful if both hold, so both are asserted."""
    real = f"## Real\n{DECL}\n\nthe total is 12 km².\n"
    assert [m.group("sources") for m in declarations(real)] == ["scripts/build.py"]
    assert not declaration_problems(real), "a real declaration stopped being read"

    # The original 2026-09-30 finding, end to end: in CLAUDE.md the quoted example
    # SWALLOWED the real declaration of "Before the site goes public", so the scan
    # recorded a source nobody wrote and the real pair was never seen. Both real
    # declarations must survive an example sitting between them.
    md = (
        f"## Real\n{DECL}\n\nthe total is 12 km².\n\n"
        "## How to write one\n"
        "Every section carries `<!-- figures: <source>; … @ <date> -->` under its heading.\n\n"
        "## Also real\n<!-- figures: scripts/publish.py @ 2026-09-21 -->\n\n7 layers.\n"
    )
    assert [m.group("sources") for m in declarations(md)] == [
        "scripts/build.py", "scripts/publish.py"]
    assert declaration(md).group("sources") == "scripts/build.py"


def test_no_real_document_declares_a_source_that_is_really_prose():
    """The regression the test above describes, on the real files: every source a
    document declares must look like a source list, not like a sentence that a quoted
    example leaked into."""
    problems = []
    for rel in SECTION_SURFACES:
        for m in declarations(read(rel)):
            src = m.group("sources")
            # The leak's signature, measured: no real declaration in the corpus
            # contains a backtick, a newline or a "-->", and a swallowed one
            # contains all three. Length does not discriminate — the longest real
            # declaration is 465 characters.
            if "`" in src or "\n" in src or "-->" in src:
                problems.append(f"  {rel}: {src[:80]!r}…")
    assert not problems, (
        "a declaration was parsed out of prose rather than out of a declaration:\n"
        + "\n".join(problems))


if __name__ == "__main__":
    if "--write-baseline" not in sys.argv:
        raise SystemExit(__doc__ + "\n\nusage: python tests/test_documented_numbers.py --write-baseline")
    EXEMPTIONS_BASELINE.parent.mkdir(exist_ok=True)
    EXEMPTIONS_BASELINE.write_text(json.dumps(current_exemptions(), indent=2) + "\n")
    print(f"wrote {EXEMPTIONS_BASELINE.relative_to(ROOT)}")
