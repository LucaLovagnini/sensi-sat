"""Check M4b — the public "about the data" page — against what the plan promised.

    python scripts/verify_m4b.py

The same shape as `verify_m2.py` and `verify_m4c.py`: one line per requirement,
PASS or FAIL, with what was found. Three kinds of check:

  * every promised TOPIC is present — the plan's M4b list, as phrases the page must
    contain (a topic is a thing a reader is told, so the check is for the telling,
    not for a heading);
  * every EXTERNAL LINK resolves — an `href` that 404s is a promise the page breaks
    in front of the reader. The repository link is expected to fail until the
    going-public checklist's step 9 (the settings click), and this is the one check
    that can see the result of that click, so it runs afterwards too. A DOI is the one
    kind of link that is NOT opened: doi.org refuses automated visits. It is looked up in
    its registry instead, and must be the publication that the page cites there;
  * the ACCURACY section carries measured figures, not the "not yet measured"
    placeholder it shipped with.

M4c's figure gate covers "every number is accounted for"; this covers "every
promised topic is there". Neither substitutes for the other.
"""

from __future__ import annotations

import html as entities
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat.config import ROOT  # noqa: E402

PAGE = ROOT / "viewer" / "about-the-data.html"
PAGE_ES = ROOT / "viewer" / "es" / "about-the-data.html"
MAPS = (ROOT / "viewer" / "index.html", ROOT / "viewer" / "es" / "index.html")
HOW_IT_WORKS = ROOT / "viewer" / "how-it-works.html"
results: list[tuple[str, bool, str]] = []


def report(name: str, ok: bool, what: str) -> None:
    results.append((name, ok, what))
    print(f"  {'PASS' if ok else 'FAIL':4s}  {name:<28} {what}")


#: The plan's M4b list. Each requirement is met when EVERY phrase in its tuple
#: appears in the page text (tags removed, case-insensitive). Phrases are chosen to
#: be the substance of the point, not a heading someone could keep while gutting it.
TOPICS: dict[str, tuple[str, ...]] = {
    "ladder of definitions": ("CORINE", "WSF Evolution", "Imperviousness", "Impervious Built-Up", "GHSL", "cadastre"),
    "extent vs surface": ("extent", "surface", "Fuerteventura", "Gran Canaria"),
    "the 2015/2016 seam": ("2016", "nothing was demolished", "do not add"),
    "the undated class": ("no year", "own colour"),
    "pre-1980 buckets": ("1980", "1900", "round year"),
    "growth-only encoding": ("disappear", "loss"),
    "greenhouses": ("greenhouse", "separately"),
    "per-island quality": ("La Gomera", "El Hierro"),
    "accuracy with interval": ("times in 100", "±"),
    "licences and attribution": ("licence", "CC BY 4.0", "attribution"),
    "how to cite": ("How to cite", "accessed [date]", "Lovagnini"),
    "link to the scripts": ("github.com/LucaLovagnini/sensi-sat",),
    "get the data": ("Get the data", "GeoTIFF", "STAC catalogue", "QGIS"),
    "who maintains it": ("maintained by Luca Lovagnini",),
    "how to report an error": ("Found an error? Tell us", "The report is public"),
}
#: The Spanish page: the same topics, in the words a reader of it meets. That it says what
#: the English says is checked text by text (sensisat/translation.py); this only asks that
#: nothing promised is missing.
TOPICS_ES: dict[str, tuple[str, ...]] = {
    "ladder of definitions": ("CORINE", "WSF Evolution", "Imperviousness", "Impervious Built-Up", "GHSL", "Catastro"),
    "extent vs surface": ("extensión", "superficie cubierta", "Fuerteventura", "Gran Canaria"),
    "the 2015/2016 seam": ("2016", "no se demolió nada", "no sume"),
    "the undated class": ("sin año", "su propio color"),
    "pre-1980 buckets": ("1980", "1900", "año redondo"),
    "growth-only encoding": ("desaparece", "pérdida"),
    "greenhouses": ("invernadero", "aparte"),
    "per-island quality": ("La Gomera", "El Hierro"),
    "accuracy with interval": ("de cada 100", "±"),
    "licences and attribution": ("licencia", "CC BY 4.0", "atribución"),
    "how to cite": ("Cómo citar", "consultado el [fecha]", "Lovagnini"),
    "link to the scripts": ("github.com/LucaLovagnini/sensi-sat",),
    "get the data": ("Descargar los datos", "GeoTIFF", "catálogo STAC", "QGIS"),
    "who maintains it": ("mantenido por Luca Lovagnini",),
    "how to report an error": ("¿Ha encontrado un error? Avísenos", "El aviso es público"),
}
PLACEHOLDERS = ("not yet measured", "TODO", "TBD", "lorem")


def page_text(html: str) -> str:
    """What a reader sees. Comments go first, because on a Spanish page they hold the
    English, then script and style bodies: a phrase in any of them is not told to a reader."""
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    html = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1\s*>", " ", html)
    return re.sub(r"\s+", " ", entities.unescape(re.sub(r"<[^>]+>", " ", html)))


#: An external href attribute, double-, single- or un-quoted. The look-behind keeps
#: `data-href` and similar out: only a real href is a link a reader can follow.
HREF = re.compile(r"""(?<![\w-])href\s*=\s*(?:(["'])(https?://.+?)\1|(https?://[^\s"'<>`=]+))""", re.I)


def _addresses(html: str) -> list[str]:
    """The address of each link to another site, in order, however the attribute is quoted.
    One in a comment is no link."""
    return [m.group(2) or m.group(3) for m in HREF.finditer(re.sub(r"(?s)<!--.*?-->", " ", html))]


def external_links(html: str) -> set[str]:
    return set(_addresses(html))


def resolves(url: str, timeout: float = 10) -> tuple[bool, str]:
    """Does the page open, with its certificate checked? No site is excepted.

    A certificate that a browser accepts and this refuses is usually a chain with a piece
    missing. land.copernicus.eu was refused in December 2026 (issue #39) and passes now. Its
    certificate comes from a root newer than Python's list of roots, so Python accepts it
    only because the server also sends a certificate that ties the new root to an old one.
    `openssl s_client -connect <host>:443 -showcerts` shows what a server sends.
    """
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "sensisat-verify-m4b/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status < 400, str(r.status)
    except urllib.error.HTTPError as e:
        return False, str(e.code)
    except Exception as e:  # DNS, TLS, timeout — all "the reader cannot get there"
        return False, type(e).__name__


#: A DOI is the permanent address of a publication, and doi.org sends the reader on to it.
DOI = re.compile(r"https?://(?:dx\.)?doi\.org/(10\..+)", re.I)


class Publication(NamedTuple):
    author: str     # the family name of the first one
    year: str
    title: str


def _publication(author, year, title) -> Publication:
    """What a registry answered, once it is what it should be. An empty name must not pass:
    it is found in every text."""
    for what, value in (("first author", author), ("title", title)):
        if not (isinstance(value, str) and value.strip()):
            raise ValueError(f"the record has no {what} in words, but {value!r}")
    if not re.fullmatch(r"\d{4}", str(year)):
        raise ValueError(f"the record has no year, but {year!r}")
    return Publication(author.strip(), str(year), title.strip())


def _from_crossref(record: dict) -> Publication:
    work = record["message"]
    return _publication(work["author"][0]["family"], work["issued"]["date-parts"][0][0], work["title"][0])


def _from_datacite(record: dict) -> Publication:
    work = record["data"]["attributes"]
    name = work["creators"][0]["name"]                  # "Family, Given"
    return _publication(name.split(",")[0] if isinstance(name, str) else name, work["publicationYear"],
                        work["titles"][0]["title"])


#: The two registries that hold ours.
REGISTRIES = {"Crossref": ("https://api.crossref.org/works/", _from_crossref),
              "DataCite": ("https://api.datacite.org/dois/", _from_datacite)}
#: A row that names its publication neither by author and year nor by title: what the row says
#: instead, and the title that the registry must then give.
EXPECTED = {"10.5281/zenodo.20424536": ("WSF Tracker", "World Settlement Footprint")}


def registered(doi: str, timeout: float = 20) -> tuple[Publication | None, str]:
    """(the publication, its registry) of a DOI, or (None, why not).

    From the registry and not from doi.org, which answers every program with a puzzle for
    browsers (403, seen 2026-12-26): a good DOI and a mistyped one then look the same. A
    registry answers 404 for a DOI that it does not hold, and only then is the next one asked.
    """
    for registry, (address, read) in REGISTRIES.items():
        req = urllib.request.Request(address + urllib.parse.quote(doi), headers={"User-Agent": "sensisat-verify-m4b/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return read(json.load(r)), registry
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return None, f"{registry}: {e.code}"
        except ValueError as e:                 # a record without what is asked of it, or no JSON
            return None, f"{registry}: {e}"
        except Exception as e:                  # no connection, or an answer of another shape
            return None, f"{registry}: {type(e).__name__}"
    return None, "in neither Crossref nor DataCite"


def _says(text: str, words: str, flags: int = 0) -> bool:
    """Whole words: "He" is not in "the", nor 2009 in 120093."""
    return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text, flags) is not None


def _citations(html: str, url: str) -> Iterator[str]:
    """What the page says of this DOI: its row, reference or paragraph, from the DOI before it,
    if there is one, to the end of its own link."""
    for block in re.finditer(r"(?s)<(tr|li|p)\b.*?</\1>", re.sub(r"(?s)<!--.*?-->", " ", html)):
        start = 0
        for link in re.finditer(r"(?is)<a\b.*?</a>", block.group()):
            dois = set(filter(DOI.fullmatch, external_links(link.group())))
            if url in dois:
                yield block.group()[start:link.end()]
            start = link.end() if dois else start


def cites(html: str, url: str, found: Publication) -> bool:
    """Is this the publication that the page means? A mistyped DOI can be somebody else's, or
    another paper by the same author.

    Asked of each citation of this DOI, and of nothing else on the page. One that gives a
    title (in <cite>, the last one before the link) must give this one, whole: a part of it can
    be the title of another paper. Only capitals and line ends may differ. The others must name
    the first author and the year. What stays unseen is another paper of the same author and
    year, in a citation that gives no title.

    A link outside a row, a reference or a paragraph has no citation that can be read, so with
    one on the page the answer is no, whatever the others say.
    """
    def plain(title: str) -> str:
        return " ".join(title.split()).casefold()

    def meant(citation: str) -> bool:
        text, titles = page_text(citation), re.findall(r"(?is)<cite\b[^>]*>(.*?)</cite>", citation)
        words, title = EXPECTED.get(DOI.fullmatch(url).group(1), (None, None))
        if words:
            return _says(text, words) and found.title == title
        if titles:
            return plain(page_text(titles[-1])) == plain(found.title)
        return _says(text, found.author) and _says(text, found.year)
    citations = list(_citations(html, url))
    return bool(citations) and len(citations) == _addresses(html).count(url) and all(map(meant, citations))


def check_doi(url: str, pages: list[str]) -> tuple[bool, str]:
    found, note = registered(DOI.fullmatch(url).group(1))
    if found is None:
        return False, note
    wrong = [p for p in pages if url in external_links(p) and not cites(p, url, found)]
    return not wrong, (f"registered as {found.author} {found.year}, {found.title[:60]} ({note})"
                       + ("; not what the page cites there, or a link outside a row, a list item or a paragraph" if wrong else "; landing page not opened"))


def main() -> int:
    print("M4b — the public page: promised topics, working links, real figures\n")
    html = PAGE.read_text()
    text = page_text(html)
    low = text.lower()

    for topic, phrases in TOPICS.items():
        missing = [p for p in phrases if p.lower() not in low]
        report(topic, not missing, "present" if not missing else f"missing: {', '.join(missing)}")

    spanish = page_text(PAGE_ES.read_text())
    for topic, phrases in TOPICS_ES.items():
        missing = [p for p in phrases if p.lower() not in spanish.lower()]
        report(f"{topic} (es)", not missing, "present" if not missing else f"missing: {', '.join(missing)}")

    # whole words, case-sensitive: "Todoque" is a town on La Palma, not a TODO
    found = [p for p in PLACEHOLDERS if re.search(rf"\b{re.escape(p)}\b", f"{text} {spanish}")]
    report("no placeholders", not found, "none" if not found else f"found: {', '.join(found)}")

    # The page on how SensiSat works makes no promise of M4b's, but its links must open too.
    pages = [html, *(p.read_text() for p in (PAGE_ES, HOW_IT_WORKS, *MAPS))]
    links = sorted(set().union(*map(external_links, pages)))
    for url in links:
        ok, status = check_doi(url, pages) if DOI.fullmatch(url) else resolves(url)
        note = status
        if not ok and "github.com/LucaLovagnini/sensi-sat" in url:
            note += "  (expected until the repository is public — checklist step 9)"
        if not ok and url.startswith("https://sensisat.org/"):
            note += "  (expected until a page added here is released)"
        report("link " + re.sub(r"^https?://", "", url)[:20], ok, f"{note}  {url}")

    if any(map(DOI.fullmatch, links)):
        print("\n  A DOI that passes is registered, as the publication that the page cites. doi.org itself"
              "\n  refuses automated visits, so the page behind it was not opened: try one in a browser.")

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    if failed:
        print("  failing: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
