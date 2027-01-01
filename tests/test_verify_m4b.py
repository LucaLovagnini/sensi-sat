"""scripts/verify_m4b.py, without the network: how it judges a DOI."""

import copy
import io
import json
import sys
import urllib.error

import pytest

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import verify_m4b  # noqa: E402

CROSSREF = {"message": {"author": [{"family": "Brown"}, {"family": "Brumby"}], "title": ["Dynamic World, a map"],
                        "issued": {"date-parts": [[2022, 6, 9]]}}}
DATACITE = {"data": {"attributes": {"creators": [{"name": "Marconcini, Mattia"}], "publicationYear": 2026,
                                    "titles": [{"title": "World Settlement Footprint"}]}}}
URL = "https://doi.org/10.1/abc"


def _registries(monkeypatch, answers: dict) -> list[str]:
    """Stand in for the two registries: a record to give, or the code of an error."""
    asked = []

    def urlopen(request, timeout):
        host = request.full_url.split("/")[2].split(".")[1]
        asked.append(host)
        answer = answers[host]
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "", {}, None)
        return io.BytesIO(json.dumps(answer).encode())
    monkeypatch.setattr(verify_m4b.urllib.request, "urlopen", urlopen)
    return asked


@pytest.mark.parametrize("answers, asked, ok, note", [
    ({"crossref": CROSSREF}, ["crossref"], True, "registered as Brown 2022, Dynamic World, a map (Crossref); landing page not opened"),
    ({"crossref": 404, "datacite": DATACITE}, ["crossref", "datacite"], False, "not what the page cites"),
    ({"crossref": 404, "datacite": 404}, ["crossref", "datacite"], False, "in neither"),
    # Out of order is not "not registered", and must not be taken for it.
    ({"crossref": 503}, ["crossref"], False, "Crossref: 503"),
    ({"crossref": {"message": {}}}, ["crossref"], False, "Crossref: KeyError"),
])
def test_a_doi_is_judged_by_its_registry(monkeypatch, answers, asked, ok, note):
    seen = _registries(monkeypatch, answers)
    page = f'<table><tr><td>Google; cite <a href="{URL}">Brown et&nbsp;al. (2022)</a></td></tr></table>'
    good, said = verify_m4b.check_doi(URL, [page, "<p>another page, without the link</p>"])
    assert (good, seen) == (ok, asked) and note in said


def _changed(record: dict, path: list, value) -> dict:
    record = copy.deepcopy(record)
    place = record
    for step in path[:-1]:
        place = place[step]
    place[path[-1]] = value
    return record


@pytest.mark.parametrize("value", [None, "", " ", 7, ["a"], {}])
@pytest.mark.parametrize("registry, path, reason", [
    ("crossref", ["message", "title", 0], "no title"), ("crossref", ["message", "author", 0, "family"], "no first author"),
    ("crossref", ["message", "issued", "date-parts", 0, 0], "no year"),
    ("datacite", ["data", "attributes", "titles", 0, "title"], "no title"),
    ("datacite", ["data", "attributes", "creators", 0, "name"], "no first author"),
    ("datacite", ["data", "attributes", "publicationYear"], "no year")])
def test_a_record_without_what_is_asked_of_it_fails_and_says_why(registry, path, reason, value, monkeypatch):
    """An empty name is in every text, so it would pass on any page."""
    record = _changed({"crossref": CROSSREF, "datacite": DATACITE}[registry], path, value)
    _registries(monkeypatch, {"crossref": 404, registry: record})
    good, said = verify_m4b.check_doi(URL, [f'<p>Brown, Marconcini 2022 2026 None <a href="{URL}">x</a></p>'])
    assert good is False and f"the record has {reason}" in said, said


ROW = f'<tr><td>DLR; cite <a href="{URL}">Marconcini et&nbsp;al. (2021)</a></td></tr>'
REFERENCE = f'<li>By the method of Olofsson (2014), <cite>Good\n practices</cite>, <a href="{URL}">doi:10.1/abc</a>.</li>'
ELSEWHERE = "<p>Marconcini (2020), Olofsson (2014), Outlining where humans live, Other practices</p>"


@pytest.mark.parametrize("block, found, meant", [
    (ROW, ("Marconcini", "2021", "Current trends"), True),
    (ROW, ("Marconcini", "2020", "Outlining where humans live"), False),       # another paper of the first author
    (ROW, ("Brown", "2021", "Current trends"), False),
    (REFERENCE, ("Olofsson", "2014", "Good practices"), True),
    (REFERENCE, ("Olofsson", "2014", "Other practices"), False),               # the same author and year
    (REFERENCE, ("Olofsson", "2014", "practices"), False),                     # one title inside the other
    (REFERENCE, ("Olofsson", "2014", "Good practices for more"), False),
    (REFERENCE, ("Olofsson", "2014", " GOOD Practices"), True),                # the registry's capitals and spaces
    (f"<!-- {ROW} -->", ("Marconcini", "2021", "Current trends"), False),
])
def test_the_publication_must_be_the_one_cited_beside_the_link(block, found, meant):
    """What another row or a comment says does not count."""
    assert verify_m4b.cites(block + ELSEWHERE, URL, verify_m4b.Publication(*found)) == meant


@pytest.mark.parametrize("outside", [f'<div>Somebody (1999), <a href="{URL}">doi</a></div>', f"<a href='{URL}'>doi</a>",
                                     f'<h2><a href="{URL}">doi</a></h2>', f'<map><area href="{URL}"></map>'])
def test_a_link_that_no_citation_goes_with_fails_beside_a_good_one(outside):
    """It was not looked at, because the good citation answered for it."""
    found = verify_m4b.Publication("Marconcini", "2021", "Current trends")
    assert verify_m4b.cites(ROW + ROW, URL, found)
    for page in (outside, ROW + outside, outside + ROW):
        assert not verify_m4b.cites(page, URL, found)
    assert verify_m4b.cites(f"{ROW}<!-- {outside} -->", URL, found)


@pytest.mark.parametrize("quoted", ['"{}"', "'{}'", "{}"])
def test_a_link_counts_however_it_is_quoted(quoted, monkeypatch):
    """The list of links and the search for the row around one read the page alike."""
    row = ROW.replace(f'"{URL}"', quoted.format(URL))
    assert verify_m4b.external_links(row) == {URL}
    assert verify_m4b.cites(row, URL, verify_m4b.Publication("Marconcini", "2021", "Current trends"))
    _registries(monkeypatch, {"crossref": CROSSREF})
    assert verify_m4b.check_doi(URL, [row])[0] is False                       # Brown, and not Marconcini
    assert verify_m4b.external_links(f"<!-- {row} -->") == set()


OTHER = "https://doi.org/10.1/other"
FIRST, SECOND = ("Olofsson", "2014", "Good practices"), ("Stehman", "2014", "Estimating area")


@pytest.mark.parametrize("block", [
    '<li>Olofsson (2014), <cite>Good practices</cite>, <a href="{}">doi</a>, and Stehman (2014), '
    '<cite>Estimating area</cite>, <a href="{}">doi</a>.</li>',
    '<p>See <a href="{}">Olofsson (2014)</a> and <a href="{}">Stehman (2014)</a>.</p>'])
def test_two_publications_in_one_reference_are_told_apart(block):
    first, second = verify_m4b.Publication(*FIRST), verify_m4b.Publication(*SECOND)
    right, swapped = block.format(URL, OTHER), block.format(OTHER, URL)
    assert verify_m4b.cites(right, URL, first) and verify_m4b.cites(right, OTHER, second)
    assert not verify_m4b.cites(swapped, URL, first) and not verify_m4b.cites(swapped, OTHER, second)


def test_a_link_that_is_no_doi_does_not_cut_a_citation():
    page = f'<tr><td>Uhl (2023): <a href="https://example.org/">article</a>, data at <a href="{URL}">doi:10.1/abc</a></td></tr>'
    assert verify_m4b.cites(page, URL, verify_m4b.Publication("Uhl", "2023", "HISDAC-ES"))


@pytest.mark.parametrize("author, year, says, meant", [
    ("He", "2009", "He (2009)", True), ("He", "2009", "The data (2009)", False), ("He", "2009", "he (2009)", False),
    ("He", "2009", "He, no. 120093", False), ("O.Neil", "2009", "O-Neil (2009)", False), ("Royé", "2009", "Royé, 2009", True)])
def test_a_name_and_a_year_are_whole_words(author, year, says, meant):
    page = f'<p>{says}: <a href="{URL}">doi</a></p>'
    assert verify_m4b.cites(page, URL, verify_m4b.Publication(author, year, "A title")) == meant


def test_the_tracker_has_an_expectation_of_its_own():
    """Its row says "WSF Tracker" and the registry "World Settlement Footprint"."""
    (doi, (words, title)), = verify_m4b.EXPECTED.items()
    url = f"https://doi.org/{doi}"
    page = (ROOT / "viewer" / "about-the-data.html").read_text()
    found = verify_m4b.Publication("Marconcini", "2026", title)
    assert verify_m4b.cites(page, url, found)
    assert not verify_m4b.cites(page, url, found._replace(title="World Settlement Footprint 2015"))
    assert not verify_m4b.cites(page.replace(f'{words}</a>', "the dataset</a>").replace(f"<td>{words}</td>", "<td></td>"), url, found)


@pytest.mark.parametrize("url, doi", [
    ("https://doi.org/10.1/abc", True), ("http://dx.doi.org/10.1/abc", True),
    ("https://doi.org/", False), ("https://doi.org.example.com/10.1/abc", False), ("https://example.org/10.1/abc", False)])
def test_only_a_doi_is_asked_of_the_registries(url, doi):
    assert bool(verify_m4b.DOI.fullmatch(url)) == doi
