"""Where every published number comes from — the extractor behind the figure gate.

Numbers reach readers through three kinds of surface, and every one is a copy of
something the pipeline computed: prose (the pages in `PAGES`, `README.md`,
`docs/*.md`, `CLAUDE.md`), the viewer's strings (`viewer/text.en.js`, and every other
module of the map), and the STAC descriptions. A copy goes stale in silence, so every
figure a reader can see must be one of three things:

  * GENERATED from one key store, `sensisat/facts.py` — by cog into HTML comments, by
    `scripts/sync_docs.py` into `viewer/facts.generated.js`, by `catalog._fill` into
    STAC descriptions at write time;
  * DECLARED — historical measurements frozen on purpose, in `sensisat/provenance.py`
    (token by token, for the public page, the viewer and the README) or per section
    (`<!-- figures: … @ date -->` under the heading, for docs/ and CLAUDE.md);
  * EXCEPTED by a narrow, positional rule: a year, a date, a Markdown list marker, a
    cross-reference ("section 7", "decision 4"), or structure a reader never reads
    as a number (a DOI, a URL, a CSS colour, a licence version, an HTML comment).

Anything else fails the build, naming the token and the file. Fail-closed on
purpose: an earlier version let a regex decide what counted as a figure and it
silently exempted the whole ladder-of-definitions table, twice.

This module is the one definition of all that. `tests/test_documented_numbers.py`
turns it into tests (and holds the fixtures that keep the exceptions honest);
`scripts/sync_docs.py` runs those tests for `build.py` (`figure_gate`) and, with all the
others, for `publish.py` (`whole_suite`);
`scripts/review_figures.py` lists what a human must still judge and fingerprints
the set of figures for the attestation the pre-push hook checks.
"""

from __future__ import annotations

import hashlib
import html as html_entities
import json
import re
from pathlib import Path

from .config import ROOT

# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

#: A cog region in ANY comment syntax: the markers are the same, only the comment
#: characters around them differ. What sits between them was generated.
COG_REGION = re.compile(r"\[\[\[cog.*?\[\[\[end\]\]\]", re.S)

_UNIT = r"(?:km²|km2|m²|MiB|GiB|%|×|ha\b|cm\b|m\b|-?metres?\b|years?\b)"
_NUM = r"\d[\d.,]*"
_DATE = r"(?:18|19|20)\d\d-\d\d(?!\d)(?:-\d\d)?"        # not "1998-2015", a range

#: Every run of digits a reader could read as a number — as the reader reads it.
#: Composite claims are ONE token, tried first: "98 times in 100", "463 ± 83 km²",
#: "26–52 %". Splitting them into bare integers would leave the registry keyed by
#: "7" and "26", which match anything. The negative lookbehind stops identifiers
#: being read as numbers: M3, km2, EPSG4326 are names, not figures.
TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    rf"{_DATE}"                                                        # a date, exempted below
    rf"|\d{{1,3}} (?:to \d{{1,3}} )?times in \d{{1,3}}"          # accuracy in words
    rf"|{_NUM}\s?±\s?{_NUM}(?:\s?{_UNIT})?"                        # value ± interval
    rf"|{_NUM}\s?[–-]\s?{_NUM}(?:\s?{_UNIT})?"                     # a range
    rf"|{_NUM}(?:\s?{_UNIT})?"                                        # a plain figure
    r")")

#: Exceptions — every one defined by WHERE the token sits or what it plainly is,
#: never by a shape a real figure could share. `^\d{1,2}\.$` once exempted the `12.`
#: in "reached 12."; `^\d{1,3}$` would exempt a bare `377` in a table.
YEAR = re.compile(r"^(?:18|19|20)\d\d(?:-\d\d(?:-\d\d)?|\s?[–-]\s?(?:18|19|20)\d\d)?[.,]?$")
LIST_MARKER_AT_LINE_START = re.compile(r"(?:^|\n)\s{0,3}(?:#{1,6}\s+)?(\d{1,2}\.)(?=\s)")
#: A number that names something rather than measuring it: a cross-reference, an
#: epoch index, a coordinate system, a hash length. Matched with its context so the
#: same digits elsewhere are still a figure.
REFERENCE = re.compile(
    r"(?:[Ss]ection|§|[Ee]poch|EPSG:?|SHA-|analysis[ _]|[Dd]ecisions?\s?(?:M\d\.)?|[Gg]uardrail G)\s?\d+\.?")
#: The number of a table or a picture of the page: a link to that same table or picture,
#: or the start of its caption. The place decides, not what follows the number, so an
#: amount after the word ("Table 12 %", "Table 12–15 %") is always still a figure, and a
#: citation that is not a link fails the gate.
CITATION = re.compile(
    r'<a href="#table-(\d{1,2})">Table\s+\1</a>|<a href="#figure-(\d{1,2})">Figure\s+\2</a>'
    r"|<(?:fig)?caption\b[^>]*>(?:Table|Figure)\s+\d{1,2}\.(?=\s)")
#: Structure a reader never sees as a number: identifiers, DOIs, URLs, HTML
#: entities, footnote superscripts, CSS colour tuples and angles, and code inside a
#: template literal's `${…}`. Removed before tokenising.
STRUCTURE = {
    "doi": re.compile(r"doi:\S+"), "url": re.compile(r"https?://\S+"),
    "entity": re.compile(r"&#\d+;"), "css": re.compile(r"rgba?\([^)]*\)|\d+deg\b"),
    "interpolation": re.compile(r"\$\{[^}]*\}"), "licence": re.compile(r"CC BY(?:-SA)? \d\.\d"),
    "issue": re.compile(r"#\d+\b"),
    "regulation": re.compile(r"Regulation \(EU\) (?:No )?\d+/\d{4}|Directive \d{4}/\d+/E[CU]"),
    "version": re.compile(r"\bv\d+(?:\.\d+)+\b"),
    # a comment is invisible to the reader, so nothing in it is a claim — this is
    # also what makes the section declarations below cost nothing
    "comment": re.compile(r"<!--.*?-->", re.S),
}
SUPERSCRIPT = re.compile(r"<sup>.*?</sup>", re.S)
#: How many tokens each exception exempts, per surface. A pattern that starts
#: matching more than it did is the fail-open failure this whole test guards
#: against, so the counts are pinned and change only by editing the fixture.
EXEMPTIONS_BASELINE = ROOT / "tests" / "fixtures" / "figure_exemptions.json"


def strip_generated(text: str) -> str:
    return COG_REGION.sub("", text)


def _prose(text: str, *, html: bool) -> str:
    body = strip_generated(text)
    if html:
        body = CITATION.sub(" ", SUPERSCRIPT.sub("", body))
        # Tags become newlines, not spaces, so a heading's "1." begins a line for
        # the list-marker rule — and so `</td>` never sits beside a cell's number.
        body = re.sub(r"<[^>]+>", "\n", body)
    for rx in STRUCTURE.values():
        body = rx.sub(" ", body)
    body = REFERENCE.sub(" ", body)
    return body


def exemption_counts(text: str, *, html: bool) -> dict[str, int]:
    """What each exception removed, counting only matches that carried a digit."""
    digits = lambda ms: sum(1 for m in ms if re.search(r"\d", m.group()))  # noqa: E731
    body = strip_generated(text)
    counts = {"generated": len(COG_REGION.findall(text))}
    if html:
        counts["superscript"] = digits(SUPERSCRIPT.finditer(body))
        body = SUPERSCRIPT.sub("", body)
        counts["citation"] = len(CITATION.findall(body))
        body = CITATION.sub(" ", body)
        body = re.sub(r"<[^>]+>", "\n", body)
    for name, rx in STRUCTURE.items():
        counts[name] = digits(rx.finditer(body))
        body = rx.sub(" ", body)
    counts["reference"] = len(REFERENCE.findall(body))
    body = REFERENCE.sub(" ", body)
    exempt_at = set() if html else {m.start(1) for m in LIST_MARKER_AT_LINE_START.finditer(body)}
    counts["year"] = sum(1 for m in TOKEN.finditer(body) if YEAR.match(normalise(m.group())))
    counts["list_marker"] = sum(1 for m in TOKEN.finditer(body) if m.start() in exempt_at)
    return counts


def figures_in(text: str, *, html: bool) -> set[str]:
    """Tokens a reader sees that are NOT generated and NOT excepted."""
    body = _prose(text, html=html)
    # HTML has no list markers in its source: <ol> numbers itself and the page's
    # section numbers are CSS counters (about.css). So the exception is Markdown-only.
    exempt_at = set() if html else {m.start(1) for m in LIST_MARKER_AT_LINE_START.finditer(body)}
    out = set()
    for m in TOKEN.finditer(body):
        tok = normalise(m.group())
        if not re.search(r"\d", tok) or YEAR.match(tok) or m.start() in exempt_at:
            continue
        out.add(tok)
    return out


def normalise(token: str) -> str:
    """One spelling per figure: "30 metres", "30-metre" and "30 m" are the same
    claim, and the registry should say so once."""
    tok = re.sub(r"\s+", " ", token.strip())
    return re.sub(r"\s?-?metres?$", " m", tok)


# ---------------------------------------------------------------------------
# Spanish: the same figures, written another way
# ---------------------------------------------------------------------------
#
# Spanish writes 4,7 where English writes 4.7, and 474 292 where English writes 474,292.
# Everything above and below reads the English way. So a Spanish text is first rewritten
# the English way (`as_english`) and then read by the same rules, against the same
# registry: there is no second set of either.

#: What separates thousands: a narrow space that does not break across lines, as in
#: viewer/number.js. The RAE asks for a space and rejects the point.
THOUSANDS = "\u202f"
#: Digits that are not amounts and keep their point in every language, and what a number
#: must not be changed inside of: generated regions, tags, code.
_KEPT = re.compile(
    rf"((?:<!--\s*)?{COG_REGION.pattern}|<[^>]+>|\$\{{[^}}]*\}}|(?:doi:|https?://|\b10\.\d{{4,}}/)[^\s<]+"
    rf"|{STRUCTURE['licence'].pattern}|{STRUCTURE['version'].pattern}"
    r"|(?<![\w.,-])\d{4}-\d{2}-\d{2}-(?:[2-9]|[1-9]\d+)(?![\w-])"                    # a second data version of one day
    r"|(?<![\w.,])\d{1,2}(?:\.\d{1,2}){2}(?![\w.,]*\d))", re.S)          # 0.1.0
_COMMENT = re.compile(r"<!--(?!\s*\[\[\[).*?-->", re.S)      # any but the markers of a cog region
_CHARACTER = re.compile(r"&(?:nbsp|thinsp|#\d+|#x[0-9a-fA-F]+);|\\u[0-9a-fA-F]{4}")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")
_DATE_IN_WORDS = re.compile(rf"\b(?:(\d{{1,2}})(?:\.?º)?\s+de\s+)?({'|'.join(MONTHS)})\s+del?\s+(\d{{4}})\b", re.I)
#: The Spanish words that the rules above know in English.
_WORDS_AROUND_NUMBERS = [(re.compile(rx), en) for rx, en in (
    (r"\bReglamento(?: Delegado)? \(UE\)(?: n\.?\s?[º°o]\.?)?", "Regulation (EU)"),
    (r"\bDirectiva (\d{4}/\d+)/(?:CE|UE)\b", r"Directive \1/EU"),
    (r"\b(?:[Ss]ección|[Aa]partado)(?=\s\d)", "section"),
    (r"\b[Tt]abla(?=\s\d)", "Table"), (r"\b[Ff]igura(?=\s\d)", "Figure"),
    (r"\b[Éé]poca(?=\s\d)", "epoch"),
    (r"\b[Dd]ecisión(?=\s\d)", "decision"),
    (r"\b[Aa]nálisis(?=\s\d)", "analysis"),
    (r"(\d{1,3})\s+a\s+(\d{1,3})\s+de\s+cada\s+(?=\d)", r"\1 to \2 times in "),
    (r"(\d{1,3})\s+(?:veces\s+)?de\s+cada\s+(\d+)(?:\s+veces\b)?", r"\1 times in \2"),
    (r"(?<=\d)\s+veces\b", "×"),                       # "2,1 veces", after "98 de cada 100 veces"
    (r"(?<=\d)[\s-]?metros?\b", " metres"),
    (r"(?<=\d)\s?años?\b", " years"),
    # "Desde 2005 ha fotografiado", the verb, against "12 ha", hectares: a year with any
    # word after it but those that follow an area, or a participle, which has no plural. After
    # a comma it is always the verb: no unit stands there.
    (r"(?<=\d)(,\s+ha)\b", r"\1s"),
    (r"\b((?:18|19|20)\d\d\s+ha)(?=\s+(?!(?:de|del|en|y|o|a|que|por|con)\b)[^\W\d_])", r"\1s"),
    (r"(?<=\d)(\s+ha)(?=\s+\w*(?:ado|ido|ído|to|cho|so)\b)", r"\1s"),
)]


def _outside_kept(text: str, change) -> str:
    return "".join(part if i % 2 else change(part) for i, part in enumerate(_KEPT.split(text)))


def spanish_notation(text: str) -> str:
    """English text or figure -> the same with its numbers written the Spanish way.

    The one place that decides it, for the generated figures of a Spanish page
    (scripts/sync_docs.py), for `FACTS_ES` in viewer/facts.generated.js, and for a page
    being started (sensisat/translation.py). Four digits take no separator. A date stays
    as it is, 2026-09-19: that form is the same in both languages. So does a version. A
    range takes a hyphen, 26-52 %, where English has a dash.
    """
    def number(m: re.Match) -> str:
        whole, point, decimals = m.group().partition(".")
        digits = whole.replace(",", "")
        if digits != whole and len(digits) > 4:
            digits = f"{int(digits):,}".replace(",", THOUSANDS)
        return digits + ("," if point else "") + decimals
    return _outside_kept(text, lambda t: re.sub(r"(?<=\d)\s?–\s?(?=\d)", "-", re.sub(
        r"(?<![\w.,/:])(?:[1-9]\d{0,2}(?:,\d{3})+|\d+)(?:\.\d+)?(?![.,]?\d)", number, t)))


def as_english(text: str) -> str:
    """Spanish text -> the same with its figures written the English way, for the rules.

    A comment goes: no reader sees it, and on a Spanish page it holds English. A point
    between two digits is a mistake in Spanish, never another way to write the number, so
    it is doubled: "469..5" is one token and is in no registry. Without that, a figure
    copied from the English page would pass as correct.
    """
    def numbers(t: str) -> str:
        # The hyphen of a range, "26-52 %", becomes the dash of the registry. A date keeps its own.
        t = re.sub(r"(?<![\d-])(\d{4}-(?:0\d|1[0-2])(?:-\d\d)?)(?![\d-])|(?<=\d)-(?=\d)", lambda m: m[1] or "–", t)
        t = re.sub(r"(?<=\d),(?=\d)", "\0", t)
        t = re.sub(r"(?<=\d)\.(?=\d)", "..", t)
        t = re.sub(r"(?<![\w.\0])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)",
                   lambda m: re.sub(r"\s", ",", m.group()), t)
        return t.replace("\0", ".")

    def character(m: re.Match) -> str:
        c = m.group()
        c = chr(int(c[2:], 16)) if c.startswith("\\u") else html_entities.unescape(c)
        return m.group() if c in "<>&" else c

    def date(m: re.Match) -> str:
        day, month, year = m.groups()
        return f"{year}-{MONTHS.index(month.lower()) + 1:02d}" + (f"-{int(day):02d}" if day else "")

    text = _COMMENT.sub(lambda m: " " + "\n" * m.group().count("\n"), text)
    text = re.sub(r"(?<=\d)[ \t]*\n[ \t]*(?=\S)", " ", text)     # "4,7" and "%" on two lines
    text = _DATE_IN_WORDS.sub(date, _CHARACTER.sub(character, text))
    for rx, english in _WORDS_AROUND_NUMBERS:
        text = rx.sub(english, text)
    return _outside_kept(text, numbers)


def as_registered(token: str) -> str:
    """A figure read by `as_english`, as the registry spells it: Spanish puts no
    separator in four digits (5835 for "5,835"), and a sentence may end on a number."""
    from .provenance import HISTORICAL
    token = re.sub(r"[.,]+$", "", token)
    return next((k for k in HISTORICAL if k.replace(",", "") == token.replace(",", "")), token)


#: Words that stand in for a figure. Deliberately narrow — "half", "twice",
#: "double" and "most" are ordinary English far more often than they are numbers
#: (measured: 14 false hits on the real prose), and a lint that cries wolf gets
#: switched off. These six shapes are almost always a measurement in disguise.
#: Every number word that can precede "fold". Enumerated rather than matched as
#: `[a-z]+fold`, which would flag "manifold", "scaffolding" and "unfold" — but
#: enumerating by hand left ELEVEN of them out (eleven, thirteen…nineteen, thirty,
#: forty, sixty…ninety), so "an elevenfold increase" carried a claim with no digits
#: straight through the gate. Built from the parts instead, so the list cannot be
#: partial again: a tens word, a units word, or a tens word joined to a units word.
_UNITS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
          "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = ["hundred", "thousand", "million", "billion"]
NUMBER_WORDS = sorted(
    {*_UNITS, *_TEENS, *_TENS, *_SCALES,
     *(f"{t}{sep}{u}" for t in _TENS for u in _UNITS for sep in ("", "-"))},
    key=len, reverse=True)          # longest first, so "twenty-two" beats "two"

QUANTITY_WORD = re.compile(
    r"\b(?:a (?:third|quarter|fifth|tenth)|two[- ]thirds|three[- ]quarters"
    r"|(?:one|two|three|four|five|six|seven|eight|nine) in (?:ten|five|four|three)"
    r"|[a-z]+-fold"
    r"|(?:" + "|".join(NUMBER_WORDS) + r")fold)\b", re.I)
#: Ordinals and idioms that share a spelling with a fraction. Each is here because
#: it occurred in the prose; extend this list, never loosen the rule above.
NOT_A_QUANTITY = re.compile(r"third part(?:y|ies)|as a third\b|a third surface", re.I)
#: The same in Spanish: "un tercio", "la cuarta parte", "dos tercios", "tres de cada diez",
#: "cinco veces", "se quintuplicó". "La mitad", "el doble" and "dos veces" are left alone,
#: as "half", "double" and "twice" are in English. "Una vez" is "once".
_ES_COUNT = "(?:tres|cuatro|cinco|seis|siete|ocho|nueve|diez)"
QUANTITY_WORD_ES = re.compile(
    r"\b(?:un\s+(?:tercio|cuarto|quinto|décimo)"
    r"|(?:la|una)\s+(?:tercera|cuarta|quinta|sexta|décima|centésima)\s+parte"
    rf"|(?:dos|{_ES_COUNT})\s+(?:tercios|cuartos|quintos|décimos)"
    rf"|(?:dos|{_ES_COUNT})\s+(?:terceras|cuartas|quintas|décimas)\s+partes"
    rf"|(?:uno|una|dos|{_ES_COUNT})\s+de\s+cada\s+(?:tres|cuatro|cinco|diez|cien)"
    rf"|(?:{_ES_COUNT}|once|doce|quince|veinte|treinta|cuarenta|cincuenta|cien|mil)\s+veces"
    r"|(?:triplic|cuadruplic|quintuplic|sextuplic|decuplic|centuplic)\w+)\b", re.I)
#: A quoted phrase is mentioned, not used — CLAUDE.md #23 quotes the wrong form to
#: forbid it, and validation.md quotes what a reviewer was told.
MENTION = re.compile(r"[\"“«][^\"“”«»\n]{1,80}[\"”»]")
#: How far from the word its digits may sit, within the same paragraph.
DIGIT_REACH = 60


def _generated_output(region: str) -> str:
    """The text cog wrote — what the reader sees — without the code that wrote it."""
    body = re.sub(r"\[\[\[cog.*?\]\]\](?:-->|\*/)?", "", region, count=1, flags=re.S)
    return re.sub(r"(?:<!--|/\*|//|#)?\s*\[\[\[end\]\]\].*$", "", body, flags=re.S)


def quantity_words_without_digits(text: str, *, html: bool, spanish: bool = False) -> list[str]:
    """Every quantity word with no figure beside it. Years do not count as figures."""
    if spanish:
        text = as_english(text)      # its numbers; the words stay Spanish
    body = COG_REGION.sub(lambda m: _generated_output(m.group()), text)
    if html:
        body = re.sub(r"<[^>]+>", " ", body)
    body = MENTION.sub(lambda m: " " * len(m.group()), body)
    idioms = [(m.start(), m.end()) for m in NOT_A_QUANTITY.finditer(body)]
    out = []
    for m in (QUANTITY_WORD_ES if spanish else QUANTITY_WORD).finditer(body):
        if any(s < m.end() and m.start() < e for s, e in idioms):  # spans overlap
            continue
        lo, hi = max(0, m.start() - DIGIT_REACH), m.end() + DIGIT_REACH
        window = body[lo:hi]
        # stay inside the paragraph
        before, after = window[:m.start() - lo], window[m.start() - lo:]
        before = before.rsplit("\n\n", 1)[-1]
        after = after.split("\n\n", 1)[0]
        window = before + after
        if not any(re.search(r"\d", normalise(t.group())) and not YEAR.match(normalise(t.group()))
                   for t in TOKEN.finditer(window)):
            line = body.count("\n", 0, m.start()) + 1
            out.append(f"line {line}: …{body[max(0, m.start()-30):m.end()+30].strip()}…".replace("\n", " "))
    return out


#: A "/" after one of these opens a regular expression, not a division: `/['"]/`
#: must not be read as the start of a string. `i++ / 2` is a division. `of` is not in the
#: list because it can also be a name (`of / 2`): see `_UNCLEAR_BEFORE`.
_BEFORE_REGEX = re.compile(
    r"(?:^|[(,=:\[!&|?{;<>*%~^]|(?<!\+)\+|(?<!-)-"
    r"|(?<![.\w$])(?:return|typeof|case|else|do|in|void|delete|throw|new|await|yield))$")
#: A quoted string cannot run over the end of a line, so a stray quote is an error here
#: rather than the start of a string that ends at the next quote, wherever that is.
_JS_QUOTED = re.compile(r"'(?:[^'\\\n]|\\[\s\S])*'|\"(?:[^\"\\\n]|\\[\s\S])*\"")
_JS_REGEX = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/")
_JS_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
#: After ")", "}" or the `of` of a loop a "/" can be either, and only a full parser
#: knows. It matters when the line goes on with a second "/" and a quote: a text could
#: then be taken for part of a pattern or a comment, so the reader refuses the line.
_UNCLEAR_BEFORE = re.compile(r"(?:[)}]|[\w$\]}]\s+of)$")
_UNCLEAR_SLASH = re.compile(r"/(?=[^\n]*/)(?=[^\n]*['\"`])")
#: A number that is itself what an interpolation prints: all of it (`${41.7}`), or one
#: side of a choice (`${a ? 41.7 : 3}`, `${n ?? 0}`). Not `x === 1`, not `slice(0, -1)`.
_PRINTED_NUMBER = re.compile(rf"(?:(?<=[?:])|(?<=\|\|)|(?<=&&)|^)\s*(-?{_NUM})\s*(?=[:)]|$)")


def _unread(js: str, i: int, what: str) -> ValueError:
    line = js.count("\n", 0, i) + 1
    return ValueError(f"line {line}: {what}: {js[i:i + 60].partition(chr(10))[0]!r}")


def _js_strings(js: str, i: int, out: list[str], *, inside: bool = False) -> tuple[str, int]:
    """Read JavaScript code from `i` to its end or, `inside` a `${…}`, to the "}" that
    closes it.

    Every string found goes into `out`. Returns the code, with its strings emptied and
    its comments taken out, and where it stopped.
    """
    code, depth, start = "", 0, i
    while i < len(js):
        c = js[i]
        if m := _JS_COMMENT.match(js, i):
            i = m.end()
        elif js.startswith("/*", i):
            raise _unread(js, i, "a comment that is never closed")
        elif c in "'\"":
            if not (m := _JS_QUOTED.match(js, i)):
                raise _unread(js, i, "a string that is not closed on its line")
            out.append(m.group())
            code, i = code + "''", m.end()
        elif c == "`":
            text, i = _js_template(js, i, out)
            out.append(text)
            code += "''"
        elif c == "/" and _UNCLEAR_BEFORE.search(code.rstrip()[-40:]) and \
                _UNCLEAR_SLASH.match(js, i):
            raise _unread(js, i, 'a "/" that could be a division or a pattern; use two lines')
        elif c == "/" and _BEFORE_REGEX.search(re.sub(r"\s*\.\s*", ".", code.rstrip()[-40:])):
            if not (m := _JS_REGEX.match(js, i)):
                raise _unread(js, i, "a regular expression that is not closed on its line")
            code, i = code + "''", m.end()
        elif c == "}" and depth == 0:
            if inside:
                return code, i + 1
            raise _unread(js, i, 'a "}" that closes nothing')
        else:
            depth += (c == "{") - (c == "}")
            code += c
            i += 1
    if inside or depth:
        raise _unread(js, start, 'a "{" that is never closed, in the code that starts here')
    return code, i


def _js_template(js: str, i: int, out: list[str]) -> tuple[str, int]:
    """Read a template literal that starts at `i`: its text, and where it ends.

    What stands inside `${…}` is code, so its own strings are read as strings, however
    deep they sit. A number that it prints as it stands (`_PRINTED_NUMBER`) is kept as
    text; any other code stays marked as an interpolation.
    """
    text, start = "`", i
    i += 1
    while i < len(js) and js[i] != "`":
        if js.startswith("${", i):
            code, i = _js_strings(js, i + 2, out, inside=True)
            printed = [m.group(1) for m in _PRINTED_NUMBER.finditer(code)]
            code = re.sub(r"[{}]", " ", _PRINTED_NUMBER.sub(" ", code))
            text += ("${" + code + "}" if code.strip() else "") + " / ".join(printed)
        else:
            step = 2 if js[i] == "\\" else 1
            text += js[i:i + step]
            i += step
    if i >= len(js):
        raise _unread(js, start, "a template literal that is never closed")
    return text + "`", i + 1


def js_user_facing_strings(js: str, name: str = "JavaScript") -> list[str]:
    """Every string literal in JavaScript, wherever it sits: in a nested object, in a
    function, or inside the `${…}` of another string.

    Comments are developer-facing; strings are what the UI renders. Cog regions go
    first so a generated literal is never mistaken for a hand-typed one.

    This used to be one regular expression. It could not follow a string inside the
    `${…}` of a template, and an apostrophe in a comment at the end of a line shifted
    every string after it. Both matter in `viewer/text.en.js`, where a sentence with an
    optional clause is written exactly like that.

    It is a small reader and not a JavaScript parser, so it refuses what it cannot
    follow: a ValueError with `name` and the line, never a file read halfway. It does not
    understand:

      * a regular expression straight after ")", "}" or a loop's `of` (`if (x) /'/.test(y)`): the "/" is
        taken for a division, and a line where that could hide a text is refused;
      * a number that reaches the reader through code: a constant, a sum, an argument
        (`const share = 41.7`, `${n * 41.7}`, `${number(41.7)}`). Only a number that an
        interpolation prints as it stands is seen, alone or as one side of a choice. A
        choice inside an argument (`${number(a ? 41.7 : b)}`) is seen too, although the
        function may change it: a figure typed there should be stopped, not let through.
    """
    out: list[str] = []
    try:
        _js_strings(strip_generated(js), 0, out)
    except ValueError as err:
        raise ValueError(f"{name}, {err}. The figure gate cannot read the file past this "
                         "point; see js_user_facing_strings in sensisat/figures.py.") from None
    return out


#: A use of a generated figure in the map's texts: `FACTS.undated_pct`, or any other way
#: to reach the table.
FACT_USE = re.compile(r"\bFACTS\b(?:\.\w+|\[[^\]]*\])?")


def generated_regions(text: str) -> list[list[str]]:
    """(code, output) for every cog region — what a reviewer must read side by side:
    the fact each figure was generated FROM, and the sentence it landed in."""
    out = []
    for m in COG_REGION.finditer(text):
        region = m.group()
        code = re.search(r"\[\[\[cog(.*?)\]\]\]", region, re.S).group(1).strip()
        out.append([code, _generated_output(region).strip()])   # lists: JSON round-trips them unchanged
    return out


# ---------------------------------------------------------------------------
# The surfaces
# ---------------------------------------------------------------------------

#: The public pages in English. The map's own page is not here: its words are in
#: `text.en.js`, and `index.html` states no figure but years and one date.
PAGES = ["viewer/about-the-data.html", "viewer/how-it-works.html"]
PAGE = ROOT / PAGES[0]
APP_JS = ROOT / "viewer" / "app.js"
README = ROOT / "README.md"


def viewer_js_sources() -> list[Path]:
    """The hand-written JavaScript whose strings a reader can see.

    Derived from app.js by following its relative imports rather than listed, so a
    module added later is covered the day it is added: the texts themselves are in
    `text.en.js`, reached through `text.js`. This matters: C4 moved the readout's
    captions into `count.js`, and while the surface was the single file `viewer/app.js`
    those strings reached readers with nothing checking them — exactly the silence
    CLAUDE.md #22 exists to prevent.

    `facts.generated.js` is excluded because it IS the generated figures: it is
    written from `facts.py` by sync_docs, and every value in it is accounted for as
    a generated figure already.
    """
    seen: set[Path] = set()
    order: list[Path] = []
    queue = [APP_JS]
    while queue:
        path = queue.pop(0)
        if path in seen or not path.exists():
            continue
        seen.add(path)
        order.append(path)
        for m in re.finditer(r"""from\s+['"](\.[^'"]+\.js)['"]""", path.read_text()):
            queue.append((path.parent / m.group(1)).resolve())
    return [p for p in order if p.name != "facts.generated.js"]


def viewer_js_surfaces() -> dict[str, str]:
    """{repository-relative path: source text} for those modules."""
    return {str(p.relative_to(ROOT)): p.read_text() for p in viewer_js_sources()}


def spanish_pages() -> list[str]:
    """The pages in Spanish, found rather than listed: covered the day one is added."""
    return sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "viewer" / "es").rglob("*.html"))


def is_spanish(rel: str) -> bool:
    return rel.startswith("viewer/es/") or rel == "viewer/text.es.js"


PROSE_SURFACES = [
    *PAGES, *spanish_pages(), "README.md", "CLAUDE.md",
    *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "docs").rglob("*.md")),
]
SECTION_SURFACES = ["CLAUDE.md",
                    *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "docs").rglob("*.md"))]


def read(rel: str, texts: dict[str, str] | None = None) -> str:
    """A surface's text — from `texts` when a caller supplies it (tests, fingerprint
    experiments), from disk otherwise."""
    return texts[rel] if texts and rel in texts else (ROOT / rel).read_text()


def js_texts(rel: str, js: str) -> list[str]:
    """A module's strings, with the figures of the Spanish one written the English way."""
    strings = js_user_facing_strings(js, rel)
    return [as_english(s) for s in strings] if is_spanish(rel) else strings


def _js_figures(rel: str, js: str) -> set[str]:
    found = {t for s in js_texts(rel, js) for t in figures_in(s, html=False)}
    return {as_registered(t) for t in found} if is_spanish(rel) else found


def _spanish_page_figures(text: str) -> set[str]:
    return {as_registered(t) for t in figures_in(as_english(text), html=True)}


def token_level_figures(texts: dict[str, str] | None = None) -> dict[str, set[str]]:
    out = {
        **{rel: figures_in(read(rel, texts), html=True) for rel in PAGES},
        "README.md": figures_in(read("README.md", texts), html=False),
    }
    for rel in spanish_pages():
        out[rel] = _spanish_page_figures(read(rel, texts))
    # Every hand-written viewer module, not just app.js: see viewer_js_sources().
    for rel in viewer_js_surfaces():
        out[rel] = _js_figures(rel, read(rel, texts))
    return out


def unaccounted(texts: dict[str, str] | None = None) -> dict[str, list[str]]:
    """{file: the figures that are not in ITS registry}, for the files that have any."""
    from .provenance import registry
    found = {rel: sorted(toks - set(registry(rel))) for rel, toks in token_level_figures(texts).items()}
    return {rel: toks for rel, toks in found.items() if toks}


def current_exemptions() -> dict[str, dict[str, int]]:
    out = {
        **{rel: exemption_counts(read(rel), html=True) for rel in PAGES},
        "README.md": exemption_counts(README.read_text(), html=False),
    }
    for rel in spanish_pages():
        out[rel] = exemption_counts(as_english(read(rel)), html=True)
    for rel, js in viewer_js_surfaces().items():
        out[rel] = exemption_counts("\n".join(js_texts(rel, js)), html=False)
    return out


#: `<!-- figures: <source>[; <source>…] @ <YYYY-MM-DD> -->` — a source is a repository
#: file that must exist, or `external:<what>` for a published source outside the
#: repository (a price list, a paper), or `measured:<how>` for a hand measurement
#: that left no file (a browser's network panel). The labels are the honest form
#: for numbers that have no script; they are counted, and the design doc says how many.
DECLARATION = re.compile(
    r"<!--\s*figures:\s*(?P<sources>.+?)\s*@\s*(?P<date>\d{4}-\d{2}-\d{2})\s*-->", re.S)
LABELLED_SOURCE = re.compile(r"^(?:external|measured):\s*\S")

#: Code, fenced or inline. Text inside it is being SHOWN, not used.
#: This matters because the documents that explain the mechanism print the syntax as
#: an example: CLAUDE.md #22 quotes `<!-- figures: <source>; … @ <date> -->`, and
#: `figure-provenance.md` does the same. A parser that reads those as real
#: declarations invents a section that nobody wrote and — because DECLARATION is
#: non-greedy and spans newlines — swallows the prose after it as far as the next
#: genuine `@ YYYY-MM-DD ... -->`, which may be several headings away.
#:
#: Three variants of this bug have now been found, each one a narrower reading of
#: "fenced": only ``` was masked, then ``` and ~~~ but with any later run of the
#: same character closing the block — so `~~~notaclosingfence` ended the mask and
#: exposed the declaration inside. Hence a line scanner rather than one regex, and
#: CommonMark's actual rule: a closing fence sits at the start of its line (at most
#: three spaces in), uses the same character, is at least as long as the opener, and
#: carries nothing after it but whitespace. An unclosed fence runs to the end of the
#: document, which is both CommonMark's rule and the safe direction to err in.
FENCE = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})")
#: An inline code span: a run of N backticks, content, then a run of exactly N.
#: `[^`\n]*` assumed N is 1, so ``<!-- figures: … -->`` had only its delimiters
#: blanked and the declaration inside stayed visible — the fourth variant of this
#: bug, and the second to reach a real document's own explanation of the syntax.
INLINE_SPAN = re.compile(r"(?P<ticks>`+)[^\n]*?(?P=ticks)(?!`)")


def _blank(line: str) -> str:
    """The line with every character but its newline replaced by a space."""
    body = line.rstrip("\n")
    return " " * len(body) + line[len(body):]


def _without_code(text: str) -> str:
    """Blank every code span, keeping the offsets so nothing downstream shifts."""
    out, open_fence = [], ""
    for line in text.splitlines(keepends=True):
        if open_fence:
            out.append(_blank(line))
            close = re.match(rf"^ {{0,3}}{re.escape(open_fence[0])}{{{len(open_fence)},}}[ \t]*$",
                             line.rstrip("\n"))
            if close:
                open_fence = ""
            continue
        if m := FENCE.match(line):
            open_fence = m.group("fence")
            out.append(_blank(line))
            continue
        out.append(INLINE_SPAN.sub(lambda s: " " * len(s.group(0)), line))
    return "".join(out)


def declarations(text: str) -> list[re.Match]:
    """Every declaration that is being USED — never one that is being shown."""
    return list(DECLARATION.finditer(_without_code(text)))


def declaration(text: str) -> re.Match | None:
    """The first real declaration, or None. `DECLARATION.search` is not a substitute:
    it cannot tell a live declaration from an example of one."""
    return next(iter(declarations(text)), None)


def sections(md: str) -> list[tuple[str, str]]:
    """(heading, text) per section: the H1 preamble, then each `## ` block with its
    `###` children. The preamble counts because two documents state figures there."""
    return [(p.splitlines()[0].strip(), p) for p in re.split(r"(?m)^(?=## )", md) if p.strip()]


def declaration_problems(md: str, *, root: Path = ROOT) -> list[str]:
    """A section needs a declaration iff it holds a figure that is neither generated
    nor excepted. Declared sources must exist (or be labelled external/measured)."""
    out = []
    for heading, body in sections(md):
        toks = figures_in(body, html=False)
        decl = declaration(body)
        if toks and not decl:
            out.append(f"{heading!r}: {len(toks)} undeclared figures "
                       f"({', '.join(sorted(toks)[:4])}{'…' if len(toks) > 4 else ''})")
        elif decl:
            for src in (s.strip() for s in decl.group("sources").split(";")):
                if not LABELLED_SOURCE.match(src) and not (root / src).exists():
                    out.append(f"{heading!r}: declared source {src!r} does not exist")
    return out


# ---------------------------------------------------------------------------
# The collision check: a live value typed by hand anywhere in prose
# ---------------------------------------------------------------------------

COLLISIONS_ALLOWED = ROOT / "tests" / "fixtures" / "figure_collisions.json"
_UNIT_TEXT = {"km2": ("km²", r"\**\s?(?:km²|km2)"), "mib": ("MiB", r"\**\s?MiB"),
              "pct": ("%", r"\**\s?%"), "x": ("×", r"\**\s?×")}


def live_values() -> list[tuple[str, float, str]]:
    """Every headline figure facts.py can produce, with the unit prose would attach.
    Not the seam record's per-island fields: the M2 seam reproduces M0's CSV to the
    published decimal, so every one of them collides with the M0 tables by design."""
    import sensisat.facts as f
    out = []
    for layer in f.stats():
        out += [(f"area({layer})", f.area(layer), "km2"), (f"size_mib({layer})", f.size_mib(layer), "mib")]
        out += [(f"area({layer}, {isl})", f.area(layer, isl), "km2") for isl in f.stats()[layer]]
    out += [("size_six_layers()", f.size_six_layers(), "mib"), ("size_published()", f.size_published(), "mib"),
            ("size_layers()", f.size_layers(), "mib"), ("dated_share()", f.dated_share(), "pct"),
            ("undated_share()", f.undated_share(), "pct"), ("sealed_vs_built_ratio()", f.sealed_vs_built_ratio(), "x"),
            ("crash_pct()", f.crash_pct(), "pct"),
            ("greenhouse_flagged_share()", f.greenhouse_flagged_share(), "pct"),
            ("recent_growth_ghsl()", f.recent_growth_ghsl(), "km2"),
            *((f"land_share({n})", f.land_share(n), "pct")
              for n in ("buildings-dated", "settlement-era-a", "settlement-era-b", "covered-agriculture")),
            ("recent_growth_cadastre()", f.recent_growth_cadastre(), "km2"),
            ("growth_pct(era-a, Gran Canaria, 1995, 2015)", f.growth_pct("settlement-era-a", "Gran Canaria", 1995, 2015), "pct")]
    return out


def live_figures_in(text: str, registry: dict[str, str] | None = None) -> dict[str, list[str]]:
    """figure -> the facts that currently produce it, for every headline value the
    build computes that appears typed in `text`, outside a cog region and not
    declared historical in the registry (the shared one, unless another is given).

    Values below 1 are skipped — at two decimals they collide by coincidence
    ($0.36/million matched La Graciosa's extent) — and a unit must be attached, so a
    bare table cell is not seen. Both limits are recorded in the design doc.

    A function over text rather than over the published files, because the same
    question is worth asking of a document OUTSIDE the repository: the plan at
    `~/.claude/plans/` states build figures too and nothing else checks it
    (`scripts/plan_review.py`).
    """
    from sensisat.provenance import HISTORICAL
    # With its unit: "2.1 %", a measurement in the registry, says nothing about a "2.1×"
    # typed in a document. Compared without units until 2026-12-25, one hid the other.
    declared = {re.sub(r"\s", "", k) for k in (HISTORICAL if registry is None else registry)}
    body = strip_generated(text)
    hits: dict[str, list[str]] = {}
    for name, v, u in live_values():
        if v < 1:
            continue
        unit, unit_rx = _UNIT_TEXT[u]
        for s in {f"{v:,.2f}", f"{v:,.1f}"}:
            if f"{s}{unit}" in declared:
                continue
            if re.search(rf"(?<![\d.]){re.escape(s)}{unit_rx}", body):
                hits.setdefault(f"{s} {unit}", []).append(name)
    return hits


def hand_typed_live_figures() -> dict[tuple[str, str], list[str]]:
    """(file, figure) -> facts that produce it, over every published prose surface."""
    from .provenance import registry
    return {(rel, fig): names for rel in PROSE_SURFACES
            for fig, names in live_figures_in(as_english(read(rel)) if is_spanish(rel) else read(rel),
                                              registry(rel)).items()}


# ---------------------------------------------------------------------------
# The evidence files
# ---------------------------------------------------------------------------

DATA_DIR = ROOT / "docs" / "figures" / "data"
MANIFEST = DATA_DIR / "manifest.json"
CODE_DIRS = ("scripts", "sensisat", "docs/figures/src", "viewer", "tests")


def code_referring_to(basename: str) -> list[str]:
    """Code files that name the data file — the mechanical notion of 'produced by'.
    Grep cannot tell a read from a write, so a file only READ by code (the CORINE
    band) passes here; the manifest still records it, for honesty.

    The second measurement of the join of 2015/2016 has the year and month of the release in use in
    its name, which analysis 28 puts there itself, so no code holds the whole name."""
    from .datasets.wsf_tracker import RELEASE  # deferred: the rest of this module needs no rasterio
    producer = ROOT / "scripts" / "analysis_28_tracker_2607.py"
    out = []
    if basename == f"seam_{RELEASE[-4:]}.csv" and 'out / f"seam_{release[-4:]}.csv"' in producer.read_text():
        out.append(str(producer.relative_to(ROOT)))
    for d in CODE_DIRS:
        for p in (ROOT / d).rglob("*.py"):
            if basename in p.read_text():
                out.append(str(p.relative_to(ROOT)))
        for p in (ROOT / d).rglob("*.js"):
            if basename in p.read_text():
                out.append(str(p.relative_to(ROOT)))
    return out


# ---------------------------------------------------------------------------
# The fingerprint: the set of figures, for the human attestation
# ---------------------------------------------------------------------------

def stac_placeholders() -> set[str]:
    """The distinct `{placeholder}` names in the layers' STAC description templates,
    which `catalog._fill` replaces with live values at write time. Counted here so the
    cog block in `docs/design/figure-provenance.md` keeps importing only this module."""
    from .layers import LAYERS  # deferred: the rest of this module needs no rasterio
    return {p for s in LAYERS.values() for p in re.findall(r"\{(\w+)\}", s.description)}


def fact_bindings(rel: str, texts: dict[str, str] | None = None) -> dict[str, list[list[str]]]:
    """{entry: [[fact, what it prints today], …]} for a file of the map's texts.

    The same evidence as `generated_regions` gives for a page. No token shows it: the
    gate skips `${FACTS.undated_pct}`, so a sentence that took another fact's figure
    changed nothing the review recorded. A use that names no fact (`FACTS[key]`) is kept
    as it is written, so it is seen too.
    """
    from .translation import read_js  # deferred: that module imports this one
    generated = ROOT / "viewer" / "facts.generated.js"
    table = "FACTS_ES" if is_spanish(rel) else "FACTS"
    m = re.search(rf"export const {table} = \{{(.*?)\n\}};", generated.read_text(), re.S)
    prints = dict(re.findall(r'(\w+): "([^"]*)"', m.group(1))) if m else {}
    out = {}
    for path, entry in read_js(read(rel, texts))[0].items():
        if uses := FACT_USE.findall(entry.body):
            keys = [re.sub(r"""^FACTS(?:\.|\[\s*(['"])(\w+)\1\s*\]$)""", r"\2", u) for u in uses]
            out[path] = [[u, prints.get(k, "")] for u, k in zip(uses, keys, strict=True)]
    return out


def figure_set(texts: dict[str, str] | None = None) -> dict:
    """Everything a review judged, as data — so rewording prose leaves the attestation
    valid and changing one figure, one declaration or one registry key expires it.

    Per token-level surface: its figures. Per section-level surface: each section's
    figures, keyed by heading. Every generated region's code and output. Every
    registry key, and those of a page with its own list. Every declaration. Every live value the build currently gives. Every
    fact the map's texts use, by the entry that uses it.
    """
    from .provenance import HISTORICAL, PAGE_REGISTRIES
    out: dict = {
        "tokens": {rel: sorted(toks) for rel, toks in sorted(token_level_figures(texts).items())},
        "sections": {}, "generated": {}, "declarations": {},
        "registry": sorted(HISTORICAL),
        "page_registries": {rel: sorted(r) for rel, r in PAGE_REGISTRIES.items()},
        "bindings": {rel: fact_bindings(rel, texts) for rel in viewer_js_surfaces()
                     if re.fullmatch(r"viewer/text\.\w+\.js", rel)},
    }
    for rel in SECTION_SURFACES:
        md = read(rel, texts)
        out["sections"][rel] = {h: sorted(figures_in(b, html=False)) for h, b in sections(md)
                                if figures_in(b, html=False)}
        out["declarations"][rel] = [m.group("sources") + " @ " + m.group("date")
                                    for m in declarations(md)]
    for rel in [*PAGES, *spanish_pages(), "README.md", *SECTION_SURFACES]:
        regions = generated_regions(read(rel, texts))
        if regions:
            out["generated"][rel] = regions
    try:
        out["live"] = {name: round(v, 3) for name, v, _ in live_values()}
    except FileNotFoundError:
        out["live"] = None
    return out


def fingerprint(texts: dict[str, str] | None = None) -> str:
    return hashlib.sha256(json.dumps(figure_set(texts), sort_keys=True, ensure_ascii=False)
                          .encode()).hexdigest()
