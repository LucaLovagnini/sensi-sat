"""Writes the toy archipelago, and says what is in it.

**The islands** keep real names, because the package looks everything up by name, and get boxes
of about 2 km. Each sits where something real goes wrong:

- Gran Canaria on 28.0 N, where two tiles of the World Settlement Footprint (WSF, satellite
  maps of built-up land) meet;
- Lanzarote on 29.09958 N, where two tiles of GHSL (built surface since 1975) meet;
- La Graciosa in the corner of Lanzarote's box, as in reality: the same town hall, the same
  crop map, and no protected area that can serve as a check.

**What stands on them** is a list of rectangles, given in rows and columns of the island's own
10 m grid: `Patch(rows, columns)`. So the area of each is known without the package: `km2`
adds it up here, row by row, from the size of a degree. Rows and columns are multiples of 3,
because a WSF Evolution pixel is 3 x 3 of ours.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import LineString, box, mapping

# The shared grid, written out again: a mistake in sensisat/grid.py must not move the toy too.
PIXEL = 8.983152841195216e-05
WEST, NORTH = -180.00001488697754, 78.0100585990529

BOXES = {
    "Gran Canaria": (-15.610, 27.990, -15.590, 28.010),
    "Lanzarote": (-13.530, 29.090, -13.510, 29.110),
    "La Graciosa": (-13.514, 29.106, -13.500, 29.116),
}


@dataclass(frozen=True)
class Patch:
    """Rows [r0, r1) and columns [c0, c1) of one island's 10 m grid."""

    r0: int
    r1: int
    c0: int
    c1: int

    @property
    def cells(self) -> tuple[slice, slice]:
        return slice(self.r0, self.r1), slice(self.c0, self.c1)

    @property
    def pixels(self) -> int:
        return (self.r1 - self.r0) * (self.c1 - self.c0)


def corner(island: str) -> tuple[int, int, int, int]:
    """(first row, first column, rows, columns) of the island's box on the shared grid."""
    west, south, east, north = BOXES[island]
    c0, c1 = math.floor((west - WEST) / PIXEL), math.ceil((east - WEST) / PIXEL)
    r0, r1 = math.floor((NORTH - north) / PIXEL), math.ceil((NORTH - south) / PIXEL)
    return r0, c0, r1 - r0, c1 - c0


def bounds(island: str, patch: Patch) -> tuple[float, float, float, float]:
    """The patch's (west, south, east, north), on the edges of its pixels."""
    r0, c0, _, _ = corner(island)
    return (WEST + (c0 + patch.c0) * PIXEL, NORTH - (r0 + patch.r1) * PIXEL,
            WEST + (c0 + patch.c1) * PIXEL, NORTH - (r0 + patch.r0) * PIXEL)


def km2(island: str, *patches: Patch) -> float:
    """Ground area, row by row: a degree is 111.132 km from south to north, and 111.320 km
    times the cosine of the latitude from west to east."""
    r0, _, _, _ = corner(island)
    return sum((p.c1 - p.c0) * PIXEL * 111.132 * PIXEL * 111.320
               * math.cos(math.radians(NORTH - (r0 + row + 0.5) * PIXEL))
               for p in patches for row in range(p.r0, p.r1))


# ---------------------------------------------------------------------------------- the plan

#: The land. Around it, two hundred metres of sea.
LAND = {"Gran Canaria": Patch(21, 201, 21, 201), "Lanzarote": Patch(21, 201, 21, 171),
        "La Graciosa": Patch(12, 99, 12, 144)}

#: Built-up land by the year of the first satellite picture that shows it, on Gran Canaria.
TOWN = Patch(42, 60, 42, 60)                 # 1990 in WSF Evolution
SUBURB = Patch(42, 60, 60, 72)               # 2005
HAMLET = Patch(99, 108, 42, 51)              # in WSF Tracker's first map; Evolution never saw it
NEW_TOWN = Patch(120, 132, 42, 60)           # appears in WSF Tracker's map of July 2018
GREENHOUSES = Patch(150, 168, 42, 72)        # radar takes them for buildings, from the first map on
FIELD = Patch(150, 168, 81, 99)              # a crop parcel in the open
RAFT = Patch(3, 6, 42, 51)                   # "built" at sea: must be cut off with the coast
#: On both sides of 28.0 N, so that one settlement needs two tiles.
ACROSS = Patch(105, 117, 102, 114)
EVOLUTION = {"Gran Canaria": {TOWN: 1990, SUBURB: 2005, ACROSS: 1985},
             "Lanzarote": {Patch(60, 72, 60, 72): 1995}}
TRACKER = {"Gran Canaria": {TOWN: 1, SUBURB: 1, HAMLET: 1, ACROSS: 1, GREENHOUSES: 1, RAFT: 1, NEW_TOWN: 5},
           "Lanzarote": {Patch(60, 72, 60, 72): 1, Patch(90, 96, 60, 72): 21},
           "La Graciosa": {Patch(45, 51, 60, 66): 1}}

#: Protected ground, with the legal category that says whether anyone may live there.
#: Settlement is forbidden here, so "built" is a mistake. It runs out to sea, as many of them do.
RESERVE = Patch(42, 102, 129, 210)
RURAL_PARK = Patch(111, 141, 129, 189)       # people live in these: no check
ROAD_ROW = 72                                # a road through the reserve, along the top edge of this row
HUT = Patch(90, 91, 180, 181)                # and a real building in it
MONUMENT = Patch(120, 150, 90, 150)          # on Lanzarote, the only protection there is

#: GHSL: square metres of built surface in each cell of 1/1200 degree, about 92 by 81 m.
GHSL_WEST, GHSL_NORTH, GHSL_CELL = -20.00791656502537, 39.09958341912107, 1 / 1200
GHSL_EDGE = 29.09958341912107                # where tile R6 ends and R7 begins
GHSL_VALUE = {1975: 100, 1980: 150, 1985: 200, 1990: 300, 1995: 350, 2000: 500, 2005: 700, 2010: 800,
              2015: 850, 2020: 900, 2025: 950, 2030: 990}

#: Copernicus gives metres on its own flat map of Europe (EPSG:3035), turned by about 20 degrees
#: here. Squares of 300 m around a point of the 10 m grid: (row, column) of the centre.
SEALED = {(51, 51): 80, (183, 150): 37}      # % sealed in 2024
CHANGED = {(51, 51): 1, (120, 60): 2}        # 1 new cover, 2 loss of cover, 2018-2021
SQUARE_M = 300


#: HISDAC-ES, the year of the oldest building in each cell of 100 m, made by others from the same
#: register: (row, column) of a cell counted from the corner of the town, and its year.
OLDEST = {(0, 0): 1980, (0, 1): 1989, (1, 0): 2003, (8, 8): 1950}


@dataclass
class Building:
    """One outline in the property register: metres of UTM 28N, a date as the register writes it."""

    x: float
    y: float
    size: float
    beginning: str


@dataclass
class Toy:
    """What was planted. The `toy` fixture adds the server and the folders."""

    root: Path
    online: dict[str, bytes] = field(default_factory=dict)
    checksums: dict[str, str] = field(default_factory=dict)     # of WSF Tracker's islands

    @property
    def raw(self) -> Path:
        return self.root / "raw"


# --------------------------------------------------------------------------------- the files

def _tif(array: np.ndarray, transform: Affine, crs: str = "EPSG:4326", **options) -> bytes:
    with rasterio.MemoryFile() as memory:
        with memory.open(driver="GTiff", height=array.shape[0], width=array.shape[1], count=1, dtype=array.dtype,
                         crs=crs, transform=transform, compress="deflate", **options) as dst:
            dst.write(array, 1)
        return memory.read()


def _zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return out.getvalue()


def _shapefile(frame: gpd.GeoDataFrame, name: str, folder: Path) -> bytes:
    """A zipped shapefile (four files: outlines, index, attributes, coordinate system)."""
    folder.mkdir(parents=True)
    frame.to_file(folder / f"{name}.shp", encoding="UTF-8")
    return _zip({p.name: p.read_bytes() for p in sorted(folder.iterdir())})


def _wsf(toy: Toy) -> None:
    """Three products in tiles of 2 x 2 degrees, each file cut to the ground around the islands."""
    base = "https://download.geoservice.dlr.de"

    def tile(island: str, rows: tuple[int, int], columns: int, scale: int, values: dict[Patch, int], dtype: str) -> bytes:
        """Rows and columns of the island's grid, in threes; every pixel is `scale` of ours wide."""
        r0, c0, _, _ = corner(island)
        array = np.zeros((rows[1] - rows[0], columns), dtype=dtype)
        for p, value in values.items():
            array[max(p.r0 - rows[0], 0):max(p.r1 - rows[0], 0), p.c0:p.c1] = value
        return _tif(array[::scale, ::scale],
                    Affine(PIXEL * scale, 0, WEST + c0 * PIXEL, 0, -PIXEL * scale, NORTH - (r0 + rows[0]) * PIXEL))

    # Gran Canaria's rows run over 28.0 N: the tiles meet at the Evolution pixel nearest to it.
    r0, _, _, _ = corner("Gran Canaria")
    edge = 3 * round((NORTH - 28.0 - r0 * PIXEL) / PIXEL / 3)
    # The last one reaches over La Graciosa too, where nothing was seen: all is without a year there.
    for island, name, rows, columns in (("Gran Canaria", "-16_28", (0, edge), 225),
                                        ("Gran Canaria", "-16_26", (edge, 225), 225),
                                        ("Lanzarote", "-14_28", (-69, 225), 336)):
        years = EVOLUTION[island]
        built = dict.fromkeys(years, 255)
        later = {NEW_TOWN: 255} if island == "Gran Canaria" else {}
        for path, scale, values, dtype in (
                (f"WSF_EVO/files/WSFevolution_v1_{name}/WSFevolution_v1_{name}", 3, years, "uint16"),
                (f"WSF2015/files/WSF2015_v2_{name}/WSF2015_v2_{name}", 1, built, "uint8"),
                (f"WSF2019/files/WSF2019_v1_{name}", 1, {**built, **later}, "uint8")):
            toy.online[f"{base}/{path}.tif"] = tile(island, rows, columns, scale, values, dtype)


def _wsf_tracker(toy: Toy) -> None:
    """Our copy of WSF Tracker, one file an island: the half-year of the first map that shows a place."""
    folder = toy.raw / "wsf_tracker" / "World_WSF_2607"
    folder.mkdir(parents=True)
    for island, patches in TRACKER.items():
        r0, c0, height, width = corner(island)
        array = np.zeros((height, width), dtype="uint8")
        for patch, epoch in patches.items():
            array[patch.cells] = epoch
        name = island.lower().replace(" ", "-")
        (folder / f"{name}.tif").write_bytes(
            _tif(array, Affine(PIXEL, 0, WEST + c0 * PIXEL, 0, -PIXEL, NORTH - r0 * PIXEL)))
        toy.checksums[island] = hashlib.sha256(array.tobytes()).hexdigest()


def ghsl_cells(island: str) -> tuple[slice, slice]:
    """The four built cells of an island, as rows and columns counted from GHSL's own corner.

    On Lanzarote two of them are in the last row of one tile and two in the first of the next.
    """
    west, _, _, north = bounds(island, TOWN)
    row = math.ceil((GHSL_NORTH - north) / GHSL_CELL)
    if island == "Lanzarote":
        row = round((GHSL_NORTH - GHSL_EDGE) / GHSL_CELL) - 1
    column = math.ceil((west - GHSL_WEST) / GHSL_CELL)
    return slice(row, row + 2), slice(column, column + 2)


def _ghsl(toy: Toy) -> None:
    base = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_S_GLOBE_R2023A"
    c0 = math.floor((-15.62 - GHSL_WEST) / GHSL_CELL)
    c1 = math.ceil((-13.49 - GHSL_WEST) / GHSL_CELL)
    edge = round((GHSL_NORTH - GHSL_EDGE) / GHSL_CELL)
    ends = {6: (math.floor((GHSL_NORTH - 29.13) / GHSL_CELL), edge),
            7: (edge, math.ceil((GHSL_NORTH - 27.97) / GHSL_CELL))}
    for epoch, value in GHSL_VALUE.items():
        name = f"GHS_BUILT_S_E{epoch}_GLOBE_R2023A_4326_3ss"
        for tile, (first, last) in ends.items():
            array = np.zeros((last - first, c1 - c0), dtype="uint16")
            for island in ("Gran Canaria", "Lanzarote"):
                rows, columns = ghsl_cells(island)
                array[max(rows.start - first, 0):max(rows.stop - first, 0),
                      columns.start - c0:columns.stop - c0] = value
            stem = f"{name}_V1_0_R{tile}_C17"
            content = _tif(array, Affine(GHSL_CELL, 0, GHSL_WEST + c0 * GHSL_CELL,
                                         0, -GHSL_CELL, GHSL_NORTH - first * GHSL_CELL))
            toy.online[f"{base}/{name}/V1-0/tiles/{stem}.zip"] = _zip({f"{stem}.tif": content, "readme.txt": b"-"})


def _copernicus(toy: Toy) -> None:
    """Six products in EPSG:3035, unpacked by hand from the numbered orders, with their legends."""
    to_europe = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)

    def centre(island: str, row: int, column: int) -> tuple[float, float]:
        west, _, _, north = bounds(island, Patch(row, row + 1, column, column + 1))
        return to_europe.transform(west + PIXEL / 2, north - PIXEL / 2)

    corners = [to_europe.transform(x, y) for w, s, e, n in BOXES.values() for x in (w, e) for y in (s, n)]
    # One file around Gran Canaria and one around the other two: between them there is only sea.
    grounds = {"E16N10": corners[:4], "E18N10": corners[4:]}

    def write(order: str, stem: str, size: int, squares: dict[tuple[int, int], int], legend: str) -> None:
        for tile, points in grounds.items():
            x0, y1 = min(x for x, _ in points) // 100 * 100 - 500, max(y for _, y in points) // 100 * 100 + 600
            x1, y0 = max(x for x, _ in points) + 500, min(y for _, y in points) - 500
            array = np.zeros((math.ceil((y1 - y0) / size), math.ceil((x1 - x0) / size)), dtype="uint8")
            array[:2] = 255                                                       # outside the mapped area
            if tile == "E16N10":
                for (row, column), value in squares.items():
                    x, y = centre("Gran Canaria", row, column)
                    top, left = round((y1 - y - SQUARE_M / 2) / size), round((x - x0 - SQUARE_M / 2) / size)
                    side = SQUARE_M // size
                    array[top:top + side, left:left + side] = value
            folder = toy.raw / "hrl" / order / "Results" / stem.format(tile=tile)
            folder.mkdir(parents=True)
            (folder / f"{folder.name}.tif").write_bytes(
                _tif(array, Affine(size, 0, x0, 0, -size, y1), "EPSG:3035"))
            (folder / f"{stem.split('_S20')[0].split('_C20')[0]}.sld").write_text(legend)

    built = {place: 1 for place in SEALED}
    write("110252", "CLMS_HRLNVLCC_IBU_S2021_R10m_{tile}_03035_V01_R02", 10, built, legend_2021(
        {0: "Non-built-up", 1: "Built-up", 255: "outside area"}))
    write("110252", "CLMS_NVLCC_IBU_S2024_R10m_{tile}_03035_V01_R01", 10, built, legend_2024(
        {0: "Non-built-up", 1: "Built-up", 255: "Outside area"}))
    classes = {0: "Unchanged non-built-up areas", 1: "New cover", 2: "Loss of cover", 10: "Unchanged built-up areas",
               11: "Increased built-up density", 12: "Decreased built-up density", 255: "Outside area"}
    write("110241", "CLMS_HRLNVLCC_IBUC_C2018-2021_R20m_{tile}_03035_V01_R02", 20, CHANGED, legend_2021(classes))
    write("110252", "CLMS_NVLCC_IBUC_C2021-2024_R20m_{tile}_03035_V01_R01", 20, {}, legend_2024(classes))
    percent = {0: "All non-impervious areas", **{i: f"{i}% imperviousness" for i in range(1, 101)}, 255: "Outside area"}
    write("110281", "CLMS_NVLCC_IMD_S2024_R10m_{tile}_03035_V01_R01", 10, SEALED, legend_2024(percent))
    write("110282", "CLMS_NVLCC_IMDCL_S2024_R10m_{tile}_03035_V01_R01", 10, {(51, 51): 90, (183, 150): 60}, legend_2024(
        {**{i: f"{i}% confidence" for i in range(101)}, 255: "Outside area"}))


def legend_2021(classes: dict[int, str]) -> str:
    """The style sheet that comes with each map, as the 2021 ones are written: the value first,
    and a slot for every number, with the bare number as its name when it means nothing."""
    entries = "".join(f'<sld:ColorMapEntry quantity="{i}" label="{f"{i}: {classes[i]}" if i in classes else i}" '
                      'color="#000000"/>\n' for i in range(256))
    return f'<?xml version="1.0"?>\n<sld:ColorMap type="values">\n{entries}</sld:ColorMap>\n'


def legend_2024(classes: dict[int, str]) -> str:
    """And as the 2024 ones are written: the name first."""
    entries = "".join(f'<sld:ColorMapEntry label="{i}: {name}" color="#000000" quantity="{i}"/>\n'
                      for i, name in classes.items())
    return f'<?xml version="1.0"?>\n<sld:ColorMap type="values">\n{entries}</sld:ColorMap>\n'


def _crops(toy: Toy) -> None:
    for key, island, year, parcels in (
            ("gc", "Gran Canaria", 2024, {"Invernadero": GREENHOUSES, "Aire Libre": FIELD}),
            ("lz", "Lanzarote", 2025, {"Aire Libre": Patch(150, 156, 60, 72)})):
        frame = gpd.GeoDataFrame({"TECNICA_NA": list(parcels), "AREA_M2": [1.0] * len(parcels)}, crs="EPSG:4326",
                                 geometry=[box(*bounds(island, p)) for p in parcels.values()]).to_crs("EPSG:32628")
        toy.online[f"https://opendata.sitcan.es/upload/medio-rural/gobcan_mapa-cultivos_{key}_shp.zip"] = _shapefile(
            frame, f"{key.upper()}_MCultivos_{year}", toy.root / "work" / key)


def _zones(toy: Toy) -> None:
    """Coastlines and infrastructure from OpenStreetMap, protected areas from the government."""
    for island, land in LAND.items():
        name = island.replace(" ", "%20")
        toy.online[f"https://nominatim.openstreetmap.org/search?q={name}*"] = json.dumps([
            {"osm_type": "node", "osm_id": 1, "type": "island", "geojson": {"type": "Point", "coordinates": [0, 0]}},
            {"osm_type": "relation", "osm_id": 2, "type": "administrative", "category": "boundary",
             "display_name": f"{island}, the municipality", "geojson": mapping(box(0, 0, 1, 1))},
            {"osm_type": "relation", "osm_id": 3, "type": "island", "category": "place", "display_name": island,
             "geojson": mapping(box(*bounds(island, land)))}]).encode()

    areas = [("Reserva Natural Especial", "Gran Canaria", RESERVE), ("Parque Rural", "Gran Canaria", RURAL_PARK),
             ("Monumento Natural", "Gran Canaria", Patch(150, 180, 129, 189)),
             ("Monumento Natural", "Lanzarote", MONUMENT)]
    frame = gpd.GeoDataFrame({"categoria": [c for c, _, _ in areas], "nombre": [f"area {i}" for i in range(4)]},
                             geometry=[box(*bounds(i, p)) for _, i, p in areas], crs="EPSG:4326").to_crs("EPSG:32628")
    toy.online["https://opendata.sitcan.es/upload/medio-ambiente/eennpp.zip"] = _shapefile(
        frame, "eennpp", toy.root / "work" / "enp")

    west, _, east, _ = bounds("Gran Canaria", RESERVE)
    top = bounds("Gran Canaria", Patch(ROAD_ROW, ROAD_ROW + 1, 0, 1))[3]
    hut = box(*bounds("Gran Canaria", HUT))
    toy.online["https://overpass-api.de/api/interpreter"] = json.dumps({"elements": [
        # The road runs on beyond the reserve, on both sides.
        {"tags": {"highway": "track"}, "geometry": _points(LineString([(west - 0.002, top), (east + 0.002, top)]))},
        {"tags": {"building": "yes"}, "geometry": _points(hut.exterior)},
        {"tags": {"building": "yes"}, "geometry": _points(LineString([(west, top), (west + 1e-6, top)]))[:1]},
    ]}).encode()


def _points(line) -> list[dict[str, float]]:
    return [{"lon": x, "lat": y} for x, y in line.coords]


def register_file(buildings: list[Building]) -> str:
    """One municipality of the property register, in the format it publishes (GML, a map in XML)."""
    features = "".join(f"""
  <gml:featureMember><bu-ext2d:Building gml:id="ES.SDGC.BU.{i}">
    <bu-core2d:beginning>{b.beginning}</bu-core2d:beginning>
    <bu-core2d:conditionOfConstruction>functional</bu-core2d:conditionOfConstruction>
    <bu-ext2d:geometry><gml:Surface gml:id="S{i}" srsName="urn:ogc:def:crs:EPSG::32628"><gml:patches><gml:PolygonPatch>
      <gml:exterior><gml:LinearRing><gml:posList srsDimension="2">{b.x} {b.y} {b.x + b.size} {b.y} {b.x + b.size} {b.y + b.size} {b.x} {b.y + b.size} {b.x} {b.y}
      </gml:posList></gml:LinearRing></gml:exterior></gml:PolygonPatch></gml:patches></gml:Surface></bu-ext2d:geometry>
  </bu-ext2d:Building></gml:featureMember>""" for i, b in enumerate(buildings))
    return f"""<?xml version="1.0" encoding="ISO-8859-1"?>
<gml:FeatureCollection gml:id="ES.SDGC.BU" xmlns:gml="http://www.opengis.net/gml/3.2"
  xmlns:bu-core2d="http://inspire.jrc.ec.europa.eu/schemas/bu-core2d/2.0"
  xmlns:bu-ext2d="http://inspire.jrc.ec.europa.eu/schemas/bu-ext2d/2.0">{features}
</gml:FeatureCollection>
"""


def register(island: str) -> list[Building]:
    """The buildings, all of 60 m, 100 m apart in a row to the east. The dates are the register's
    own oddities: before 1900, without a year, with two digits, and two outlines in one place."""
    west, _, _, north = bounds(island, TOWN)
    x, y = (round(v) for v in Transformer.from_crs("EPSG:4326", "EPSG:32628", always_xy=True).transform(west, north))
    dates = {"Gran Canaria": ["1970-01-01T00:00:00", "1850-01-01T00:00:00", "--01-01T00:00:00", "88-01-01T00:00:00",
                              "2010-01-01T00:00:00"],
             "Lanzarote": ["1999-01-01T00:00:00"], "La Graciosa": ["1985-01-01T00:00:00"]}[island]
    row = [Building(x + 100 * i, y, 60, date) for i, date in enumerate(dates)]
    if island == "Gran Canaria":
        row.append(Building(x + 400, y, 60, "1960-01-01T00:00:00"))        # under the one of 2010
    return row


def _cadastre(toy: Toy) -> None:
    towns = {"35": {"35001-AGAETE": register("Gran Canaria"),
                    "35024-TEGUISE": register("Lanzarote") + register("La Graciosa")},
             # The other province. Its town is on Gran Canaria too, on top of the first building.
             "38": {"38048-VALVERDE": [replace(register("Gran Canaria")[0], beginning="1930-01-01T00:00:00")]}}
    base = "http://www.catastro.hacienda.gob.es/INSPIRE/Buildings"
    for province, municipalities in towns.items():
        links = ""
        for name, buildings in municipalities.items():
            code = name[:5]
            url = f"{base}/{province}/{name}/A.ES.SDGC.BU.{code}.zip"
            links += f'<link rel="enclosure" href="{url}" type="application/zip"/>\n<link rel="alternate" href="{url}"/>\n'
            toy.online[url] = _zip({f"A.ES.SDGC.BU.{code}.building.gml": register_file(buildings).encode("latin-1"),
                                    f"A.ES.SDGC.BU.{code}.buildingpart.gml": b"never unpacked"})
        toy.online[f"https://www.catastro.hacienda.gob.es/INSPIRE/buildings/{province}/ES.SDGC.bu.atom_{province}.xml"] = (
            f"<feed>{links}</feed>".encode())


def _oldest_building(toy: Toy) -> None:
    to_metres = Transformer.from_crs("EPSG:4326", "EPSG:4083", always_xy=True)
    west, _, _, north = bounds("Gran Canaria", TOWN)
    x, y = to_metres.transform(west, north)
    years = np.zeros((30, 30), dtype="int16")
    for (row, column), year in OLDEST.items():
        years[5 + row, 5 + column] = year
    folder = toy.raw / "hisdac_es" / "canary" / "can_regcan_age"
    folder.mkdir(parents=True)
    (folder / "hisdac_es_age_mincoy_v1_100.tif").write_bytes(
        _tif(years, Affine(100, 0, x - 500, 0, -100, y + 500), "EPSG:4083"))


def make(root: Path) -> Toy:
    toy = Toy(root)
    for write in (_wsf, _wsf_tracker, _ghsl, _copernicus, _crops, _zones, _cadastre, _oldest_building):
        write(toy)
    return toy
