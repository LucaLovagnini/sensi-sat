"""scripts/verify_m4b.py, without the network: how it judges a DOI."""

import io
import json
import sys
import urllib.error

import pytest

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import verify_m4b  # noqa: E402

CROSSREF = {"message": {"author": [{"family": "Brown"}, {"family": "Brumby"}], "title": ["Dynamic World, a map"]}}
DATACITE = {"data": {"attributes": {"creators": [{"name": "Marconcini, Mattia"}], "titles": [{"title": "World Settlement Footprint"}]}}}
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
    ({"crossref": 404, "datacite": DATACITE}, ["crossref", "datacite"], False, "does not cite this"),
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


def test_the_publication_must_be_the_one_the_page_means():
    row = '<tr><td>{}</td><td><a href="URL">WSF Tracker</a></td></tr>'.replace("URL", URL)
    assert verify_m4b.cites(row.format("Marconcini"), URL, "Marconcini", "A title")
    # The author on another row, or in a comment, says nothing about this link.
    assert not verify_m4b.cites("<tr><td>Marconcini</td></tr>" + row.format("DLR"), URL, "Marconcini", "A title")
    assert not verify_m4b.cites("<!-- Marconcini -->" + row.format("DLR"), URL, "Marconcini", "A title")
    assert verify_m4b.cites("<p>World Settlement Footprint</p>" + row.format("DLR"), URL, "Marconcini", "World Settlement Footprint")


@pytest.mark.parametrize("url, doi", [
    ("https://doi.org/10.1/abc", True), ("http://dx.doi.org/10.1/abc", True),
    ("https://doi.org/", False), ("https://doi.org.example.com/10.1/abc", False), ("https://example.org/10.1/abc", False)])
def test_only_a_doi_is_asked_of_the_registries(url, doi):
    assert bool(verify_m4b.DOI.fullmatch(url)) == doi
