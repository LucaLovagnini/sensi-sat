"""The check that the Spanish still says what the English says (issue #80).

Tried on a made-up site: two small pages and a small file of map texts. It is translated
here, accepted with the tool, and then broken in one place at a time. Every break must be
found, and the message must name the text and what is wrong with it.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pytest

from sensisat import figures, translation
from sensisat.config import ROOT
from sensisat.figures import as_english, figures_in, quantity_words_without_digits, spanish_notation

sys.path.insert(0, str(ROOT / "scripts"))
import sync_docs  # noqa: E402
import translation as command  # noqa: E402  (scripts/translation.py)

ABOUT = """<!doctype html>
<html lang="en">
<head>
<title>About the data</title>
<meta name="description" content="What the numbers mean.">
<link rel="canonical" href="https://sensisat.org/about-the-data">
<link rel="stylesheet" href="about.css">
</head>
<body>
<h1>About the data</h1>
<p>It grew by <strong>+4.7 %</strong> from 1990 to 2015, and then the 20,136 oldest
  houses were read on 2026-09-19 (section 7).</p>
<p>The map holds
<!--[[[cog cog.out(km2(area("buildings-dated"))) ]]]-->
104.33
<!--[[[end]]]-->
km² of buildings and
<!--[[[cog cog.out(km2(area("density-current"))) ]]]-->
320.95
<!--[[[end]]]-->
km² of sealed ground. <a href="index.html" title="Open the map">Back</a>.</p>
<table><tr><td>GHSL</td><td>469.5</td><td>
<!--[[[cog cog.outl(f.meaning("x")) ]]]-->
0 = no building, 1 to 127 = a year.
<!--[[[end]]]-->
</td></tr></table>
</body>
</html>
"""
INDEX = """<!doctype html>
<html lang="en">
<head><title>Map</title><link rel="canonical" href="https://sensisat.org/">
<meta property="og:locale" content="en_GB"><meta property="og:locale:alternate" content="es_ES"></head>
<body>
<p><a href="es/" hreflang="es" lang="es">Español</a></p>
<div class="field"><span>Layer</span><select id="layer"></select></div>
<button title="Play through the years">&#9658;</button>
<script type="module" src="app.bundle.js"></script>
</body>
</html>
"""
TEXTS = """import { FACTS } from './facts.generated.js';

/** Joins what there is. */
const clauses = (...parts) => parts.filter(Boolean).join(' · ');
const areaOf = (subject) => ({where}) => clauses(`Area of ${subject}, ${where}`);

export default {
  layers: {
    'loss-events': {
      title: 'Gained and lost',
      // A comment for whoever edits this.
      note: `Radar calls ${FACTS.greenhouse_flagged_pct} % of these built, and `
        + '33.8 % of the houses have a round year.',
      area: areaOf('gained and lost'),
      amounts: ({gained, lost}) => `<b>${gained}</b> km² new, <b>${lost}</b> km² lost`,
    },
  },
  under: (amount) => `under ${amount}`,
};
"""
PAGE = "es/about-the-data.html"
#: (file, English, Spanish), replaced in the started files below their comments.
SPANISH = [
    (PAGE, "<title>About the data", "<title>Sobre los datos"),
    (PAGE, 'content="What the numbers mean."', 'content="Qué significan los números."'),
    (PAGE, "<h1>About the data", "<h1>Sobre los datos"),
    (PAGE, "<p>It grew by", "<p>Creció un"),
    (PAGE, " from 1990 to 2015, and then the", " de 1990 a 2015, y las"),
    (PAGE, " oldest\n  houses were read on 2026-09-19 (section 7).</p>",
     " casas\n  más antiguas se leyeron el 19 de septiembre de 2026 (sección 7).</p>"),
    (PAGE, "<p>The map holds\n", "<p>El mapa tiene\n"),
    (PAGE, "\nkm² of buildings and\n", "\nkm² de edificios y\n"),
    (PAGE, "104.33", "104,33"),                          # what scripts/sync_docs.py does
    (PAGE, "320.95", "320,95"),
    (PAGE, "\nkm² of sealed ground. ", "\nkm² de suelo sellado. "),
    (PAGE, 'title="Open the map">Back</a>.</p>', 'title="Abrir el mapa">Volver</a>.</p>'),
    (PAGE, 'f.meaning("x")) ]]]-->\n0 = no building, 1 to 127 = a year.',
     'f.meaning("x", language="es")) ]]]-->\n0 = ningún edificio, 1 a 127 = un año.'),
    ("es/index.html", "<title>Map", "<title>Mapa"),
    ("es/index.html", ">Español</a>", ">English</a>"),
    ("es/index.html", "<span>Layer", "<span>Capa"),
    ("es/index.html", '<button title="Play through the years"', '<button title="Reproducir los años"'),
    ("text.es.js", "`Area of ${subject}", "`Superficie de ${subject}"),
    ("text.es.js", "title: 'Gained and lost'", "title: 'Ganado y perdido'"),
    ("text.es.js", "note: `Radar calls ${FACTS.greenhouse_flagged_pct} % of these built, and `\n"
     "        + '33.8 % of the houses have a round year.'",
     "note: `El radar da por construido el ${FACTS.greenhouse_flagged_pct} % de ellos, y `\n"
     "        + 'el 33,8 % de las casas tiene un año redondo.'"),
    ("text.es.js", "area: areaOf('gained and lost')", "area: areaOf('ganado y perdido')"),
    ("text.es.js", "</b> km² new, <b>${lost}</b> km² lost`", "</b> km² nuevos, <b>${lost}</b> km² perdidos`"),
    ("text.es.js", "under: (amount) => `under ${amount}`", "under: (amount) => `menos de ${amount}`"),
]


def edit(viewer: Path, file: str, old: str, new: str) -> None:
    """Replace the one `old` that is not inside a comment holding English."""
    text = (viewer / file).read_text()
    notes = [m.span() for m in re.finditer(r"<!-- en.*?-->|// en.*", text)]
    at = [m.start() for m in re.finditer(re.escape(old), text)
          if not any(a <= m.start() and m.start() + len(old) <= b for a, b in notes)]
    assert len(at) == 1, f"{len(at)} times in {file}: {old!r}"
    (viewer / file).write_text(text[:at[0]] + new + text[at[0] + len(old):])


def problems(viewer: Path) -> list[str]:
    return translation.check(viewer).problems


def text_id(viewer: Path, file: str, said: str) -> str:
    texts = translation._read_pair(viewer, {es: en for en, es in translation._counterparts()}[file], file)[2]
    return next(t.id for t in texts if said in t.said)


@pytest.fixture(scope="module")
def translated(tmp_path_factory) -> Path:
    viewer = tmp_path_factory.mktemp("site") / "viewer"
    viewer.mkdir()
    for name, text in (("about-the-data.html", ABOUT), ("index.html", INDEX), ("text.en.js", TEXTS)):
        (viewer / name).write_text(text)
    assert translation.create(viewer) == ["es/index.html", PAGE, "text.es.js"]
    for change in SPANISH:
        edit(viewer, *change)
    for _, spanish in translation._counterparts():
        assert not translation.accept(spanish, [], viewer=viewer)[1]
    assert not translation.accept(PAGE, [text_id(viewer, PAGE, "GHSL")], viewer=viewer, same=True)[1]
    return viewer


@pytest.fixture
def site(translated, tmp_path) -> Path:
    return Path(shutil.copytree(translated, tmp_path / "viewer"))


def test_a_translation_that_is_current_passes(site):
    report = translation.check(site)
    assert report.problems == []
    assert report.summary == "21 Spanish texts in 3 files, 0 problems"


def test_no_spanish_yet_is_said_and_is_not_a_failure(tmp_path, capsys):
    (tmp_path / "index.html").write_text(INDEX)
    assert command.check(tmp_path) == 0
    assert "no Spanish page yet, so there was nothing to check" in capsys.readouterr().out


def test_the_pages_checked_are_the_pages_shipped():
    from publish import VIEWER_FILES
    assert sorted(translation.PAGES) == sorted(n for n in VIEWER_FILES if n.endswith(".html"))


#: One break at a time: (file, old, new, and what the message must hold).
BREAKS = {
    # 1. The English changed and the comment did not.
    "English reworded": ("about-the-data.html", "The map holds", "The map now holds",
                         ["(<p>, line", "«El mapa tiene", "OUTDATED", "The map {+now+}"]),
    "English attribute reworded": ("about-the-data.html", 'title="Open the map"', 'title="See the map"',
                                   ["title of <a>", "OUTDATED", "[-Open-] {+See+}"]),
    "English map text reworded": ("text.en.js", "have a round year", "have a rounded year",
                                  ["text layers.loss-events.note", "OUTDATED", "[-round-] {+rounded+}"]),
    "English helper reworded": ("text.en.js", "`Area of ${subject}, ${where}`", "`Area of ${subject} in ${where}`",
                                ["text areaOf", "OUTDATED"]),
    "English generated sentence reworded": ("about-the-data.html", "0 = no building", "0 = nothing there",
                                            ["OUTDATED", "[-no building,-] {+nothing there,+}"]),
    "a figure from another fact in English": ("about-the-data.html", 'area("density-current")', 'area("density-trend")',
                                              ["OUTDATED", "the generated figures differ", "density-trend"]),
    # 2. The comment was updated by hand.
    "comment edited by hand": (PAGE, ": About the data -->\n<h1>", ": About our data -->\n<h1>",
                               ["«Sobre los datos»", "OUTDATED"]),
    # 3. Never translated, with or without a number.
    "one text left in English": (PAGE, "<h1>Sobre los datos", "<h1>About the data", ["(<h1>, line", "NEVER TRANSLATED"]),
    "one attribute left in English": (PAGE, 'title="Abrir el mapa"', 'title="Open the map"',
                                      ["title of <a>", "NEVER TRANSLATED"]),
    "one map text left in English": ("text.es.js", "=> `menos de ", "=> `under ", ["text under", "NEVER TRANSLATED"]),
    "half a text left in English": (PAGE, "\nkm² de suelo sellado. ", "\nkm² of the sealed ground. ",
                                    ["still holds English words (of, the)"]),
    "a generated sentence left in English": (PAGE, 'f.meaning("x", language="es")', 'f.meaning("x")',
                                             ["a generated text in English"]),
    "most of a text lost": (PAGE, " casas\n  más antiguas se leyeron el 19 de septiembre de 2026 (sección 7).", "",
                            ["less than half as long"]),
    # 4. The numbers.
    "a number differs": (PAGE, "+4,7 %", "+4,8 %", ["missing in Spanish: +4.7 %; only in Spanish: +4.8 %"]),
    "a sign differs": (PAGE, "+4,7 %", "−4,7 %", ["only in Spanish: -4.7 %"]),
    "a unit differs": ("text.es.js", "33,8 %", "33,8 km²", ["only in Spanish: 33.8 km²"]),
    "a year differs": (PAGE, "de 1990 a 2015", "de 1990 a 2016", ["missing in Spanish: 2015; only in Spanish: 2016"]),
    "a month differs": (PAGE, "19 de septiembre", "19 de octubre", ["only in Spanish: 2026–10–19"]),
    "a section differs": (PAGE, "sección 7", "sección 8", ["missing in Spanish: 7"]),
    "two numbers swapped": (PAGE, "de 1990 a 2015", "de 2015 a 1990", ["in another order"]),
    "a number in a cell without words": (PAGE, "<td>469,5<", "<td>469,6<", ["«469,6»", "only in Spanish: 469.6"]),
    "a decimal point": (PAGE, "<td>469,5<", "<td>469.5<", ["a point inside a number: 469.5"]),
    "a point for thousands": (PAGE, "20\u202f136", "20.136", ["a point inside a number: 20.136"]),
    "English thousands": (PAGE, "20\u202f136", "20,136", ["missing in Spanish: 20136; only in Spanish: 20.136"]),
    "a generated figure from another fact": (PAGE, 'area("density-current")', 'area("density-trend")',
                                             ["the generated figures differ"]),
    "a figure of the map from another fact": ("text.es.js", "${FACTS.greenhouse_flagged_pct}", "${FACTS.undated_pct}",
                                              ["only in Spanish: ${FACTS.undated_pct}"]),
    "two values swapped": ("text.es.js", "<b>${gained}</b> km² nuevos, <b>${lost}</b>",
                           "<b>${lost}</b> km² nuevos, <b>${gained}</b>", ["in another order"]),
    "two generated figures swapped": (
        PAGE, 'area("buildings-dated"))) ]]]-->\n104,33\n<!--[[[end]]]-->\nkm² de edificios y\n<!--[[[cog cog.out(km2(area("density-current"',
        'area("density-current"))) ]]]-->\n104,33\n<!--[[[end]]]-->\nkm² de edificios y\n<!--[[[cog cog.out(km2(area("buildings-dated"',
        ["the generated figures differ", "in another order"]),
    "a generated figure typed by hand": (
        PAGE, '<!--[[[cog cog.out(km2(area("buildings-dated"))) ]]]-->\n104,33\n<!--[[[end]]]-->', "104,33",
        ["only in Spanish: 104.33", "the generated figures differ"]),
    "the map's figures in English notation": ("text.es.js", "FACTS_ES as FACTS", "FACTS", ["import { FACTS_ES as FACTS }"]),
    "a version differs": (PAGE, "(sección 7)", "(sección 7, v1.1)", ["only in Spanish: 1, v1.1"]),
    "a symbol differs": ("es/index.html", "&#9658;", "&#9668;", ["reads ◄ where the English reads ►"]),
    # 5. The structure, and text the check cannot see.
    "a paragraph only in English": ("about-the-data.html", "<table>", "<p>One more thing.</p>\n<table>",
                                    ["the structure differs", "«One more thing.» has no counterpart"]),
    "a paragraph lost in Spanish": ("about-the-data.html", "<h1>About the data</h1>\n", "",
                                    ["the structure differs", "«Sobre los datos» translates no text"]),
    "a tag lost": (PAGE, "<strong>+4,7 %</strong>", "+4,7 %", ["the tags inside it differ", "strong"]),
    "a link to another place": (PAGE, 'href="index.html"', 'href="../index.html"', ["the tags inside it differ"]),
    "the link to English leads to Spanish": ("es/index.html", 'href="../" hreflang="en"', 'href="es/" hreflang="es"',
                                             ["the tags inside it differ", "'../'"]),
    "a style sheet address not adapted": (PAGE, 'href="../about.css"', 'href="about.css"', ["the structure differs", "about.css"]),
    "the page still says it is in English": (PAGE, '<html lang="es">', '<html lang="en">', ["the structure differs"]),
    "text outside any text": (PAGE, "<table>", "Texto suelto\n<table>", ["«Texto suelto»", "a tag of its own"]),
    "text outside any text, in English": ("index.html", "<select", "loose <select", ["in the English page", "«loose»"]),
    "an attribute nobody thought of": ("index.html", "<select ", '<select data-tip="Pick one" ',
                                       ["in the English page", "'data-tip'"]),
    "a <meta> nobody thought of": ("index.html", "<title>", '<meta name="abstract" content="A map."><title>',
                                   ["<meta> 'abstract'"]),
    "a comment a browser ends earlier": (PAGE, "<table>", "<!--> Oculto al control -->\n<table>", ["does not end where"]),
    "a comment above nothing": (PAGE, "</body>", "<!-- en 00000000 new: Gone. -->\n</body>", ["a note above no text"]),
    "a tag never closed": (PAGE, "</h1>", "", ["closes <h1>"]),
    "a file nobody checks": ("es/more.html", None, "<p>Más</p>", ["viewer/es/more.html: the check does not know"]),
    "a page missing": ("es/index.html", "", None, ["viewer/es/index.html: missing"]),
    # 6. The entries of the map's file.
    "an entry missing": ("text.es.js", "  under: (amount) => `menos de ${amount}`,\n", "", ["the entry under is missing"]),
    "an entry too many": ("text.es.js", "  under: (", "  over: 'más de',\n  under: (", ["the entry over is not in English"]),
    "a file the reader cannot follow": ("text.es.js", "export default", "f();\nexport default", ["neither an import"]),
    "wrongly marked as a name": (PAGE, "<td>GHSL", "<td>GHSL de Europa", ["marked as the same in both languages"]),
}


@pytest.mark.parametrize("file,old,new,wanted", BREAKS.values(), ids=BREAKS)
def test_every_way_to_be_wrong_is_found_and_named(site, file, old, new, wanted):
    if old is None:
        (site / file).write_text(new)
    elif new is None:
        (site / file).unlink()
    else:
        edit(site, file, old, new)
    found = "\n".join(problems(site))
    assert found, "nothing was found"
    assert all(w in found for w in wanted), found
    assert all(p.startswith("viewer/") for p in problems(site)), "a problem must name its file"
    assert command.check(site) == 6


def test_a_rebuild_makes_no_text_outdated(site):
    """New numbers, in the regions cog writes: nothing a translator has to look at."""
    for file, old, new in ((PAGE, "104,33", "98,01"), ("about-the-data.html", "104.33", "98.01"),
                           (PAGE, "1 a 127", "1 a 128"), ("about-the-data.html", "1 to 127", "1 to 128")):
        edit(site, file, old, new)
    assert problems(site) == []


def test_layout_and_order_of_attributes_are_not_differences(site):
    edit(site, "about-the-data.html", "The map holds\n", "The map\n    holds\n")
    edit(site, PAGE, '<a href="index.html" title="Abrir el mapa">', '<a title="Abrir el mapa" href="index.html">')
    edit(site, PAGE, "<strong>", '<strong lang="es">')
    edit(site, "text.en.js", "of these built, and `\n        + '33.8", "of these built, '\n + '33.8".replace("built, '", "built, and `"))
    assert problems(site) == []


def test_better_spanish_needs_no_tool(site):
    """A reviewer edits the Spanish on GitHub, where nothing can be run."""
    edit(site, PAGE, "El mapa tiene", "El mapa contiene")
    edit(site, "text.es.js", "Ganado y perdido", "Lo ganado y lo perdido")
    report = translation.check(site)
    assert report.problems == [] and "2 were edited since they were recorded" in report.summary


@pytest.mark.parametrize("file,english,old,new,spanish,better", [
    ("about-the-data.html", PAGE, "The map holds", "The map now holds", "El mapa tiene", "El mapa tiene ahora"),
    ("text.en.js", "text.es.js", "`under ${", "`less than ${", "menos de ", "por debajo de "),
])
def test_accept_wants_the_spanish_changed_too(site, file, english, old, new, spanish, better):
    """Failure 2 of the issue: the comment follows the English, the Spanish does not."""
    es_file = english
    edit(site, file, old, new)
    text = text_id(site, es_file, spanish.strip())
    before = (site / es_file).read_text()
    done, refused = translation.accept(es_file, [text], viewer=site)
    assert not done and "the English changed and the Spanish did not" in refused[0]
    assert (site / es_file).read_text() == before, "a refusal must write nothing"

    # Said on purpose, for an English typo.
    assert translation.accept(es_file, [text], viewer=site, no_change_needed=True)[0]
    assert problems(site) == []
    # Or translated again.
    (site / es_file).write_text(before)
    edit(site, es_file, spanish, better)
    assert problems(site), "the Spanish changed, but nobody said it is up to date"
    done, refused = translation.accept(es_file, [text], viewer=site)
    assert not refused and "{+" in done[0]
    assert problems(site) == []


def test_a_comment_updated_by_hand_does_not_pass_for_a_translation(site):
    """The hole of a check that only compares the comment with the English."""
    edit(site, "about-the-data.html", "<h1>About the data", "<h1>About our data")
    edit(site, PAGE, ": About the data -->\n<h1>", ": About our data -->\n<h1>")
    (found,) = problems(site)
    assert "«Sobre los datos»: the comment above it was edited by hand" in found
    text = translation._read_pair(site, "about-the-data.html", PAGE)[2]
    (h1,) = (t.id for t in text if t.what == "<h1>")
    assert "the comment was edited by hand" in translation.accept(PAGE, [h1], viewer=site)[1][0]


def test_an_improvement_recorded_later_does_not_pass_for_an_update(site):
    """`accept` without a text records improvements, so that the next change of the
    English finds the Spanish untouched."""
    edit(site, PAGE, "El mapa tiene", "El mapa contiene")
    assert "recorded" in translation.accept(PAGE, [], viewer=site)[0][0]
    edit(site, "about-the-data.html", "The map holds", "The map now holds")
    text = text_id(site, PAGE, "El mapa contiene")
    assert "the Spanish did not" in translation.accept(PAGE, [text], viewer=site)[1][0]


def test_a_new_paragraph_gets_its_comment_from_accept(site):
    edit(site, "about-the-data.html", "<table>", "<p>One more thing.</p>\n<table>")
    edit(site, PAGE, "<table>", "<p>Una cosa más.</p>\n<table>")
    (found,) = problems(site)
    assert "«Una cosa más.»: no English is recorded above it. The English is «One more thing.»" in found
    text = text_id(site, PAGE, "Una cosa")
    assert "say --no-change-needed" in translation.accept(PAGE, [text], viewer=site)[1][0]
    translation.accept(PAGE, [text], viewer=site, no_change_needed=True)
    assert problems(site) == []


def test_numbers_in_another_order_are_allowed_on_purpose(site):
    edit(site, PAGE, "de 1990 a 2015", "hasta 2015 desde 1990")
    text = text_id(site, PAGE, "Creció un")
    translation.accept(PAGE, [text], viewer=site, order=True)
    assert problems(site) == []
    edit(site, PAGE, "desde 1990", "desde 1991")
    assert "only in Spanish: 1991" in problems(site)[0]


def test_accept_refuses_what_is_not_a_translation(site):
    edit(site, PAGE, "<h1>Sobre los datos", "<h1>About the data")
    (h1,) = (t.id for t in translation._read_pair(site, "about-the-data.html", PAGE)[2] if t.what == "<h1>")
    refusals = [translation.accept(PAGE, [h1], viewer=site, no_change_needed=True),
                translation.accept(PAGE, [text_id(site, PAGE, "El mapa")], viewer=site, same=True),
                translation.accept(PAGE, ["999"], viewer=site),
                translation.accept("es/other.html", [], viewer=site)]
    assert [bool(refused) and not done for done, refused in refusals] == [True] * 4


def test_a_started_file_says_nothing_is_translated(site, capsys):
    for name in ("es", "text.es.js"):
        shutil.rmtree(site / name) if name == "es" else (site / name).unlink()
    assert command.main(["--viewer", str(site), "create"]) == 0
    found = problems(site)
    assert sum("NEVER TRANSLATED" in p for p in found) == 18       # all but the cell with a number alone
    assert command.main(["--viewer", str(site), "accept", PAGE]) == 0
    assert "nothing to record" in capsys.readouterr().out and problems(site) == found
    page = (site / PAGE).read_text()
    for spanish in ('<html lang="es">', 'href="https://sensisat.org/es/about-the-data"', 'href="../about.css"',
                    'href="index.html"', "<td>469,5</td>", "20\u202f136"):
        assert spanish in page
    assert '<a href="../" hreflang="en" lang="en">' in (site / "es/index.html").read_text()
    assert '"og:locale" content="es_ES"' in (site / "es/index.html").read_text()
    assert translation.create(site) == [], "a file that exists is never written again"


def test_no_stylesheet_holds_words(tmp_path):
    """`content: "…"` puts text on the page where neither language is checked."""
    for sheet in ("about.css", "style.css"):
        css = re.sub(r"(?s)/\*.*?\*/", "", (ROOT / "viewer" / sheet).read_text())
        assert not re.search(r"""content:[^;}]*["'][^"';}]*[^\W\d_]{2}""", css), sheet


# ---------------------------------------------------------------------------
# Numbers and quantity words, for the figure gate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("english,spanish", [
    ("104.33 km²", "104,33 km²"),
    ("+26–52 %", "+26–52 %"),
    ("1.9–2.4×", "1,9–2,4×"),
    ("32.6 ± 9.6 %", "32,6 ± 9,6 %"),
    ("474,292", "474\u202f292"),
    ("1,234,567.89", "1\u202f234\u202f567,89"),
    ("5,835", "5835"),                                  # four digits take no separator
    ("2026-09-19, 1987–1999", "2026-09-19, 1987–1999"),
    ("sensisat 0.1.0, v1.0, CC BY 4.0", "sensisat 0.1.0, v1.0, CC BY 4.0"),
    ("doi:10.1016/j.rse.2014.02.015 and https://a.org/1.5", "doi:10.1016/j.rse.2014.02.015 and https://a.org/1.5"),
])
def test_one_place_writes_numbers_the_spanish_way(english, spanish):
    assert spanish_notation(english) == spanish
    assert as_english(spanish).replace(",", "") == english.replace(",", ""), "and it reads back the same"


@pytest.mark.parametrize("text,found", [
    ("un 4,7 % más", {"4.7 %"}),
    ("un 4,7&nbsp;% más", {"4.7 %"}),
    ("474 292 o 474\u00a0292 o 474&#8239;292 edificios", {"474,292"}),
    ("32,6 ± 9,6 %", {"32.6 ± 9.6 %"}),
    ("aciertan 98 de cada 100", {"98 times in 100"}),
    ("un cuadrado de 30 metros, a 30 m", {"30 m"}),
    ("los 46 años", {"46 years"}),
    ("la sección 7, de julio de 2016 al 19 de septiembre de 2026", set()),
    ("Reglamento (UE) n.º 1159/2013, licencia v1.0, CC BY 4.0", set()),
    ("en 2015 911 puntos", {"911"}),
    ("un 4.7 % más", {"4..7 %"}),                       # a point is an error, not a synonym
    ("20.136 edificios", {"20..136"}),
    ("<!-- en 00000000 new: grew 41.7 % <b>here</b> --> creció", set()),
    ("<!-- otra nota --> creció un 41,7 %", {"41.7 %"}),
])
def test_the_figure_gate_reads_spanish_numbers(text, found):
    assert figures_in(as_english(text), html=True) == found


@pytest.mark.parametrize("text,ok", [
    ("un tercio de los edificios", False),
    ("un tercio (33,8 %) de los edificios", True),
    ("tres de cada diez", False),
    ("tres de cada diez (31 %)", True),
    ("dos tercios del suelo", False),
    ("la cuarta parte está vacía", False),
    ("tres cuartas partes", False),
    ("creció cinco veces", False),
    ("creció cinco\n  veces", False),
    ("se quintuplicó", False),
    ("un tercio ya estaba en 2015", False),             # a year is not the figure
    ("la mitad de las islas", True),                    # as "half" in English
    ("se cuenta dos veces", True),                      # as "twice"
    ("el doble de edificios, una vez", True),
    ("la tercera fila y el cuarto mapa", True),         # ordinals
    ("las cinco islas principales", True),
    ("no se escribe «un tercio» a secas", True),        # mentioned, not used
])
def test_spanish_quantity_words_carry_their_digits(text, ok):
    assert (quantity_words_without_digits(text, html=False, spanish=True) == []) is ok


@pytest.fixture
def repository(site, monkeypatch) -> Path:
    """The made-up site as the repository the figure gate and sync_docs read."""
    (site / "app.js").write_text("import { T } from './text.js';\n")
    (site / "text.js").write_text("import en from './text.en.js';\nimport es from './text.es.js';\n")
    (site.parent / "README.md").write_text("")
    for name, path in (("ROOT", ""), ("APP_JS", "viewer/app.js"), ("PAGE", "viewer/about-the-data.html"),
                       ("README", "README.md")):
        monkeypatch.setattr(figures, name, (site.parent / path).resolve())
    return site.parent.resolve()


def test_the_figure_gate_finds_the_spanish_by_itself(repository):
    """Its figures are read against the one registry, its exemptions are counted and the
    review's fingerprint holds them. The English in its comments is not read."""
    found = figures.token_level_figures()
    assert found["viewer/es/about-the-data.html"] == {"4.7 %", "20,136", "469.5"} == found["viewer/about-the-data.html"]
    assert found["viewer/es/index.html"] == set()
    assert found["viewer/text.es.js"] == {"33.8 %"} == found["viewer/text.en.js"]
    counts = figures.current_exemptions()
    for name in ("year", "reference", "generated"):
        assert counts[f"viewer/{PAGE}"][name] == counts["viewer/about-the-data.html"][name] > 0

    page = repository / "viewer" / PAGE
    page.write_text(page.read_text().replace("El mapa tiene", "El mapa tiene 41,7 %"))
    assert "41.7 %" in figures.token_level_figures()[f"viewer/{PAGE}"]


def test_the_review_covers_the_spanish(repository, monkeypatch):
    monkeypatch.setattr(figures, "SECTION_SURFACES", [])
    monkeypatch.setattr(figures, "live_values", lambda: [])
    shutil.copy2(ROOT / "viewer" / "facts.generated.js", repository / "viewer")
    before = figures.figure_set()
    assert f"viewer/{PAGE}" in before["tokens"] and len(before["generated"][f"viewer/{PAGE}"]) == 3
    page = (repository / "viewer" / PAGE).read_text()
    base = figures.fingerprint()
    assert figures.fingerprint({f"viewer/{PAGE}": page.replace("El mapa tiene", "El mapa contiene")}) == base
    assert figures.fingerprint({f"viewer/{PAGE}": page.replace("469,5", "469,6")}) != base


def test_generated_figures_are_printed_the_spanish_way(repository, monkeypatch):
    """The same call in both pages, a comma in one of them. Through sync_docs.run, with
    the facts of the real build."""
    page = repository / "viewer" / PAGE
    text = page.read_text()
    page.write_text(text.replace('f.meaning("x", language="es")', "'uno'").replace("104,33", "1,00"))
    for name, value in (("ROOT", repository), ("DOCUMENTS", [f"viewer/{PAGE}"]), ("sync_facts_js", lambda check: 0)):
        monkeypatch.setattr(sync_docs, name, value)
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    assert sync_docs.run(check=True) != 0, "a stale Spanish figure must fail"
    assert sync_docs.run(check=False) == 0 and sync_docs.run(check=True) == 0
    from sensisat.facts import area, km2
    written = spanish_notation(km2(area("buildings-dated")))
    assert "," in written and f"]]]-->\n{written}\n<!--" in page.read_text()


def test_the_map_s_generated_figures_have_a_spanish_form():
    english, spanish = (dict(re.findall(r'(\w+): "([^"]*)"', part)) for part in
                        sync_docs.FACTS_JS.read_text().split("export const FACTS_ES"))
    assert english.keys() == spanish.keys() and "," in spanish["sealed_vs_built"]
    assert spanish == {k: spanish_notation(v) for k, v in english.items()}
