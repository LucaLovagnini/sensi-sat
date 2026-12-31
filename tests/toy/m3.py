"""A small country to judge: the register of the toy archipelago for the accuracy assessment (M3).

The assessment asks of squares of 30 m, three by three of the shared 10 m pixels, whether the
photographs show what the map says. So the outlines here are whole pixels of Gran Canaria's grid,
in threes, and the number of squares of each class can be counted in this list.
"""

from __future__ import annotations

from types import SimpleNamespace

from pyproj import Transformer

from sensisat import layers
from sensisat.catalog import _slug
from sensisat.raster import write_cog

from .make import LAND, Patch, _zip, bounds, register_file

GC = "Gran Canaria"

OLD = Patch(42, 60, 42, 60)                  # 1970: 6 x 6 = 36 squares
NEW = Patch(42, 51, 90, 99)                  # 2018: 3 x 3 = 9
UNDATED = Patch(42, 48, 120, 126)            # a date without a year: 2 x 2 = 4
FUTURE = Patch(42, 45, 150, 153)             # 2026, after the photographs: 1, and in no class
MIXED_OLD, MIXED_NEW = Patch(90, 93, 42, 44), Patch(90, 93, 44, 45)      # 1980 and 2020 in one square
BUILDINGS = [(OLD, "1970-01-01"), (NEW, "2018-01-01"), (UNDATED, "--01-01"), (FUTURE, "2026-01-01"),
             (MIXED_OLD, "1980-01-01"), (MIXED_NEW, "2020-01-01")]

#: On each of the other two islands, one building of 1990: 2 x 2 squares.
OTHERS = Patch(42, 48, 42, 48)

LAND_SQUARES = LAND[GC].pixels // 9          # 60 x 60
#: The oldest building of a square gives its class, so the mixed one is of before 2015.
SQUARES = {"built_before_2015": 36 + 1, "new_2015_2024": 9, "undated": 4,
           "not_built": LAND_SQUARES - 36 - 1 - 9 - 4 - 1}


def outline(patch: Patch, island: str = GC) -> str:
    """The corners of a patch in the register's metres. Its rows and columns may have decimals:
    Patch(9.1, 9.4, 5.1, 5.4) is a building of 3 m, inside one quarter of one pixel."""
    west, south, east, north = bounds(island, patch)
    to_metres = Transformer.from_crs("EPSG:4326", "EPSG:32628", always_xy=True).transform
    corners = [(west, south), (east, south), (east, north), (west, north), (west, south)]
    return " ".join(f"{x:.4f} {y:.4f}" for x, y in (to_metres(lon, lat) for lon, lat in corners))


def register_of(outlines: list[tuple[str, str]]) -> bytes:
    """The register's file for these (corners, date)."""
    empty = register_file([])
    features = "".join(f"""
  <gml:featureMember><bu-ext2d:Building gml:id="ES.SDGC.BU.{i}">
    <bu-core2d:beginning>{date}T00:00:00</bu-core2d:beginning>
    <bu-ext2d:geometry><gml:Surface gml:id="S{i}" srsName="urn:ogc:def:crs:EPSG::32628"><gml:patches><gml:PolygonPatch>
      <gml:exterior><gml:LinearRing><gml:posList srsDimension="2">{corners}</gml:posList></gml:LinearRing></gml:exterior>
    </gml:PolygonPatch></gml:patches></gml:Surface></bu-ext2d:geometry>
  </bu-ext2d:Building></gml:featureMember>""" for i, (corners, date) in enumerate(outlines))
    end = "\n</gml:FeatureCollection>"
    return empty.replace(end, features + end).encode("latin-1")


def register(toy: SimpleNamespace, more: list[tuple[str, str]] = ()) -> None:
    """Put the buildings above, and `more`, in the register. The other islands get one each."""
    outlines = [(outline(patch), date) for patch, date in BUILDINGS] + list(more)
    towns = {"35001": outlines, "38048": outlines[:1],        # two town halls on Gran Canaria
             "35024": [(outline(OTHERS, island), "1990-01-01") for island in ("Lanzarote", "La Graciosa")]}
    for url in toy.server.files:
        if (code := url[-9:-4]) in towns:
            toy.server.files[url] = _zip({f"A.ES.SDGC.BU.{code}.building.gml": register_of(towns[code])})


def publish(toy: SimpleNamespace, island: str = GC) -> None:
    """Build the 5 m layer of one island and put its file where the scripts read it."""
    built = layers.build("buildings-dated", island)
    write_cog(toy.processed / "buildings-dated" / f"{_slug(island)}.tif", built.data, built.transform, built.crs)


def build(toy: SimpleNamespace, more: list[tuple[str, str]] = ()) -> None:
    register(toy, more)
    publish(toy)
