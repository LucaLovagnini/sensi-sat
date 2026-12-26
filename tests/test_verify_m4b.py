"""scripts/verify_m4b.py, without the network: how it judges a DOI."""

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
    ({"crossref": CROSSREF}, ["crossref"], True, "Crossref: Brown"),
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


ROW = f'<tr><td>DLR; cite <a href="{URL}">Marconcini et&nbsp;al. (2021)</a></td></tr>'
REFERENCE = f'<li>By the method of Olofsson (2014), <cite>Good\n practices</cite>, <a href="{URL}">doi:10.1/abc</a>.</li>'
ELSEWHERE = "<p>Marconcini (2020), Olofsson (2014), Outlining where humans live, Other practices</p>"


@pytest.mark.parametrize("block, found, meant", [
    (ROW, ("Marconcini", "2021", "Current trends"), True),
    (ROW, ("Marconcini", "2020", "Outlining where humans live"), False),       # another paper of the first author
    (ROW, ("Brown", "2021", "Current trends"), False),
    (REFERENCE, ("Olofsson", "2014", "Good practices"), True),
    (REFERENCE, ("Olofsson", "2014", "Other practices"), False),               # the same author and year
    (f"<!-- {ROW} -->", ("Marconcini", "2021", "Current trends"), False),
])
def test_the_publication_must_be_the_one_cited_beside_the_link(block, found, meant):
    """What another row or a comment says does not count."""
    assert verify_m4b.cites(block + ELSEWHERE, URL, verify_m4b.Publication(*found)) == meant


@pytest.mark.parametrize("quoted", ['"{}"', "'{}'", "{}"])
def test_a_link_counts_however_it_is_quoted(quoted, monkeypatch):
    """The list of links and the search for the row around one read the page alike."""
    row = ROW.replace(f'"{URL}"', quoted.format(URL))
    assert verify_m4b.external_links(row) == {URL}
    assert verify_m4b.cites(row, URL, verify_m4b.Publication("Marconcini", "2021", "Current trends"))
    _registries(monkeypatch, {"crossref": CROSSREF})
    assert verify_m4b.check_doi(URL, [row])[0] is False                       # Brown, and not Marconcini
    assert verify_m4b.external_links(f"<!-- {row} -->") == set()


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
