"""Is the Spanish still a translation of the English? Checked text by text.

A Spanish page, `viewer/es/<name>.html`, is written by hand beside the English
`viewer/<name>.html`, and `viewer/text.es.js` beside `viewer/text.en.js`. Above each
Spanish text a comment holds the English it was translated from:

    <!-- en 1f0c9a3e 77b2d410: Never compare an extent figure with a surface figure. -->
    <p>Nunca compare una cifra de extensión con una de superficie.</p>

In the JavaScript file the same line starts with `//`. Its parts:

  * `1f0c9a3e`, a stamp (the start of a SHA-256) of that English. A comment updated by hand
    has the wrong one, which is the point: only `accept` below writes it, and `accept` asks
    whether the Spanish was updated too.
  * `77b2d410`, a stamp of the Spanish as it stood when that English was accepted. It is
    NOT checked, so anyone can improve the Spanish without running anything. `accept`
    reads it: when the English changed and the Spanish still has this stamp, nobody
    touched the Spanish. It is `new` until a first translation is recorded.
  * then, where someone decided it, `same` (the text reads the same in both languages on
    purpose: a name) or `order` (its numbers, generated figures or tags come in another
    order in Spanish; without it a swap is an error);
  * the English, on one line. A generated region (a figure that cog writes) is reduced to
    its code in braces, so a rebuild changes no text. A change of the code does. Where the
    code writes words too, they follow it with `#` for each number: rewording such a
    sentence in sensisat/facts.py changes the text like any other.

What counts as a text is decided by the structure, never by a list of sentences: on a
page, the outermost element that holds words and only inline tags, plus every attribute
a visitor meets; in the JavaScript file, every entry. Anything else that holds words is
an error, and so is a tag's attribute this module does not know. A text without a word (a
number in a table cell) needs no comment: its numbers are compared with the English.

`check` finds the problems, `create` starts the Spanish files, `accept` records a
translation. The command is scripts/translation.py; how to use it is in docs/viewer.md, and
what this cannot see is in docs/design/figure-provenance.md.
"""

from __future__ import annotations

import difflib
import hashlib
import html
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .config import ROOT
from .figures import (
    _BEFORE_REGEX,
    _JS_COMMENT,
    _JS_QUOTED,
    _JS_REGEX,
    COG_REGION,
    FACT_USE,
    TOKEN,
    _js_template,
    as_english,
    generated_regions,
    js_user_facing_strings,
    normalise,
    spanish_notation,
)

VIEWER = ROOT / "viewer"
#: The pages the site serves. tests/test_translation.py compares this with publish.py.
PAGES = ("index.html", "about-the-data.html")
TEXTS_EN, TEXTS_ES = "text.en.js", "text.es.js"
SITE = "https://sensisat.org/"


def _counterparts() -> list[tuple[str, str]]:
    return [(page, f"es/{page}") for page in PAGES] + [(TEXTS_EN, TEXTS_ES)]


# ---------------------------------------------------------------------------
# A text, and the comment above it
# ---------------------------------------------------------------------------

_NOTE = re.compile(r"^\s*en(?:@(?P<attr>[a-z-]+))? (?P<en>[0-9a-f]{8}) (?P<es>new|[0-9a-f]{8})"
                   r"(?P<flags>(?: same| order)*): (?P<text>.*?)\s*$", re.S)


@dataclass
class Note:
    """The comment above a Spanish text."""
    start: int
    end: int
    attr: str | None
    en: str
    es: str
    flags: frozenset[str]
    text: str

    def was_written_by_accept(self) -> bool:
        return self.en == stamp(self.text, self.flags)


@dataclass
class Text:
    """One thing a visitor reads, in either language."""
    id: str                     # what `accept` calls it: a number on a page, a path in JavaScript
    what: str                   # "<p>", "title of <button>", "entry"
    line: int
    at: int                     # where its comment goes
    body: str                   # its source on one line, generated regions reduced to code
    said: str                   # its words and typed numbers, as a visitor reads them
    own: str = ""               # `said`, without what is marked as English or as code
    codes: list[str] = field(default_factory=list)   # what generates its figures
    unasked: list[str] = field(default_factory=list)  # generated words, from a call without language="es"
    tags: list = field(default_factory=list)
    note: Note | None = None

    @property
    def name(self) -> str:
        said = " ".join(self.said.split()) or self.body
        return f"text {self.id} ({self.what}, line {self.line}) «{said[:60]}{'…' if len(said) > 60 else ''}»"


def _one_line(source: str) -> str:
    return re.sub(r"\s+", " ", source).strip()


def stamp(body: str, flags: frozenset[str] = frozenset()) -> str:
    return hashlib.sha256(" ".join([*sorted(flags), _one_line(body)]).encode()).hexdigest()[:8]


def _note_line(en: Text, es_stamp: str, flags: frozenset[str], page: bool) -> str:
    attr = f"@{en.what.split()[0]}" if " of <" in en.what else ""
    if page and re.search(r"--!?>|<!--", en.body):
        raise ValueError(f"{en.name}: a comment cannot hold this text")
    line = (f"en{attr} {stamp(en.body, flags)} {es_stamp}"
            f"{''.join(f' {f}' for f in ('same', 'order') if f in flags)}: {en.body}")
    return f"<!-- {line} -->" if page else f"// {line}"


def _words(text: str) -> list[str]:
    """The words of a text, without its numbers and their units."""
    return re.findall(r"[^\W\d_²³]+", TOKEN.sub(" ", text).lower())


#: Words that English cannot do without and Spanish does not have. "A", "no", "has" and
#: "once" are left out: they are Spanish too.
_ENGLISH = frozenset("""the of and is are was were with this that these those from which not
    they their its our we you your where when what how have been than but only every""".split())


def _figures(text: str, *, spanish: bool) -> list[str]:
    """Every number of a text, in its order, written one way for both languages.

    Nothing is left out: years, dates, references, versions and the digits of an address
    must also agree. A number keeps its sign, its unit and its interval or range.
    """
    if spanish:
        text = as_english(text)
    else:
        months = "January February March April May June July August September October November December"
        for i, month in enumerate(months.split(), 1):
            text = re.sub(rf"\b(?:(\d{{1,2}}) )?{month} (\d{{4}})\b",
                          lambda m, i=i: f"{m[2]}-{i:02d}" + (f"-{int(m[1]):02d}" if m[1] else ""), text)
    out = []
    for m in TOKEN.finditer(text):
        tok = re.sub(r"\s?years?$", "", normalise(m.group())).rstrip(".,")
        tok = re.sub(r"\s?[–-]\s?", "–", re.sub(r",(?=\d{3})", "", tok))
        sign = re.search(r"(?:^|[\s(>])([+−-])$", text[:m.start()][-2:])
        out.append((sign[1].replace("−", "-") if sign else "") + tok)
    return out + re.findall(r"\b[A-Za-z_]+\d[\w.]*\b", text)       # v1.0, M3: names, not amounts


# ---------------------------------------------------------------------------
# Reading a page
# ---------------------------------------------------------------------------

#: Tags that stand inside a sentence. Any other tag ends it, a tag nobody thought of too.
INLINE = frozenset("a abbr b bdi br cite code data dfn em i img kbd mark q s samp small span "
                   "strong sub sup time u var wbr".split())
VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
TEXT_ATTRIBUTES = frozenset("title alt placeholder label summary aria-label aria-description "
                            "aria-placeholder aria-roledescription aria-valuetext".split())
#: Attributes a visitor never reads, which must be equal but for `_in_spanish`.
MARKUP_ATTRIBUTES = frozenset(
    "charset name property rel type id class for href src hreflang lang tabindex role hidden target "
    "data-mode aria-labelledby aria-describedby aria-hidden aria-live min max step value width height "
    "colspan rowspan scope content sizes media datetime".split())
TEXT_METAS = frozenset("description og:title og:description og:image:alt twitter:title "
                       "twitter:description twitter:image:alt".split())
MARKUP_METAS = frozenset("viewport og:type og:site_name og:url og:locale og:locale:alternate og:image "
                         "og:image:type og:image:width og:image:height twitter:card".split())

_REGION = re.compile(rf"<!--\s*{COG_REGION.pattern}\s*-->", re.S)
#: How a Spanish page asks a fact for a sentence rather than a number. The only difference
#: allowed between the code of the two pages.
_SPANISH_CALL = re.compile(r""",?\s*language=["']es["']""")
_PIECE = re.compile(
    rf"""(?P<cog>{_REGION.pattern})
      | (?P<comment><!--(?!-?>).*?-->)
      | (?P<doctype><!doctype[^>]*>)
      | (?P<tag></?[a-z][^\s/>]*(?:"[^"]*"|'[^']*'|[^'">])*>)
      | (?P<text>[^<]+)""", re.S | re.X | re.I)
_ATTRIBUTE = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?""")


class Unreadable(ValueError):
    """The file cannot be followed from some point on, so nothing after it was checked."""


@dataclass
class _Element:
    name: str
    line: int
    start: int
    inner: int                                                  # where its content starts
    attrs: list[tuple[str, str, int, int]]                      # name, value, span of the value
    children: list = field(default_factory=list)                # _Element, or (kind, start, end)
    notes: list[Note] = field(default_factory=list)
    end: int = 0                                                # where its content ends

    def value(self, attr: str) -> str:
        return next((v for n, v, *_ in self.attrs if n == attr), "")

    def __iter__(self) -> Iterator[_Element]:
        for c in self.children:
            if isinstance(c, _Element):
                yield c
                yield from c


def _tree(src: str) -> tuple[_Element, list[Note]]:
    """The page as a tree, and the notes that stand above no tag."""
    line_of = lambda i: src.count("\n", 0, i) + 1  # noqa: E731
    root = _Element("", 1, 0, 0, [])
    stack, waiting, lost, i = [root], [], [], 0
    while i < len(src):
        m = _PIECE.match(src, i)
        if not m or m.lastgroup == "comment" and ("--!>" in m.group() or "<!--" in m.group()[4:]):
            raise Unreadable(f"line {line_of(i)}: a tag or a comment that does not end where it "
                             f"seems to: {src[i:i + 60].splitlines()[0]!r}")
        kind, raw, at, i = m.lastgroup, m.group(), i, m.end()
        if kind == "comment":
            if n := _NOTE.match(raw[4:-3]):
                waiting.append(Note(at, i, n["attr"], n["en"], n["es"], frozenset(n["flags"].split()), _one_line(n["text"])))
            continue
        if kind == "text" and not raw.strip():
            continue
        if kind != "tag" or raw[1] == "/":
            lost, waiting = lost + waiting, []
        if kind in ("text", "cog"):
            stack[-1].children.append((kind, at, i))
        elif kind == "tag" and raw[1] == "/":
            name = raw[2:-1].strip().lower()
            if name != stack[-1].name:
                raise Unreadable(f"line {line_of(at)}: </{name}> closes <{stack[-1].name}> "
                                 f"of line {stack[-1].line}")
            stack.pop().end = at
        elif kind == "tag":
            name = re.match(r"<([^\s/>]+)", raw).group(1).lower()
            attrs = []
            for a in _ATTRIBUTE.finditer(raw, 1 + len(name), len(raw) - 1):
                g = a.lastindex if a.lastindex and a.lastindex > 1 else 1
                s, e = a.span(g) if g > 1 else (a.end(), a.end())
                attrs.append((a[1].lower(), raw[s:e], at + s, at + e))
            node = _Element(name, line_of(at), at, i, attrs, notes=waiting, end=i)
            waiting = []
            stack[-1].children.append(node)
            if name in ("script", "style"):                     # not HTML inside
                close = re.compile(rf"</{name}\s*>", re.I).search(src, i)
                if not close:
                    raise Unreadable(f"line {node.line}: <{name}> is never closed")
                node.children.append(("raw", i, close.start()))
                node.end, i = close.start(), close.end()
            elif name not in VOID:
                stack.append(node)
    if len(stack) > 1:
        raise Unreadable(f"line {stack[-1].line}: <{stack[-1].name}> is never closed")
    return root, lost + waiting


def _in_spanish(node: _Element, attr: str, value: str, page: str) -> str:
    """What an attribute of the English page must be on the Spanish one, which is served
    one folder deeper. The same, but for the language, the addresses, and the link from
    each page to the other (the one `<a>` with an hreflang)."""
    to_other = node.name == "a" and node.value("hreflang")
    if attr == "lang" and (node.name == "html" or to_other):
        return "en" if to_other else "es"
    if to_other and attr == "hreflang":
        return "en"
    here = SITE + ("" if page == "index.html" else page.removesuffix(".html"))
    spanish_here = SITE + "es/" + here.removeprefix(SITE)
    if attr == "content":
        return {"og:url": spanish_here, "og:locale": "es_ES", "og:locale:alternate": "en_GB"}.get(
            node.value("property"), value)
    if attr not in ("href", "src"):
        return value
    if to_other:
        return "../" if page == "index.html" else f"../{page}"
    if node.value("rel") == "canonical":
        return spanish_here
    file = re.split(r"[?#]", value)[0]
    if not file or file in PAGES or re.match(r"[a-z][a-z0-9+.-]*:|/", value, re.I):
        return value
    return "../" + value


@dataclass
class Page:
    skeleton: list                          # the tags around the texts, in order
    texts: list[Text]
    problems: list[str]
    expected: dict[tuple[int, int], str]    # English page: span of an attribute -> its Spanish value


def read_page(src: str, page: str, *, spanish: bool) -> Page:
    root, lost = _tree(src)
    out = Page([], [], [f"line {src.count(chr(10), 0, n.start) + 1}: a note above no text: «{n.text[:60]}»"
                        for n in lost], {})

    def attributes(node: _Element) -> tuple:
        """The markup attributes, as they must be in Spanish; the others become texts."""
        kept = []
        for name, value, start, end in node.attrs:
            meta = node.value("name") or node.value("property")
            is_text = (name in TEXT_ATTRIBUTES or name == "content" and meta in TEXT_METAS
                       or name == "value" and node.value("type") in ("button", "submit", "reset"))
            if not is_text and (name not in MARKUP_ATTRIBUTES
                                or name == "content" and node.name == "meta" and meta not in MARKUP_METAS):
                out.problems.append(f"line {node.line}: the check does not know "
                                    f"{f'<meta> {meta!r}' if name == 'content' else f'the attribute {name!r}'} of "
                                    f"<{node.name}>. Does a visitor read it? Add it to one of the lists "
                                    "in sensisat/translation.py")
            if is_text:
                kept.append((name, "a text"))
                note = [n for n in node.notes if n.attr == name]
                said = html.unescape(value)
                text(node, f"{name} of <{node.name}>", _one_line(value), said, said, note)
                continue
            if not spanish:
                value = _in_spanish(node, name, value, page)
                out.expected[start, end] = value
            if name != "lang" or node.name == "html":
                kept.append((name, value))
        return (node.name, *sorted(kept))

    def text(node: _Element, what: str, body: str, said: str, own: str, notes: list[Note], **more) -> None:
        if len(notes) > 1:
            out.problems.append(f"line {node.line}: {len(notes)} notes above one text ({what})")
        out.texts.append(Text(str(len(out.texts) + 1), what, node.line, node.start, body, said, own,
                              note=notes[-1] if notes else None, **more))

    def said(node: _Element, *, own: bool) -> str:
        if own and (node.name == "code" or node.value("lang").startswith("en")):
            return " "
        parts = []
        for c in node.children:
            if isinstance(c, _Element):
                parts.append(said(c, own=own))
            else:
                parts.append(src[c[1]:c[2]] if c[0] == "text" else generated(src[c[1]:c[2]])[1])
        return "".join(parts)

    def generated(region: str) -> tuple[str, str]:
        """A generated region's code, and what it says if that is more than numbers."""
        [[code, output]] = generated_regions(region)
        return _one_line(code), f" {output} " if _words(output) else " "

    def folded(m: re.Match) -> str:
        code, output = generated(m.group())
        words = _one_line(re.sub(r"\d(?:[\d.,:–-]*\d)?", "#", output))
        return "{" + _SPANISH_CALL.sub("", code) + (f" → {words}" if words else "") + "}"

    def tags_in(node: _Element) -> list:
        tags = []
        for c in node.children:
            if isinstance(c, _Element):
                tags += [attributes(c), *tags_in(c), ("/" + c.name,)]
                if any(n.attr not in {a for a, *_ in c.attrs} for n in c.notes):
                    out.problems.append(f"line {c.line}: a note inside a text, above no text of its own")
        return tags

    def walk(node: _Element) -> None:
        opening = attributes(node)
        used = {a for a, *_ in node.attrs} & {n.attr for n in node.notes if n.attr}
        inside = list(node)
        is_text = (node.name not in ("script", "style") and all(n.name in INLINE for n in inside)
                   and any(not isinstance(c, _Element) for n in [node, *inside] for c in n.children))
        for n in node.notes:
            if n.attr not in used and not (is_text and n.attr is None):
                out.problems.append(f"line {node.line}: a note above <{node.name}>, which holds no such text")
        if is_text:
            source = src[node.inner:node.end]
            regions = [generated(r) for r in _REGION.findall(source)]
            body = re.sub(r"<!--.*?-->", "", _REGION.sub(folded, source), flags=re.S)
            at = len(out.texts)
            text(node, f"<{node.name}>", _one_line(body), html.unescape(said(node, own=False)),
                 html.unescape(said(node, own=True)), [n for n in node.notes if n.attr is None],
                 codes=[_SPANISH_CALL.sub("", code) for code, _ in regions],
                 unasked=[o.strip() for code, o in regions if o.strip() and not _SPANISH_CALL.search(code)])
            out.texts[at].tags = tags_in(node)
            out.skeleton.append((opening, "a text", node.line))
            return
        out.skeleton.append((opening, "", node.line))
        for c in node.children:
            if isinstance(c, _Element):
                walk(c)
            elif c[0] == "raw":
                out.skeleton.append((("raw", src[c[1]:c[2]].strip()), "", node.line))
            else:
                out.problems.append(f"line {src.count(chr(10), 0, c[1]) + 1}: text beside other elements in "
                                    f"<{node.name}>, where the check cannot pair it: "
                                    f"«{_one_line(src[c[1]:c[2]])[:60]}». Put it in a tag of its own")
        out.skeleton.append((("/" + node.name,), "", node.line))

    for c in root.children:
        if isinstance(c, _Element):
            walk(c)
        elif c[0] != "doctype":
            out.problems.append("text outside <html>")
    return out


# ---------------------------------------------------------------------------
# Reading the map's texts, a JavaScript file
# ---------------------------------------------------------------------------

def _js_until(js: str, i: int, stops: str) -> int:
    """Where the first of `stops` stands after `i`, outside strings and brackets."""
    depth, start = 0, i
    while i < len(js):
        c = js[i]
        if m := _JS_COMMENT.match(js, i) or (c in "'\"" and _JS_QUOTED.match(js, i)) or (
                c == "/" and _BEFORE_REGEX.search(js[start:i].rstrip()) and _JS_REGEX.match(js, i)):
            i = m.end()
        elif c == "`":
            i = _js_template(js, i, [])[1]
        elif depth == 0 and c in stops:
            return i
        else:
            depth += (c in "([{") - (c in ")]}")
            i += 1
    raise Unreadable(f"line {js.count(chr(10), 0, start) + 1}: cannot find where this ends: "
                     f"{js[start:start + 50]!r}")


def read_js(js: str) -> tuple[dict[str, Text], list[str]]:
    """The file's entries by path (`layers.loss-events.note`), and its problems.

    An entry is what stands after a name in an object, or after a top-level `const`; an
    object inside is opened in turn. An entry that calls a helper of the file, such as
    `areaOf`, says so in its codes, and the helper is an entry itself.
    """
    out: dict[str, Text] = {}
    problems: list[str] = []
    line_of = lambda i: js.count("\n", 0, i) + 1  # noqa: E731

    def skip(i: int) -> tuple[int, list[Note]]:
        notes = []
        while True:
            i = re.compile(r"\s*").match(js, i).end()
            if not (m := _JS_COMMENT.match(js, i)):
                return i, notes
            if m.group().startswith("//") and (n := _NOTE.match(m.group()[2:])):
                notes.append(Note(m.start(), m.end(), None, n["en"], n["es"],
                                  frozenset(n["flags"].split()), _one_line(n["text"])))
            i = m.end()

    def lost(notes: list[Note]) -> None:
        problems.extend(f"line {line_of(n.start)}: a note above no text: «{n.text[:60]}»" for n in notes)

    def entry(path: str, at: int, start: int, end: int, notes: list[Note]) -> None:
        source = js[start:end]
        strings = [re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), s[1:-1])
                   for s in js_user_facing_strings(source, path)]
        said = " · ".join(re.sub(r"\$\{[^}]*\}|\\(?=['\"`])|\\n", " ", s) for s in strings)
        plain = html.unescape(re.sub(r"<[^>]*>", "", said))
        code = _one_line(_without_js_comments(source))
        if path in out:
            problems.append(f"line {line_of(at)}: a second entry {path}")
        if len(notes) > 1:
            problems.append(f"line {line_of(at)}: {len(notes)} notes above one text ({path})")
        out[path] = Text(path, "entry", line_of(at), at, re.sub(r"(['\"])\s*\+\s*\1", "", code),
                         plain, plain, tags=sorted(re.findall(r"<[^>]*>", said)), note=notes[-1] if notes else None)

    def entries(i: int, prefix: str) -> int:
        while True:
            i, notes = skip(i)
            if js[i:i + 1] == "}":
                lost(notes)
                return i + 1
            at = i
            m = re.compile(r"\.\.\.[\w$.]+|[\w$]+|'[^'\n]*'|\"[^\"\n]*\"").match(js, i)
            if not m:
                raise Unreadable(f"line {line_of(i)}: not an entry of an object: {js[i:i + 50]!r}")
            path = prefix + m.group().strip("'\"")
            i, more = skip(m.end())
            if js[i] == ":":
                i, more = skip(i + 1)
            if js[i] == "{":
                i = entries(i + 1, path + ".")
                lost(notes + more)
            else:
                end = _js_until(js, i, ",}")
                entry(path, at, i, end, notes + more)
                i = end
            i, notes = skip(i)
            if js[i] not in ",}":
                raise Unreadable(f"line {line_of(i)}: expected the end of the entry {path}")
            if js[i] == ",":
                i += 1
            lost(notes)

    i, notes = skip(0)
    while i < len(js):
        at = i
        if m := re.compile(r"(?:export )?const ([\w$]+)\s*=\s*|export default\s*").match(js, i):
            prefix, i = m[1] or "", m.end()
            if js[i] == "{":
                i = entries(i + 1, prefix + "." if prefix else "")
                lost(notes)
            else:
                end = _js_until(js, i, ";")
                entry(prefix or "default", at, i, end, notes)
                i = end
        elif js.startswith("import ", i):
            lost(notes)
            i = _js_until(js, i, ";")
        else:
            raise Unreadable(f"line {line_of(i)}: neither an import, a const nor the export: {js[i:i + 50]!r}")
        if js[i:i + 1] != ";":
            raise Unreadable(f"line {line_of(i)}: expected a semicolon")
        i, notes = skip(i + 1)
    lost(notes)
    helpers = {p.split(".")[0] for p in out if re.search(rf"^const {re.escape(p.split('.')[0])}\b", js, re.M)}
    for t in out.values():
        # In their order, so that "${gained} new, ${lost} lost" cannot be filled in crosswise.
        t.codes = [w for w in re.findall(rf"\$\{{\s*[\w.]+\s*\}}|{FACT_USE.pattern}|(?<![\w$.])[\w$]+", t.body)
                   if w in helpers or w.startswith(("${", "FACTS"))]
    return out, problems


def _without_js_comments(source: str) -> str:
    out, i = "", 0
    while i < len(source):
        if m := _JS_QUOTED.match(source, i):
            out, i = out + m.group(), m.end()
        elif source[i] == "`":
            end = _js_template(source, i, [])[1]
            out, i = out + source[i:end], end
        elif m := _JS_COMMENT.match(source, i):
            out, i = out + " ", m.end()
        else:
            out, i = out + source[i], i + 1
    return out


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------

def _change(old: str, new: str) -> str:
    """What changed, word by word: [-gone-] {+new+}, with a few words around it."""
    a, b, out = old.split(), new.split(), []
    for op, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            gone, came = " ".join(a[i:j]), " ".join(b[k:m])
            out.append(" ".join(filter(None, [*a[max(0, i - 3):i], gone and f"[-{gone}-]", came and f"{{+{came}+}}"])))
    return " … ".join(out)


def _differences(en: list[str], es: list[str], order: bool) -> str:
    """How two lists differ, "" if they do not: a swap counts, unless `order` allows it."""
    if en == es or order and sorted(en) == sorted(es):
        return ""
    if sorted(en) == sorted(es):
        return f"English has {', '.join(en)} and Spanish {', '.join(es)}, in another order"
    missing, extra = Counter(en) - Counter(es), Counter(es) - Counter(en)
    return "; ".join(filter(None, [missing and "missing in Spanish: " + ", ".join(missing.elements()),
                                   extra and "only in Spanish: " + ", ".join(extra.elements())]))


def _untranslated(en: Text, es: Text) -> bool:
    return bool(_words(en.said)) and _words(en.said) == _words(es.said)


def text_problems(en: Text, es: Text) -> list[str]:
    """What is wrong with one Spanish text, given the English one as it is today."""
    out, note = [], es.note
    flags = note.flags if note else frozenset()
    if note is None:
        if not _words(en.said):
            symbols = [re.sub(r"[\d.,\s]", "", t.said) for t in (en, es)]
            if symbols[0] != symbols[1]:
                out.append(f"reads {symbols[1]} where the English reads {symbols[0]}")
        elif _untranslated(en, es):
            out.append("NEVER TRANSLATED: it still reads as the English, and no comment says that is on purpose")
        else:
            out.append(f"no English is recorded above it. The English is «{en.body[:200]}»")
    elif note.text != en.body:
        out.append(f"OUTDATED: the English changed: {_change(note.text, en.body)}")
    elif not note.was_written_by_accept():
        out.append("the comment above it was edited by hand, so nothing says the Spanish was updated "
                   "with it. Read both, then use `accept`")
    elif _untranslated(en, es) and "same" not in flags:
        out.append("NEVER TRANSLATED: it still reads as the English")
    elif "same" in flags and not _untranslated(en, es):
        out.append("marked as the same in both languages, and it is not")
    elif note.es == "new":
        out.append("translated and not recorded yet: run `accept`")

    if len(_words(es.said)) < len(_words(en.said)) / 2 and len(_words(en.said)) >= 10:
        out.append("less than half as long as the English: is a sentence missing?")
    if "same" not in flags and not _untranslated(en, es) and (left := [w for w in _words(es.own) if w in _ENGLISH]):
        out.append(f"still holds English words ({', '.join(dict.fromkeys(left))}). If it quotes English on "
                   'purpose, put it in a tag with lang="en"')
    if points := re.findall(r"\d+(?:\.\.\d+)+", as_english(es.said)):
        out.append(f"a point inside a number: {', '.join(p.replace('..', '.') for p in points)}. Spanish writes "
                   "a comma for decimals and a space for thousands")
    elif found := _differences(_figures(en.said, spanish=False), _figures(es.said, spanish=True), "order" in flags):
        out.append(f"the numbers differ ({found})")
    if found := _differences(en.codes, es.codes, "order" in flags):
        out.append(f"the generated figures differ ({found})")
    if es.unasked:
        out.append(f"a generated text in English: «{es.unasked[0][:60]}». Its fact in sensisat/facts.py "
                   'needs a Spanish version, called with language="es"')
    if found := _differences(*([str(t) for t in x.tags] for x in (en, es)), "order" in flags):
        out.append(f"the tags inside it differ ({found})")
    return out


def _structure_problems(en: Page, es: Page) -> list[str]:
    a, b = ([(t, k) for t, k, _ in p.skeleton] for p in (en, es))
    if a == b:
        return []
    # Texts first: "this paragraph is missing" says more than "tag 212 differs".
    left = [t for t in es.texts if t.note]
    out = []
    for t in en.texts:
        if match := next((x for x in left if x.note.text == t.body and x.what == t.what), None):
            left.remove(match)
        elif _words(t.said):
            out.append(f"the English {t.name} has no counterpart")
    out += [f"{t.name} translates no text of the English page of today: it was written for «{t.note.text[:80]}»"
            for t in left]
    i = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    at = [f"line {p.skeleton[i][2]}: {p.skeleton[i][0]}" if i < len(p.skeleton) else "the end" for p in (en, es)]
    return [f"the structure differs, first at: English {at[0]}, Spanish {at[1]}. "
            "The texts are compared once the structure is the same", *out[:12]]


def _read_pair(viewer: Path, english: str, spanish: str) -> tuple[list[tuple[Text, Text]], list[str], list[Text]]:
    """The texts of a file in both languages, what is wrong with the file as a whole, and
    every Spanish text."""
    sources = [(viewer / name).read_text() for name in (english, spanish)]
    if english in PAGES:
        en, es = (read_page(src, english, spanish=i == 1) for i, src in enumerate(sources))
        problems = [f"in the English page, {p}" for p in en.problems] + es.problems
        problems += _structure_problems(en, es)
        same = [t.what for t in en.texts] == [t.what for t in es.texts]
        return (list(zip(en.texts, es.texts, strict=True)) if same and not _structure_problems(en, es) else [],
                problems, es.texts)
    (en, p1), (es, p2) = map(read_js, sources)
    problems = [f"in the English file, {p}" for p in p1] + p2
    problems += [f"the entry {path} is missing" for path in en if path not in es]
    problems += [f"the entry {path} is not in English" for path in es if path not in en]
    if any(t.codes for t in es.values()) and not re.search(r"\bFACTS_ES as FACTS\b", sources[1]):
        problems.append("its generated figures are written the English way: import { FACTS_ES as FACTS }")
    return [(en[p], es[p]) for p in en if p in es], problems, list(es.values())


@dataclass
class Report:
    summary: str
    problems: list[str]


def check(viewer: Path = VIEWER) -> Report:
    """Every problem of the Spanish, each naming its file and text."""
    here = {p.relative_to(viewer).as_posix() for p in (viewer / "es").rglob("*") if p.is_file()}
    here |= {TEXTS_ES} if (viewer / TEXTS_ES).exists() else set()
    if not here:
        return Report("no Spanish page yet, so there was nothing to check", [])
    wanted = {es: en for en, es in _counterparts()}
    problems = [f"viewer/{f}: the check does not know this file" for f in sorted(here - set(wanted))]
    problems += [f"viewer/{f}: missing. The Spanish is all of {', '.join(wanted)}, or none"
                 for f in wanted if f not in here]
    n = unrecorded = 0
    for spanish in sorted(here & set(wanted)):
        try:
            pairs, whole, texts = _read_pair(viewer, wanted[spanish], spanish)
        except ValueError as err:                       # Unreadable, or from the reader of figures.py
            problems.append(f"viewer/{spanish} or its English: {err}")
            continue
        n += len(texts)
        problems += [f"viewer/{spanish}: {p}" for p in whole]
        for en, es in pairs:
            problems += [f"viewer/{spanish}: {es.name}: {p}" for p in text_problems(en, es)]
            unrecorded += bool(es.note and es.note.es not in ("new", stamp(es.body)))
    return Report(f"{n} Spanish texts in {len(here & set(wanted))} files, {len(problems)} problems"
                  + (f"; {unrecorded} were edited since they were recorded, which is fine: "
                     "`accept` without a text records them" if unrecorded else ""), problems)


# ---------------------------------------------------------------------------
# Writing: start a file, record a translation
# ---------------------------------------------------------------------------

def _edited(src: str, edits: list[tuple[int, int, str]]) -> str:
    for start, end, new in sorted(edits, reverse=True):
        src = src[:start] + new + src[end:]
    return src


def _note_edit(src: str, en: Text, es: Text, es_stamp: str, flags: frozenset[str], page: bool) -> tuple[int, int, str]:
    line = _note_line(en, es_stamp, flags, page)
    if es.note:
        return es.note.start, es.note.end, line
    start = src.rfind("\n", 0, es.at) + 1
    indent = re.match(r"[ \t]*", src[start:]).group()
    before = "" if not src[start:es.at].strip() else "\n" + indent
    return es.at, es.at, f"{before}{line}\n{indent}"


def start_file(src: str, english: str) -> str:
    """A first Spanish file: the English one, each text under the comment that says so.
    The addresses and the typed numbers of a page are already the Spanish ones."""
    if english not in PAGES:
        texts, problems = read_js(src)
        edits = [_note_edit(src, t, t, "new", frozenset(), False) for t in texts.values() if _words(t.said)]
        src = _edited(src, edits)
        return re.sub(r"import \{\s*FACTS\s*\}", "import { FACTS_ES as FACTS }", src)
    page = read_page(src, english, spanish=False)
    if page.problems:
        raise ValueError("\n".join(page.problems))
    edits = [_note_edit(src, t, t, "new", frozenset(), True) for t in page.texts if _words(t.said)]
    edits += [(*span, value) for span, value in page.expected.items() if src[slice(*span)] != value]
    changed = {e[:2] for e in edits}

    def numbers(node: _Element) -> None:
        for name, value, *span in node.attrs:
            if (name in TEXT_ATTRIBUTES or name == "content") and tuple(span) not in changed:
                edits.append((*span, spanish_notation(value)))
        for c in node.children:
            if isinstance(c, _Element):
                numbers(c)
            elif c[0] == "text":
                edits.append((c[1], c[2], spanish_notation(src[c[1]:c[2]])))
    numbers(_tree(src)[0])
    return _edited(src, [e for e in edits if src[e[0]:e[1]] != e[2]])


def create(viewer: Path = VIEWER) -> list[str]:
    """Write each Spanish file that does not exist; the names of those written."""
    written = []
    for english, spanish in _counterparts():
        target = viewer / spanish
        if not target.exists():
            text = start_file((viewer / english).read_text(), english)
            target.parent.mkdir(exist_ok=True)
            target.write_text(text)
            written.append(spanish)
    return written


def accept(spanish: str, ids: list[str], *, viewer: Path = VIEWER, no_change_needed: bool = False,
           same: bool = False, order: bool = False) -> tuple[list[str], list[str]]:
    """Record that these Spanish texts say what the English says today.

    Also records, for every other text whose English has not changed, the Spanish as it
    stands: a first translation, or an improvement. Returns (what was done, refusals);
    with any refusal nothing is written.
    """
    english = {es: en for en, es in _counterparts()}.get(spanish)
    if not english:
        return [], [f"{spanish}: not one of {', '.join(es for _, es in _counterparts())}"]
    pairs, whole, _ = _read_pair(viewer, english, spanish)
    if not pairs:
        return [], whole
    refused = [f"there is no text {i}" for i in ids if i not in {es.id for _, es in pairs}]
    src, edits, done = (viewer / spanish).read_text(), [], []
    for en, es in pairs:
        note, now = es.note, stamp(es.body)
        current = note is not None and note.text == en.body and note.was_written_by_accept()
        if es.id not in ids:
            if current and note.es != now and ("same" in note.flags or not _untranslated(en, es)):
                edits.append(_note_edit(src, en, es, now, note.flags, english in PAGES))
                done.append(f"recorded: {es.name}")
            continue
        if not note and not _words(en.said):
            refused.append(f"{es.name}: it has no words, so it needs no comment")
        elif _untranslated(en, es) != same:
            refused.append(f"{es.name}: it reads as the English. Translate it, or say --same if it is a name"
                           if not same else f"{es.name}: it does not read the same as the English")
        elif not note and not (no_change_needed or same):
            refused.append(f"{es.name}: no English was recorded above it, so nothing shows that it was written "
                           f"for «{en.body[:200]}». If it was, say --no-change-needed")
        elif not current and note and note.es == now and not (no_change_needed or same):
            refused.append(f"{es.name}: the English changed and the Spanish did not: "
                           f"{_change(note.text, en.body) or 'the comment was edited by hand'}. Update the "
                           "Spanish, or say --no-change-needed")
        else:
            flags = frozenset(f for f, on in (("same", same), ("order", order)) if on)
            edits.append(_note_edit(src, en, es, now, flags, english in PAGES))
            done.append(f"accepted: {es.name}" + (
                f"\n    the English changed: {_change(note.text, en.body)}\n    the Spanish now says: {es.body}"
                if note and note.text != en.body else ""))
    if not refused:
        (viewer / spanish).write_text(_edited(src, edits))
    return ([] if refused else done), refused
