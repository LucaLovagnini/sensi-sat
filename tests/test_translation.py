"""The check that the Spanish still says what the English says (issue #80).

Tried on a made-up site: two small pages and a small file of map texts. It is translated
here, accepted with the tool, and then broken in one place at a time. Every break must be
found, and the message must name the text and what is wrong with it.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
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
<p><a href="es/about-the-data.html" hreflang="es" lang="es">Español</a></p>
<p>It grew by <strong>+4.7 %</strong> from 1990 to 2015, and then the 20,136 oldest
  houses were read on 2026-09-19 (section 7).</p>
<p>The area is given in km² everywhere. Read the note. Less than &lt;5 % is lost in 1998-2015.</p>
<p>The map holds
<!--[[[cog cog.out(km2(area("buildings-dated"))) ]]]-->
104.33
<!--[[[end]]]-->
km² of buildings and
<!--[[[cog cog.out(km2(area("density-current"))) ]]]-->
320.95
<!--[[[end]]]-->
km² of sealed ground. <a href="index.html" title="Maps &amp; more">Back</a>. It is in <code>the_file.tif</code>.</p>
<table><tr><td>GHSL</td><td>469.5</td><td>98 times in 100 ± 1.1</td><td>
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
<meta property="og:locale" content="en_GB"><meta property="og:locale:alternate" content="es_ES">
<style>.wait { display: none }</style></head>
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
  flown: (flights) => `Flown in ${flights.join(', ')}, last in ${flights.at(-1)}.`,
  at: (where) => `Seen in ${where ?? 'here'}.`,
  under: (amount) => `under ${amount}`,
};
"""
PAGE = "es/about-the-data.html"
#: (file, English, Spanish), replaced in the started files below their comments.
SPANISH = [
    (PAGE, "<title>About the data", "<title>Sobre los datos"),
    (PAGE, 'content="What the numbers mean."', 'content="Qué significan los números."'),
    (PAGE, "<h1>About the data", "<h1>Sobre los datos"),
    (PAGE, ">Español</a>", ">English</a>"),
    (PAGE, "<p>It grew by", "<p>Creció un"),
    (PAGE, " from 1990 to 2015, and then the", " de 1990 a 2015, y las"),
    (PAGE, " oldest\n  houses were read on 2026-09-19 (section 7).</p>",
     " casas\n  más antiguas se leyeron el 19 de septiembre de 2026 (sección 7).</p>"),
    (PAGE, "The area is given in km² everywhere. Read the note. Less than &lt;5 % is lost in 1998-2015.",
     "El área se da siempre en km². Lea la nota. Se pierde menos del &lt;5 % en 1998-2015."),
    (PAGE, "<p>The map holds\n", "<p>El mapa tiene\n"),
    (PAGE, "\nkm² of buildings and\n", "\nkm² de edificios y\n"),
    (PAGE, "98 times in 100 ± 1,1", "98 de cada 100 veces ± 1,1"),
    (PAGE, "104.33", "104,33"),                          # what scripts/sync_docs.py does
    (PAGE, "320.95", "320,95"),
    (PAGE, "\nkm² of sealed ground. ", "\nkm² de suelo sellado. "),
    (PAGE, 'title="Maps &amp; more">Back</a>. It is in <code>the_file.tif</code>.</p>',
     'title="Mapas &amp; más">Volver</a>. Está en <code>the_file.tif</code>.</p>'),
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
    ("text.es.js", "Flown in ${flights.join(', ')}, last in", "Vuelos de ${flights.join(', ')}, el último de"),
    ("text.es.js", "Seen in ${where ?? 'here'}", "Visto en ${where ?? 'aquí'}"),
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
    english = {es: en for en, es in translation._counterparts()}[file]
    return next(es.id for _, es in translation._read_pair(viewer, english, file).both if said in es.said)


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
    assert report.summary == "26 texts compared, of 26 in English and 26 in Spanish, in 3 files: 0 problems"


def test_no_spanish_yet_is_said_and_is_not_a_failure(tmp_path, capsys):
    (tmp_path / "index.html").write_text(INDEX)
    assert command.check(tmp_path) == 0
    assert "no Spanish page yet, so there was nothing to check" in capsys.readouterr().out


def test_the_pages_checked_are_the_pages_shipped():
    from publish import VIEWER_FILES
    assert sorted([*translation.PAGES, *translation.ENGLISH_ONLY]) == sorted(
        n for n in VIEWER_FILES if n.endswith(".html"))
    assert all(translation.ENGLISH_ONLY.values()), "say why a page has no Spanish version"


def test_an_english_only_page_has_no_spanish_and_is_linked_in_english(site):
    """A Spanish page links to it one folder up, and a Spanish copy, which nothing would
    compare, is refused."""
    page = next(iter(translation.ENGLISH_ONLY))
    link = translation._Element("a", 1, 0, 0, [("href", page, 0, 0)])
    assert translation._in_spanish(link, "href", page, "about-the-data.html") == f"../{page}"
    assert problems(site) == []
    (site / "es" / page).write_text("<p>Hola</p>")
    assert problems(site) == [f"viewer/es/{page}: the check does not know this file"]


#: One break at a time: (file, old, new, and what the message must hold).
BREAKS = {
    # 1. The English changed and the comment did not.
    "English reworded": ("about-the-data.html", "The map holds", "The map now holds",
                         ["(<p>, line", "«El mapa tiene", "OUTDATED", "The map {+now+}"]),
    "English attribute reworded": ("about-the-data.html", 'title="Maps &amp; more"', 'title="Maps &amp; less"',
                                   ["title of <a>", "OUTDATED", "[-more-] {+less+}"]),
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
    "one attribute left in English": (PAGE, 'title="Mapas &amp; más"', 'title="Maps &amp; more"',
                                      ["title of <a>", "NEVER TRANSLATED"]),
    "one map text left in English": ("text.es.js", "=> `menos de ", "=> `under ", ["text under", "NEVER TRANSLATED"]),
    "half a text left in English": (PAGE, "\nkm² de suelo sellado. ", "\nkm² of the sealed ground. ",
                                    ["still holds English words (of, the)"]),
    "a generated sentence left in English": (PAGE, 'f.meaning("x", language="es")', 'f.meaning("x")',
                                             ["a generated text in English"]),
    "most of a text lost": (PAGE, " casas\n  más antiguas se leyeron el 19 de septiembre de 2026 (sección 7).", "",
                            ["has 6 words and 1 sentences, and the English 14 and 1", "is something missing?"]),
    "a sentence dropped": (PAGE, " Lea la nota.", "", ["2 sentences, and the English 15 and 3", "is something missing?"]),
    "an emphasised phrase dropped": (PAGE, "<strong>+4,7 %</strong>", "+4,7 %<strong></strong>", ["'empty'"]),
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
    "a share in words differs": (PAGE, "<td>98 de cada 100 veces ± 1,1</td>", "<td>97 de cada 100 veces ± 1,1</td>",
                                 ["missing in Spanish: 98 times in 100"]),
    "a word beside a share in words": (PAGE, "<td>98 de cada 100 veces ±", "<td>98 de cada 100 veces, casi, ±",
                                       ["where the English reads timesin±"]),
    "a symbol differs": ("es/index.html", "&#9658;", "&#9668;", ["reads ◄ where the English reads ►"]),
    "a unit beside a generated figure": (PAGE, "\nkm² de edificios", "\nm² de edificios",
                                         ["missing in Spanish: … km²; only in Spanish: … m²"]),
    "a sign before a generated figure": (PAGE, "tiene\n<!--[[[cog", "tiene\n−<!--[[[cog", ["only in Spanish: -… km²"]),
    "a sign and a space before a generated figure": (PAGE, "tiene\n<!--[[[cog", "tiene −\n<!--[[[cog", ["only in Spanish: -… km²"]),
    "a sign and a space before a number": (PAGE, "<td>469,5<", "<td>− 469,5<", ["only in Spanish: -469.5"]),
    "a sign after a colon": (PAGE, "<td>469,5<", "<td>:−469,5<", ["only in Spanish: -469.5"]),
    "a figure typed against a generated one": (PAGE, "\nkm² de edificios", "\nmil km² de edificios", ["the numbers differ"]),
    "a unit beside a value of the map": ("text.es.js", "</b> km² nuevos", "</b> m² nuevos", ["only in Spanish: … m²"]),
    "a unit beside a figure of the map": ("text.es.js", "pct} % de", "pct} ‰ de", ["missing in Spanish: … %"]),
    "a unit with no number": (PAGE, "siempre en km²", "siempre en m²", ["missing in Spanish: km²; only in Spanish: m²"]),
    "above for below": (PAGE, "&lt;5 %", "&gt;5 %", ["missing in Spanish: <5 %; only in Spanish: >5 %"]),
    "a value of the map dropped": ("text.es.js", "de ${flights.join(', ')}", "de varios vuelos",
                                   ["missing in Spanish: ${flights.join('')}"]),
    "a value with a fallback dropped": ("text.es.js", "${where ?? 'aquí'}", "aquí", ["missing in Spanish: ${where ?? ''}"]),
    "a value joined with +": ("text.es.js", "`menos de ${amount}`", "'menos de ' + amount",
                              ["under joins a value to a text with +"]),
    "another end of a list": ("text.es.js", "flights.at(-1)", "flights.at(0)", ["only in Spanish: ${flights.at(0)}"]),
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
    "text outside any text, in English": ("index.html", "<select", "loose <select", ["in the English file", "«loose»"]),
    "an attribute nobody thought of": ("index.html", "<select ", '<select data-tip="Pick one" ',
                                       ["in the English file", "'data-tip'"]),
    "a <meta> nobody thought of": ("index.html", "<title>", '<meta name="abstract" content="A map."><title>',
                                   ["<meta> 'abstract'"]),
    "an inline tag gains an attribute in English": (
        "about-the-data.html", "<strong>+4.7 %", '<strong title="A rate">+4.7 %',
        ["«A rate» has no counterpart", "only 12 texts could be compared, of 13 in English and 12 in Spanish"]),
    "a script inside the page": ("index.html", "</body>", "<script>say('Hello')</script></body>",
                                 ["a script inside the page"]),
    "the text in a field": ("index.html", "<select", '<input value="Search"><select', ["«Search»", "has no counterpart"]),
    "all of a text marked as English": (PAGE, "<h1>Sobre los datos", '<h1><span lang="en">About the data</span>',
                                        ["NEVER TRANSLATED"]),
    "nearly all of a text marked as English": (
        PAGE, "<h1>Sobre los datos", '<h1>Ay <span lang="en">about the data of this map</span>',
        ["nearly all of it is marked as English"]),
    "two comments above a text": (PAGE, "<h1>Sobre", "<!-- en 00000000 new: Old. -->\n<h1>Sobre", ["2 notes above one text"]),
    "a comment inside a text": (PAGE, "<strong>+4,7", "<!-- en 00000000 new: Old. --><strong>+4,7", ["a note inside a text"]),
    "a name decided by hand": (PAGE, ": About the data -->\n<h1>", " same: About the data -->\n<h1>",
                               ["edited by hand"]),
    "a page cut off": (PAGE, "</body>\n</html>\n", "", ["<body> is never closed"]),
    "a comment a browser ends earlier": (PAGE, "<table>", "<!--> Oculto al control -->\n<table>", ["does not end where"]),
    "a comment that ends in another way": (PAGE, "<table>", "<!-- a --!> Oculto -->\n<table>", ["does not end where"]),
    "a comment never closed": (PAGE, "<h1>", "<!-- a\n<h1>", ["does not end where"]),
    "text before the page": (PAGE, "<!doctype html>", "Hola <!doctype html>", ["text outside <html>"]),
    "a style that differs": ("es/index.html", "display: none", "display: block", ["the structure differs"]),
    "a comment above what holds no text": (PAGE, "<table>", "<!-- en 00000000 new: Old. -->\n<table>",
                                           ["a note above <table>, which holds no such text"]),
    "a range of years": (PAGE, "1998-2015", "1998-2019", ["missing in Spanish: 1998–2015; only in Spanish: 1998–2019"]),
    "a comment above nothing": (PAGE, "</body>", "<!-- en 00000000 new: Gone. -->\n</body>", ["a note above no text"]),
    "a tag never closed": (PAGE, "</h1>", "", ["closes <h1>"]),
    "a file nobody checks": ("es/more.html", None, "<p>Más</p>", ["viewer/es/more.html: the check does not know"]),
    "a page missing": ("es/index.html", "", None, ["viewer/es/index.html: missing"]),
    # 6. The entries of the map's file.
    "an entry missing": ("text.es.js", "  under: (amount) => `menos de ${amount}`,\n", "", ["the English text under", "has no counterpart", "of 9 in English and 8"]),
    "an entry too many": ("text.es.js", "  under: (", "  over: 'más de',\n  under: (", ["text over", "has no counterpart in English"]),
    "two comments above an entry": ("text.es.js", "  under: (", "  // en 00000000 new: 'old'\n  under: (",
                                    ["2 notes above one text (under)"]),
    "a helper not used": ("text.es.js", "areaOf('ganado y perdido')", "() => 'ganado y perdido'",
                          ["missing in Spanish: areaOf"]),
    "a second entry of one name": ("text.es.js", "  under: (", "  under: 'más',\n  under: (", ["a second entry under"]),
    "a tag lost in a map text": ("text.es.js", "<b>${lost}</b>", "${lost}", ["the tags inside it differ"]),
    "a tag in a plain text": ("text.es.js", "Ganado y perdido", "Ganado y <b>perdido</b>", ["shown as plain text"]),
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


def test_a_text_left_without_its_counterpart_hides_no_other(site):
    """One attribute added in English made the two lists of texts differ, and then no text
    of the page was compared: the wrong number and the English heading here both passed."""
    edit(site, "about-the-data.html", "<strong>+4.7 %", '<strong title="A rate">+4.7 %')
    edit(site, PAGE, "<td>469,5<", "<td>999,9<")
    edit(site, PAGE, "<h1>Sobre los datos", "<h1>About the data")
    report = translation.check(site)
    found = "\n".join(report.problems)
    assert all(w in found for w in ("«A rate»", "999.9", "NEVER TRANSLATED", "only 12 texts could be compared"))
    assert report.summary.startswith("26 texts compared, of 27 in English and 26 in Spanish")


def test_whatever_leaves_a_text_out_is_a_problem(site, monkeypatch):
    """The count is the last word: here the reader finds a text and gives it no place."""
    real = translation.read_page

    def forgetful(src, page, *, spanish):
        out = real(src, page, spanish=spanish)
        out.places[-1] = out.places[-2]
        out.texts[-1].what = out.texts[-2].what = "<td>" if spanish else "<p>"
        return out
    monkeypatch.setattr(translation, "read_page", forgetful)
    assert any("texts could be compared" in p for p in problems(site))


def test_every_word_of_the_real_pages_is_in_a_text():
    """Counted another way: the words a browser would show, with the tags taken out."""
    for page in translation.PAGES:
        src = (ROOT / "viewer" / page).read_text()
        read = translation.read_page(src, page, spanish=False)
        assert read.problems == []
        shown = translation._REGION.sub(
            lambda m: translation.html.escape("".join(o for _, o in figures.generated_regions(m.group())
                                                      if translation._words(o))), src)
        shown = re.sub(r"(?s)<!--.*?-->|<style.*?</style>|<!doctype[^>]*>", "", shown)
        shown = re.sub(r"</?(\w+)[^>]*>", lambda m: "" if m[1] in translation.INLINE else " ", shown)
        inside = " ".join(t.said for t in read.texts if t.what.startswith("<"))
        words = lambda text: sorted(re.findall(r"[^\W\d_]+", translation.html.unescape(text)))  # noqa: E731
        assert words(shown) == words(inside), page
    texts, wrong = translation.read_js((ROOT / "viewer" / translation.TEXTS_EN).read_text())
    assert wrong == [] and len(texts) > 80


@pytest.mark.parametrize("file,old,new", [
    ("text.es.js", "</b> km² nuevos", "</b>\u00a0km² nuevos"),
    (PAGE, "El mapa tiene", "Desde 2005 ha crecido, y"),                       # with the English below
    (PAGE, "+4,7 %</strong>", "+4,7\n    %</strong>"),                         # a line may end there
    ("about-the-data.html", "+4.7 %</strong>", "+4.7\n    %</strong>"),
    ("es/.DS_Store", None, "left by the Finder"),
])
def test_correct_spanish_is_not_a_problem(site, file, old, new):
    if old is None:
        (site / file).write_text(new)
    else:
        edit(site, file, old, new)
    if "2005" in new:
        edit(site, "about-the-data.html", "The map holds", "Since 2005 it has grown, and")
        translation.accept(PAGE, [text_id(site, PAGE, "ha crecido")], viewer=site)
    assert problems(site) == []


@pytest.mark.parametrize("english,spanish,differs", [
    ("${n > 1 ? '' : number(41.7)}", "${n > 1 ? '' : number(42.0)}", True),
    ("${n > 1 ? number(41.7) : ''}", "${n > 1 ? number(42.0) : ''}", True),
    ("${n > 1 ? 'x' : m > 1 ? 'y' : gained}", "${n > 1 ? 'x' : m > 1 ? 'y' : lost}", True),
    ("${n > 1 ? '' : gained?.km2}", "${n > 1 ? '' : lost?.km2}", True),
    ("${n > 1 ? '' : gained ?? ''}", "${n > 1 ? '' : lost ?? ''}", True),
    ("${n > 1 ? ('s') : ''}", "${n > 1 ? 'es' : ''}", False),               # brackets around a word
    ("${n > 1 ? 's' : ''}", "${n === 1 ? '' : 'es'}", False),               # a plural chooses between words
    ("${n > 1 ? 's' : m?.n ? 'x' : ''}", "${n > 1 ? 'es' : ''}", False),
])
def test_a_choice_is_compared_when_one_side_is_a_value(site, english, spanish, differs):
    """A choice between words is translated freely. A number on one side is what a visitor reads."""
    edit(site, "text.en.js", "`under ${amount}`", f"`under ${{amount}} ${{unit}}{english}`")
    edit(site, "text.es.js", "`menos de ${amount}`", f"`menos de ${{amount}} ${{unit}}{spanish}`")
    translation.accept("text.es.js", ["under"], viewer=site)
    assert bool([p for p in problems(site) if "only in Spanish: ${" in p]) == differs, problems(site)
    assert differs or problems(site) == []


def test_a_hidden_page_is_not_passed_over(site):
    """publish.py ships every .html file of the folder, so the check must see it as well."""
    (site / "es" / ".draft.html").write_text("<p>Sin revisar</p>")
    assert problems(site) == ["viewer/es/.draft.html: the check does not know this file"]


def test_the_hook_sees_a_deleted_file_of_the_map(tmp_path):
    """The shell leaves a deleted file out of `viewer/*.js`, so git has to expand it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = lambda *cmd: subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True, input="")  # noqa: E731
    (tmp_path / "viewer").mkdir()
    for name in ("app.js", "text.es.js"):
        (tmp_path / "viewer" / name).write_text("1;\n")
    for cmd in ("init -q", "add .", "-c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -qm t"):
        assert run("git", *cmd.split()).returncode == 0
    (tmp_path / "viewer" / "text.es.js").unlink()
    hook = run("sh", str(ROOT / ".githooks" / "pre-push"))
    assert hook.returncode == 1 and "viewer/text.es.js" in hook.stderr


@pytest.mark.parametrize("pushed, judged", [
    ("HEAD", True), ("plain", True), ("message", True), ("message-on-message", True),
    ("HEAD~1", False), ("old-message", False), ("one-file", False)])
def test_the_hook_judges_the_commit_under_a_tag(tmp_path, pushed, judged):
    """A tag with a message has a number of its own, and was refused on the checked-out commit too.
    The hook stops here at a file that is not committed: the check after the one of the commit."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(*cmd, given=None):
        who = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false")
        done = subprocess.run(["git", *who, *cmd], cwd=tmp_path, env=env, capture_output=True, text=True, input=given)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()
    git("init", "-q")
    for text in ("1;\n", "2;\n"):
        (tmp_path / "README.md").write_text(text)
        git("add", ".")
        git("commit", "-qm", "t")
    git("tag", "plain")
    git("tag", "-a", "message", "-m", "t")
    git("tag", "-a", "message-on-message", "-m", "t", "message")
    git("tag", "-a", "old-message", "-m", "t", "HEAD~1")
    git("tag", "-a", "one-file", "-m", "t", "HEAD:README.md")
    (tmp_path / "README.md").write_text("3;\n")
    line = f"refs/tags/x {git('rev-parse', pushed)} refs/tags/x {'0' * 40}\n"
    hook = subprocess.run(["sh", str(ROOT / ".githooks" / "pre-push")], cwd=tmp_path, env=env,
                          capture_output=True, text=True, input=line)
    assert hook.returncode == 1
    assert ("not the checked-out commit" in hook.stderr) != judged
    assert ("differ from the commit being pushed" in hook.stderr) == judged


def test_english_quoted_in_spanish_goes_in_a_span(site):
    """What the message asks for must be accepted, on a page and in the map's texts."""
    edit(site, PAGE, "Lea la nota.", "Lea la nota (“The size of cities”).")
    edit(site, "text.es.js", "Superficie de ${subject}", "Superficie (the area) de ${subject}")
    assert [("still holds English words" in p, '<span lang="en">' in p) for p in problems(site)] == [(True, True)] * 2
    edit(site, PAGE, "“The size of cities”", '<span lang="en">“The size of cities”</span>')
    edit(site, "text.es.js", "(the area)", '(<span lang="en">the area</span>)')
    assert problems(site) == []


@pytest.mark.parametrize("file,cut", [("text.es.js", "layers"), ("text.es.js", "title:"), ("text.es.js", "title: 'Ga"),
                                      ("text.es.js", "under"), (PAGE, "<h1>"), (PAGE, "<stro"), ("text.en.js", "layers")])
def test_a_file_cut_off_is_a_message_not_a_crash(site, file, cut):
    text = (site / file).read_text()
    (site / file).write_text(text[:text.rindex(cut) + len(cut)])
    spanish = file if "es" in file.replace("text.en", "") and file != "text.en.js" else "text.es.js"
    assert any(p.startswith(f"viewer/{spanish} or its English: line ") for p in problems(site)), problems(site)
    done, refused = translation.accept(spanish, ["1"], viewer=site)
    assert not done and "line " in refused[0]


def test_a_missing_english_file_is_a_message(site):
    (site / "about-the-data.html").unlink()
    assert "cannot be read" in problems(site)[0]
    assert "cannot be read" in translation.accept(PAGE, [], viewer=site)[1][0]


def test_a_rebuild_makes_no_text_outdated(site):
    """New numbers, in the regions cog writes: nothing a translator has to look at."""
    for file, old, new in ((PAGE, "104,33", "98,01"), ("about-the-data.html", "104.33", "98.01"),
                           (PAGE, "1 a 127", "1 a 128"), ("about-the-data.html", "1 to 127", "1 to 128")):
        edit(site, file, old, new)
    assert problems(site) == []


def test_layout_and_order_of_attributes_are_not_differences(site):
    edit(site, "about-the-data.html", "The map holds\n", "The map\n    holds\n")
    edit(site, PAGE, '<a href="index.html" title="Mapas &amp; más">', '<a title="Mapas &amp; más" href="index.html">')
    edit(site, PAGE, "<strong>", '<strong lang="es">')
    edit(site, "text.en.js", "of these built, and `\n        + '33.8", "of these built, '\n + '33.8".replace("built, '", "built, and `"))
    assert problems(site) == []


def test_better_spanish_needs_no_tool(site):
    """A reviewer edits the Spanish on GitHub, where nothing can be run."""
    edit(site, PAGE, "El mapa tiene", "El mapa contiene")
    edit(site, "text.es.js", "Ganado y perdido", "Lo ganado y lo perdido")
    report = translation.check(site)
    assert report.problems == [] and "2 edited since they were recorded" in report.summary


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
    edit(site, es_file, *{PAGE: ("<h1>Sobre", "<h1>Acerca de"), "text.es.js": ("Ganado y", "Lo ganado y lo")}[es_file])
    before = (site / es_file).read_text()       # with another text that could be recorded
    assert translation.accept(es_file, [text], viewer=site)[1]
    assert (site / es_file).read_text() == before, "a refusal must write nothing"

    # Said on purpose, for an English typo.
    assert translation.accept(es_file, [text], viewer=site, no_change_needed=True)[0]
    assert problems(site) == []
    # Or translated again.
    (site / es_file).write_text(before)
    edit(site, es_file, spanish, better)
    assert problems(site), "the Spanish changed, but nobody said it is up to date"
    done, refused = translation.accept(es_file, [text], viewer=site)
    assert not refused and any("{+" in d for d in done)
    assert problems(site) == []


def test_a_comment_updated_by_hand_does_not_pass_for_a_translation(site):
    """The hole of a check that only compares the comment with the English."""
    edit(site, "about-the-data.html", "<h1>About the data", "<h1>About our data")
    edit(site, PAGE, ": About the data -->\n<h1>", ": About our data -->\n<h1>")
    (found,) = problems(site)
    assert "«Sobre los datos»: the comment above it was edited by hand" in found
    (h1,) = (t.id for _, t in translation._read_pair(site, "about-the-data.html", PAGE).both if t.what == "<h1>")
    assert "the comment was edited by hand" in translation.accept(PAGE, [h1], viewer=site)[1][0]


def test_an_improvement_recorded_later_does_not_pass_for_an_update(site):
    """`accept` without a text records improvements, so that the next change of the
    English finds the Spanish untouched."""
    edit(site, PAGE, "El mapa tiene", "El mapa contiene")
    assert "recorded" in translation.accept(PAGE, [], viewer=site)[0][0]
    edit(site, "about-the-data.html", "The map holds", "The map now holds")
    text = text_id(site, PAGE, "El mapa contiene")
    assert "the Spanish did not" in translation.accept(PAGE, [text], viewer=site)[1][0]


def test_accept_without_a_text_never_clears_an_outdated_one(site):
    edit(site, "about-the-data.html", "The map holds", "The map now holds")
    edit(site, PAGE, "El mapa tiene", "El mapa contiene")
    before = problems(site)
    assert translation.accept(PAGE, [], viewer=site) == ([], [])
    assert problems(site) == before and "OUTDATED" in before[0]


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
    # Kept when the text is accepted again, and gone once the order is the English one.
    assert "order: It grew" in (site / PAGE).read_text()
    edit(site, PAGE, "Creció un", "Aumentó un")
    translation.accept(PAGE, [text], viewer=site)
    assert problems(site) == []
    edit(site, PAGE, "desde 1990", "desde 1991")
    assert "only in Spanish: 1991" in problems(site)[0]
    edit(site, PAGE, "hasta 2015 desde 1991", "de 1990 a 2015")
    translation.accept(PAGE, [text], viewer=site)
    assert problems(site) == [] and "order: It grew" not in (site / PAGE).read_text()


JOINED = [
    ("Do not add the two together. They overlap.", "No sume las dos: se solapan."),
    ("We don’t know. That isn’t a mistake. It’s the data.", "No lo sabemos; no es un error: son los datos."),
    ("Zoom in. Scroll to see more.", "Acérquese y desplácese para ver más."),
    ("None of them is wrong. Each is a stricter idea of what counts as built, and they sit in a consistent order.",
     "Ninguno está mal, porque cada uno es una idea más estricta de lo que se considera construido, y siguen un orden."),
]


@pytest.mark.parametrize("english,spanish", JOINED)
def test_a_good_translation_may_join_sentences(english, spanish):
    en, es = (translation.Text("1", "<p>", 1, 0, s, s, s) for s in (english, spanish))
    assert translation._too_short(en, es) == ""


@pytest.mark.parametrize("words,sentences,asked", [
    (18, 1, False), (17, 1, True), (17, 2, False),      # nine words for ten, and a sentence fewer
    (10, 2, False), (9, 2, True),                       # half as long, whatever the sentences
])
def test_where_a_text_is_short_enough_to_ask(words, sentences, asked):
    en, es = (translation.Text("1", "<p>", 1, 0, s, s, s) for s in (
        "Uno " * 10 + "fin. " + "Uno " * 8 + "fin.", "Uno " * (words - sentences) + "fin. Fin." * (sentences - 1) + "fin." * (2 - sentences)))
    assert (len(translation._words(en.said)), len(translation._words(es.said))) == (20, words)
    assert bool(translation._too_short(en, es)) is asked


def test_a_shorter_text_is_allowed_on_purpose_until_the_english_changes(site):
    edit(site, PAGE, " Lea la nota.", "")
    assert "If nothing is, `accept` it with --short" in problems(site)[0]
    text = text_id(site, PAGE, "El área")
    assert command.main(["--viewer", str(site), "accept", PAGE, text, "--short"]) == 0
    assert problems(site) == [] and " short: The area" in (site / PAGE).read_text()
    edit(site, PAGE, "El área se da", "El área va")
    translation.accept(PAGE, [text], viewer=site)
    assert problems(site) == []
    edit(site, "about-the-data.html", "Read the note.", "Read the note. Quote it.")
    edit(site, PAGE, "El área va", "El área figura")
    translation.accept(PAGE, [text], viewer=site)
    assert "is something missing?" in problems(site)[0]


def test_only_the_link_to_the_page_itself_is_the_language_link(site):
    """A document in Spanish, linked with an hreflang, was asked to lead to the English page."""
    link = '<a href="https://a.org/doc.pdf" hreflang="es" lang="es">'
    edit(site, "about-the-data.html", '<code>the_file.tif</code>', f'<code>the_file.tif</code>, {link}Doc</a>')
    edit(site, PAGE, '<code>the_file.tif</code>', f'<code>the_file.tif</code>, {link}Documento</a>')
    translation.accept(PAGE, [text_id(site, PAGE, "El mapa")], viewer=site)
    assert problems(site) == []


def test_accept_refuses_what_is_not_a_translation(site):
    edit(site, PAGE, "<h1>Sobre los datos", "<h1>About the data")
    (h1,) = (t.id for _, t in translation._read_pair(site, "about-the-data.html", PAGE).both if t.what == "<h1>")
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
    assert sum("NEVER TRANSLATED" in p for p in found) == 22       # all but the cell with a number alone
    assert command.main(["--viewer", str(site), "accept", PAGE]) == 0
    assert "nothing to record" in capsys.readouterr().out and problems(site) == found
    page = (site / PAGE).read_text()
    for spanish in ('<html lang="es">', 'href="https://sensisat.org/es/about-the-data"', 'href="../about.css"',
                    'href="index.html"', "<td>469,5</td>", "20\u202f136"):
        assert spanish in page
    assert '<a href="../" hreflang="en" lang="en">' in (site / "es/index.html").read_text()
    assert '<a href="../about-the-data.html" hreflang="en" lang="en">' in page
    assert '"og:locale" content="es_ES"><meta property="og:locale:alternate" content="en_GB"' in (
        site / "es/index.html").read_text()
    edit(site, "es/index.html", "<title>Map", "<title>Mapa")
    assert any("«Mapa»: translated and not recorded yet" in p for p in problems(site))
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
    ("+26–52 %", "+26-52 %"),
    ("1.9–2.4×", "1,9-2,4×"),
    ("32.6 ± 9.6 %", "32,6 ± 9,6 %"),
    ("474,292", "474\u202f292"),
    ("1,234,567.89", "1\u202f234\u202f567,89"),
    ("5,835", "5835"),                                  # four digits take no separator
    ("2026-09-19, 1987–1999", "2026-09-19, 1987-1999"),
    ("sensisat 0.1.0, v1.0, CC BY 4.0", "sensisat 0.1.0, v1.0, CC BY 4.0"),
    ("10.1016/j.rse.2014.02.015", "10.1016/j.rse.2014.02.015"),
    ("doi:10.1016/j.rse.2014.02.015 and https://a.org/1.5", "doi:10.1016/j.rse.2014.02.015 and https://a.org/1.5"),
])
def test_one_place_writes_numbers_the_spanish_way(english, spanish):
    assert spanish_notation(english) == spanish
    assert as_english(spanish).replace(",", "") == english.replace(",", ""), "and it reads back the same"


@pytest.mark.parametrize("text,found", [
    ("un 4,7 % más", {"4.7 %"}),
    ("un 4,7&nbsp;% más", {"4.7 %"}),
    ("un 26-52 %, de 1,9-2,4×, en 2016-07 y el 2026-09-19", {"26–52 %", "1.9–2.4×"}),   # ranges, not dates
    ("Reglamento Delegado (UE) n.º 1159/2013", set()),
    ("474 292 o 474\u00a0292 o 474&#8239;292 edificios", {"474,292"}),
    ("32,6 ± 9,6 %", {"32.6 ± 9.6 %"}),
    ("aciertan 98 de cada 100", {"98 times in 100"}),
    ("98 de cada 100 veces", {"98 times in 100"}),
    ("unas 4,7 veces, y 1,9-2,4 veces", {"4.7×", "1.9–2.4×"}),
    ('la <a href="#table-2">tabla 2</a> y la <a href="#figure-1">figura 1</a>', set()),
    ('la <a href="#table-2">tabla 3</a>', {"3"}),       # a link to another table is no citation
    ("un cuadrado de 30 metros, a 30 m", {"30 m"}),
    ("los 46 años", {"46 years"}),
    ("la sección 7, de julio de 2016 al 19 de septiembre de 2026", set()),
    ("Reglamento (UE) n.º 1159/2013, licencia v1.0, CC BY 4.0", set()),
    ("en 2015 911 puntos", {"911"}),
    ("desde 2005 ha fotografiado", set()),              # the verb
    ("desde 2015, ha crecido; desde 2015, ha de crecer", set()),
    ("el píxel 98 ha cambiado, y el 98, ha dicho", {"98", "98,"}),      # after no year
    ("se quemaron 98 ha, 98 ha en total", {"98 ha"}),
    ("en 2005 ha ya cambiado", set()),
    ("12 ha de cultivos, 30 ha", {"12 ha", "30 ha"}),   # hectares
    ("son 2015 ha de cultivos", {"2015 ha"}),
    ("creció en 1998-2019, no en 1998-2015", set()),    # ranges, not dates
    ("un 4,7\n    % más", {"4.7 %"}),
    ("el 1.º de septiembre de 2026", set()),
    ("un 4.7 % más", {"4..7 %"}),                       # a point is an error, not a synonym
    ("20.136 edificios", {"20..136"}),
    ("<!-- en 00000000 new: grew 41.7 % <b>here</b> --> creció", set()),
    ("<!-- otra nota --> creció un 41,7 %", {"41.7 %"}),
    ("un &#52;1,7 % y &#60;b 5 % c", {"41.7 %", "5 %"}),     # an entity is read, and opens no tag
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
    ("desde 2005 ha perdido un tercio", False),         # nor is a year with a verb
    ("perdió un tercio, 12 ha", True),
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
    (site / "how-it-works.html").write_text("")            # in figures.PAGES, English only
    for name, path in (("ROOT", ""), ("APP_JS", "viewer/app.js"), ("PAGE", "viewer/about-the-data.html"),
                       ("README", "README.md")):
        monkeypatch.setattr(figures, name, (site.parent / path).resolve())
    return site.parent.resolve()


def test_the_figure_gate_finds_the_spanish_by_itself(repository, monkeypatch):
    """Its figures are read against the one registry, its exemptions are counted and the
    review's fingerprint holds them. The English in its comments is not read."""
    found = figures.token_level_figures()
    assert found["viewer/es/about-the-data.html"] == {"4.7 %", "20,136", "469.5", "5 %", "98 times in 100", "1.1"} == found["viewer/about-the-data.html"]
    assert found["viewer/es/index.html"] == set()
    assert found["viewer/text.es.js"] == {"33.8 %"} == found["viewer/text.en.js"]
    counts = figures.current_exemptions()
    for name in ("year", "reference", "generated"):
        assert counts[f"viewer/{PAGE}"][name] == counts["viewer/about-the-data.html"][name] > 0

    page = repository / "viewer" / PAGE
    page.write_text(page.read_text().replace("El mapa tiene", "El mapa tiene 41,7 %, 5835 casas,"))
    texts = repository / "viewer" / "text.es.js"
    texts.write_text(texts.read_text().replace("Ganado y", "5835 y"))
    found = figures.token_level_figures()                # "5,835", as the registry spells it
    assert {"41.7 %", "5,835"} <= found[f"viewer/{PAGE}"] and "5,835" in found["viewer/text.es.js"]

    monkeypatch.setattr(figures, "PROSE_SURFACES", [f"viewer/{PAGE}"])
    monkeypatch.setattr(figures, "live_values", lambda: [("area(x)", 41.7, "pct")])
    assert figures.hand_typed_live_figures() == {(f"viewer/{PAGE}", "41.7 %"): ["area(x)"]}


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

    # What a fact prints is shown as the Spanish reader sees it: "2,1" for "2.1" today.
    def ratio(rel: str) -> str:
        js = (repository / rel).read_text().replace("FACTS.greenhouse_flagged_pct", "FACTS.sealed_vs_built")
        [[fact, value]] = figures.fact_bindings(rel, {rel: js})["layers.loss-events.note"]
        assert fact == "FACTS.sealed_vs_built"
        return value
    assert "." in ratio("viewer/text.en.js")
    assert ratio("viewer/text.es.js") == ratio("viewer/text.en.js").replace(".", ",")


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
    # One page stale is a failure, whichever of the two it is.
    english = repository / "viewer/about-the-data.html"
    english.write_text(english.read_text().replace('f.meaning("x")', "'one'").replace("104.33", "1.00"))
    monkeypatch.setattr(sync_docs, "DOCUMENTS", ["viewer/about-the-data.html", f"viewer/{PAGE}"])
    assert sync_docs.run(check=True) != 0
    written = spanish_notation(km2(area("buildings-dated")))
    assert "," in written and f"]]]-->\n{written}\n<!--" in page.read_text()


def test_a_generated_sentence_in_spanish_is_printed_as_written():
    """Its fact writes the numbers: 0,017 read as an English number came out as 0017."""
    assert translation.spanish_output("un 0,017 % al año, y 1,234 más") == "un 0,017 % al año, y 1,234 más"
    assert translation.spanish_output("104.33 km²") == "104,33 km²"
    assert spanish_notation("0,017 %") == "0,017 %"


def test_the_map_s_generated_figures_have_a_spanish_form():
    english, spanish = (dict(re.findall(r'(\w+): "([^"]*)"', part)) for part in
                        sync_docs.FACTS_JS.read_text().split("export const FACTS_ES"))
    assert english.keys() == spanish.keys() and "," in spanish["sealed_vs_built"]
    assert spanish == {k: spanish_notation(v) for k, v in english.items()}


def test_sync_docs_finds_the_spanish_pages_by_itself(repository):
    import runpy
    documents = runpy.run_path(str(ROOT / "scripts" / "sync_docs.py"))["DOCUMENTS"]
    assert [d for d in documents if "/es/" in d] == ["viewer/es/about-the-data.html", "viewer/es/index.html"]
