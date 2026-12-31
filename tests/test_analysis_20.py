"""Analysis 20, what the dates in the property register are, read from its files as text."""

from __future__ import annotations

import io
import zipfile

import pytest
from toy import more

SCRIPT = "analysis_20_cadastre_date_validity.py"


def record(begin: str, end: str, version: int | None, use: str | None, condition: str = "functional") -> str:
    life = f"<bu-core2d:beginLifespanVersion>{version}-03-02T00:00:00</bu-core2d:beginLifespanVersion>" if version else ""
    used = f"<bu-ext2d:currentUse>{use}</bu-ext2d:currentUse>" if use else ""
    return f"""<gml:featureMember><bu-ext2d:Building gml:id="ES.SDGC.BU.1">{life}
      <bu-core2d:conditionOfConstruction>{condition}</bu-core2d:conditionOfConstruction>
      <bu-core2d:dateOfConstruction><bu-core2d:DateOfEvent>
        <bu-core2d:beginning>{begin}T00:00:00</bu-core2d:beginning><bu-core2d:end>{end}T00:00:00</bu-core2d:end>
      </bu-core2d:DateOfEvent></bu-core2d:dateOfConstruction>{used}
      <bu-ext2d:officialArea><bu-ext2d:value uom="m2">120</bu-ext2d:value></bu-ext2d:officialArea>
    </bu-ext2d:Building></gml:featureMember>"""


#: Eleven buildings: ten with a year, in nine different years.
FIRST = [
    record("1960-01-01", "1983-01-01", 2005, "1_residential"),              # its units are 23 years apart
    record("1960-01-01", "1960-01-01", 2005, "1_residential"),
    record("2019-01-01", "2019-01-01", 2005, "1_residential"),              # a record 14 years older than it
    record("2017-01-01", "2017-01-01", 2017, "1_residential"),              # entered the year it was built
    record("2020-01-01", "2020-01-01", 2010, "1_residential", "ruin"),      # and one 10 years older
]
SECOND = [
    record("1975-06-01", "2020-01-01", 2004, "1_residential"),              # 45 years, and not on 1 January
    record("--01-01", "--01-01", 2004, "2_agriculture"),                    # no year
    record("1900-01-01", "1950-01-01", None, "1_residential"),              # 50 years, and no version
    record("1961-01-01", "1961-01-01", 2005, "2_agriculture"),
    record("2000-01-01", "1990-01-01", 2005, "1_residential"),              # the wrong way round
    record("1930-01-01", "1930-01-01", 2005, None),
]


@pytest.fixture
def feeds(toy):
    folder = toy.raw / "catastro"
    folder.mkdir()
    for code, records in (("35001", FIRST), ("38048", SECOND)):
        name = f"A.ES.SDGC.BU.{code}"
        (folder / f"{name}.zip").write_bytes(more.zipped({f"{name}.building.gml": "".join(records)}))
    return toy


def test_the_end_is_the_newest_unit_and_not_the_end_of_the_works(feeds):
    """Four of ten have two dates, three of them in order: gaps of -10, 23, 45 and 50 years."""
    said = feeds.run(SCRIPT, "--all").said
    assert "11 buildings, 10 with a construction year (90.91 %)" in said
    test = said.split("TEST 2")[1]
    assert more.after(test, "beginning != end          :", "of", "(") == [4, 10, 40]
    assert more.after(test, "date is not 1 January     :", "(") == [1, 10]
    assert more.after(test, "LATER than beginning in", "of", "(") == [3, 4, 75]
    assert more.after(test, "median", "90th pct", "max") == [45, 50, 50]


def test_a_record_older_than_its_building(feeds):
    """Nine have both dates; the ones of 2019 and 2020 stand on records of 2005 and 2010."""
    said = feeds.run(SCRIPT, "--all").said.split("TEST 1")[1]
    assert more.after(said, "both fields:", "record version:", "(") == [9, 2, 22.22]
    assert more.after(said, "class M3 tested:\n", "of", "(") == [2, 3, 66.7]
    assert more.after(said, "beyond the claimed build:") == [10]


def test_the_commonest_years(feeds):
    """Two buildings of 1960 against a mean of (0 + 1) / 2 beside it: 4 times. The eight commonest
    years hold nine of the ten; 1930, read last, is the one left out."""
    said = feeds.run(SCRIPT, "--all").said.split("TEST 3")[1]
    assert more.after(said, "the eight commonest years hold") == [90]
    assert more.row(said, "1960") == [2, 20, 4]
    assert more.row(said, "1961") == [1, 10, 1]
    assert more.row(said, "2019") == [1, 10, 2]                      # 1 / ((0 + 1) / 2)
    assert more.row(said, "1900") == [1, 10, 2]                      # nothing beside it: as if there were half a one
    assert "      1930" not in said


def test_by_the_use_of_the_building(feeds):
    """Agriculture: one of two has a year, and it is one of the common ones. No use recorded: the
    year is 1930, which is not."""
    said = feeds.run(SCRIPT, "--all").said.split("TEST 4")[1]
    assert more.row(said, "1_residential") == [8, 100, 100]
    assert more.row(said, "2_agriculture") == [2, 50, 100]
    assert more.row(said, "None") == [1, 100, 0]
    assert "condition: {'functional': 10, 'ruin': 1}" in said


def test_a_sample_says_how_much_it_read(feeds):
    said = feeds.run(SCRIPT, "--n", "1").said
    assert "Reading 1 municipality feeds" in said and "5 buildings, 5 with a construction year" in said
    assert "Reading 2 municipality feeds" in feeds.run(SCRIPT).said
    folder = feeds.raw / "catastro"
    (folder / "A.ES.SDGC.BU.35024.zip").write_bytes((folder / "A.ES.SDGC.BU.38048.zip").read_bytes())
    assert "Reading 2 municipality feeds" in feeds.run(SCRIPT, "--n", "2").said
    assert "Reading 3 municipality feeds" in feeds.run(SCRIPT, "--n", "1", "--all").said


def test_a_date_that_nobody_wrote_twice(feeds):
    """Only the houses of 1960 and 2017: no gap, no old record, nothing to divide by."""
    for path, records in zip(sorted((feeds.raw / "catastro").glob("*.zip")), (FIRST[1:2], FIRST[3:4]), strict=True):
        with zipfile.ZipFile(path) as archive:
            name = archive.namelist()[0]
        path.write_bytes(more.zipped({name: records[0]}))
    said = feeds.run(SCRIPT).said
    assert "end is LATER" not in said and "median age" not in said
    assert more.after(said, "2016 or later — the class M3 tested:\n", "of") == [0, 1]


def damaged() -> bytes:
    """A compressed file whose first bytes are not what a compressed file begins with."""
    out, name = io.BytesIO(), "A.ES.SDGC.BU.38048.building.gml"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, "".join(SECOND))
    content = bytearray(out.getvalue())
    content[30 + len(name)] = 0xFF                              # after the header of 30 bytes and the name
    return bytes(content)


@pytest.mark.parametrize("content", [b"PK and then nothing", damaged(),
                                     more.zipped({"A.ES.SDGC.BU.38048.otherconstruction.gml": ""}),
                                     more.zipped({"A.ES.SDGC.BU.38048.building.gml": "<gml:FeatureCollection/>"})],
                         ids=["no archive", "damaged", "no file of buildings", "no building in it"])
def test_a_municipality_that_cannot_be_read_stops_it(feeds, content):
    """Left out without a word, its buildings would be missing from every share."""
    (feeds.raw / "catastro" / "A.ES.SDGC.BU.38048.zip").write_bytes(content)
    with pytest.raises(ValueError, match="38048.zip holds no buildings that can be read"):
        feeds.run(SCRIPT, "--all")
