"""More for the toy archipelago: what only the analyses 16 to 28 read.

They ask for things that no layer needs: other islands by name, the Copernicus map of 2018, a
published file made for one question. `make.py` stays the plan of what stands where; here a
test adds to its own copy of the files, and never to the shared ones.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import importlib.util
import io
import json
import re
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import Polygon, box, mapping
from shapely.ops import transform as project

from sensisat.config import ISLAND_BBOX, ROOT
from sensisat.datasets import wsf

from . import make as plan

GC = "Gran Canaria"
TO_EUROPE = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)
TO_METRES = Transformer.from_crs("EPSG:4326", "EPSG:32628", always_xy=True)


class _OneProcess:
    """`ProcessPoolExecutor` without the processes: a new one would not know the toy archipelago,
    would work on the real data, and would not be counted in the coverage."""

    def __init__(self, max_workers: int | None = None) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass

    map = staticmethod(map)


def one_process(patch: pytest.MonkeyPatch) -> None:
    patch.setattr(concurrent.futures, "ProcessPoolExecutor", _OneProcess)


_NUMBER = r"[-+]?\d[\d,]*\.?\d*"


def load(script: str) -> ModuleType:
    """A script of `scripts/` as a module that nobody started, to call its functions one by one. It
    is read again each time, so what it takes from the package is the toy's."""
    spec = importlib.util.spec_from_file_location(script.removesuffix(".py"), ROOT / "scripts" / script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_main(toy, script: str) -> SimpleNamespace:
    """`toy.run` for a script that ends in `raise SystemExit(main())`, which would end the test."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        assert load(script).main() == 0
    return SimpleNamespace(said=said.getvalue(), table=lambda name: pd.read_csv(toy.figures / "data" / name))


def after(text: str, *labels: str) -> list[float]:
    """The first number after each of the labels, looked for in this order."""
    found = []
    for label in labels:
        text = text[text.index(label) + len(label):]
        found.append(float(re.search(_NUMBER, text)[0].replace(",", "")))
    return found


def row(text: str, name: str) -> list[float]:
    """The numbers of the first printed line that begins with `name`."""
    line = next(line for line in text.splitlines() if line.strip().startswith(name))
    return [float(n.replace(",", "")) for n in re.findall(_NUMBER, line.split(name, 1)[1])]


# ------------------------------------------------------------------------------------ places

def outline(patch: plan.Patch, island: str = GC) -> Polygon:
    return box(*plan.bounds(island, patch))


def add_islands(toy, **others: Polygon) -> None:
    """Coastlines of the three islands and of `others` ("La_Gomera" for La Gomera), as if they had
    all been asked for before. They get no box: only what is asked by name finds them."""
    land = {**{name: outline(patch, name) for name, patch in plan.LAND.items()},
            **{name.replace("_", " "): shape for name, shape in others.items()}}
    gpd.GeoDataFrame({"name": list(land)}, geometry=list(land.values()), crs="EPSG:4326").to_file(
        toy.zones / "islands.geojson", driver="GeoJSON")


def add_place(toy, name: str, kind: str, shape: Polygon) -> None:
    """What OpenStreetMap answers when it is asked for `name`."""
    toy.server.files[f"https://nominatim.openstreetmap.org/search?q={name}*"] = json.dumps([
        {"osm_type": "way", "osm_id": 9, "type": kind, "category": "natural", "display_name": name,
         "geojson": mapping(shape)}]).encode()


# ---------------------------------------------------------------------------------- pictures

def stamp(path: Path, place: tuple[int, int], side_m: int, value: int) -> Polygon:
    """Write a square of `side_m` metres into a Copernicus file, around the centre of a pixel (row,
    column) of Gran Canaria's grid. Gives its outline in the file's own coordinates."""
    row, column = place
    west, south, east, north = plan.bounds(GC, plan.Patch(row, row + 1, column, column + 1))
    x, y = TO_EUROPE.transform((west + east) / 2, (south + north) / 2)
    with rasterio.open(path, "r+") as file:
        t, side = file.transform, round(side_m / file.res[0])
        c0, r0 = round((x - t.c) / t.a - side / 2), round((t.f - y) / t.a - side / 2)
        file.write(np.full((side, side), value, file.dtypes[0]), 1,
                   window=rasterio.windows.Window(c0, r0, side, side))
        return box(t.c + c0 * t.a, t.f - (r0 + side) * t.a, t.c + (c0 + side) * t.a, t.f - r0 * t.a)


def bring_together(folder: Path) -> None:
    """The toy's Copernicus files are one around Gran Canaria and one around the other islands, and
    a script that joins them whole makes a picture of 200 km of sea. This cuts the first in two,
    across the island, in place of both: there are still two files to join, side by side."""
    for north in folder.rglob("*E16N10*.tif"):
        with rasterio.open(north) as file:
            data, t, middle = file.read(1), file.transform, file.height // 2
        for path, rows, first in ((north, data[:middle], 0),
                                  (Path(str(north).replace("E16N10", "E18N10")), data[middle:], middle)):
            with rasterio.open(path, "w", driver="GTiff", height=rows.shape[0], width=rows.shape[1], count=1,
                               dtype=data.dtype, crs="EPSG:3035", transform=t * Affine.translation(0, first)) as file:
                file.write(rows, 1)


def in_europe(patch: plan.Patch, island: str = GC) -> Polygon:
    """The patch in the coordinates of the Copernicus files (metres, turned by about 20 degrees)."""
    return project(TO_EUROPE.transform, outline(patch, island).segmentize(plan.PIXEL * 10))


def paint(path: Path, island: str, cells: dict[plan.Patch, int]) -> None:
    """Write values into a file in degrees, given in rows and columns of the island's 10 m grid."""
    with rasterio.open(path, "r+") as file:
        t, data = file.transform, file.read(1)
        for patch, value in cells.items():
            west, south, east, north = plan.bounds(island, patch)
            r0, r1 = (max(0, round((t.f - y) / t.a)) for y in (north, south))
            c0, c1 = (max(0, round((x - t.c) / t.a)) for x in (west, east))
            data[r0:r1, c0:c1] = value
        file.write(data, 1)


def see_evolution(toy, years: dict[str, dict[plan.Patch, int]]) -> None:
    """WSF Evolution with other settlements than the toy's: {island: {patch: year first seen}}."""
    folder = toy.raw / "wsf_evolution"
    for island, tiles in ((GC, "-16"), ("Lanzarote", "-14")):
        wsf.fetch_tiles("wsf_evolution", ISLAND_BBOX[island], quiet=True)
        for path in folder.glob(f"*_{tiles}_*.tif"):
            paint(path, island, {plan.Patch(0, 225, 0, 225): 0, **years.get(island, {})})
            if tiles == "-14":
                paint(path, "La Graciosa", years.get("La Graciosa", {}))


def evolution_in_place(toy, years: dict[str, dict[plan.Patch, int] | np.ndarray], edge: int | None = None) -> None:
    """The tiles of WSF Evolution where the real ones lie: every 30 m square is 3 x 3 squares of the
    shared 10 m grid, counted from that grid's own corner. The toy's begin at the corner of an
    island instead, which is two squares off. On Gran Canaria and Lanzarote, whose first row and
    column are 2 more than a multiple of three, a patch begins and ends at 1, 4, 7 and so on.

    An array holds a year for each 30 m square, from the island's corner. `edge` is the row, in
    squares of 30 m from the shared corner, where Gran Canaria's second tile begins."""
    folder = toy.raw / "wsf_evolution"
    folder.mkdir(exist_ok=True)
    for island, names in ((GC, ("-16_28", "-16_26")), ("Lanzarote", ("-14_28",))):
        r0, c0, height, width = plan.corner(island)
        top, left = r0 // 3 - 40, c0 // 3 - 40                                # a margin of 40 squares
        data = np.zeros((height // 3 + 80, width // 3 + 80), "uint16")
        planted = years.get(island, {})
        if isinstance(planted, np.ndarray):
            assert r0 % 3 == c0 % 3 == 0, f"{island} does not begin at a 30 m square"
            data[40:40 + planted.shape[0], 40:40 + planted.shape[1]] = planted
            planted = {}
        for patch, year in planted.items():
            edges = (r0 + patch.r0, r0 + patch.r1, c0 + patch.c0, c0 + patch.c1)
            assert not any(edge % 3 for edge in edges), f"{patch} cuts a 30 m square"
            data[edges[0] // 3 - top:edges[1] // 3 - top, edges[2] // 3 - left:edges[3] // 3 - left] = year
        cut = (edge - top if edge else len(data) // 2) if len(names) == 2 else len(data)
        for name, rows, first in zip(names, (data[:cut], data[cut:]), (top, top + cut), strict=False):
            with rasterio.open(folder / f"WSFevolution_v1_{name}.tif", "w", driver="GTiff", height=rows.shape[0],
                               width=rows.shape[1], count=1, dtype="uint16", crs="EPSG:4326",
                               transform=Affine(3 * plan.PIXEL, 0, plan.WEST + 3 * left * plan.PIXEL,
                                                0, -3 * plan.PIXEL, plan.NORTH - 3 * first * plan.PIXEL)) as file:
                file.write(rows, 1)


def published(path: Path, cells: dict[str, dict[plan.Patch, int] | np.ndarray], parts: int = 1, dtype: str = "uint8") -> Path:
    """One file over the whole toy archipelago, as the published ones are, holding `cells` of each
    island, or an array of all its values. The patches are in the file's own pixels: with
    `parts` 2, in 5 m ones.

    Between the islands lie 200 km of sea. Its blocks are not stored (a "sparse" file), or
    every test would write a picture of 300 million pixels."""
    corners = [plan.corner(island) for island in plan.BOXES]
    top, left = min(r for r, _, _, _ in corners), min(c for _, c, _, _ in corners)
    bottom, right = max(r + h for r, _, h, _ in corners), max(c + w for _, c, _, w in corners)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w+", driver="GTiff", height=(bottom - top) * parts, width=(right - left) * parts, count=1,
                       dtype=dtype, crs="EPSG:4326", tiled=True, compress="deflate", sparse_ok=True,
                       transform=Affine(plan.PIXEL / parts, 0, plan.WEST + left * plan.PIXEL,
                                        0, -plan.PIXEL / parts, plan.NORTH - top * plan.PIXEL)) as file:
        for island, patches in cells.items():
            r0, c0, height, width = plan.corner(island)
            window = rasterio.windows.Window((c0 - left) * parts, (r0 - top) * parts, width * parts, height * parts)
            data = file.read(1, window=window)             # two islands' boxes overlap
            if isinstance(patches, np.ndarray):
                data, patches = np.where(patches, patches, data).astype(dtype), {}
            for patch, value in patches.items():
                data[patch.cells] = value
            file.write(data, 1, window=window)
    return path


# ------------------------------------------------------------------------------ the register

def zipped(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text.encode("latin-1"))
    return out.getvalue()


def renamed(archive: bytes, old: str, new: str) -> bytes:
    """The same archive, with another name in the names of its files."""
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        return plan._zip({name.replace(old, new): zf.read(name) for name in zf.namelist()})


def replace_register(toy, towns: dict[str, list[plan.Building]]) -> None:
    """Other buildings in the property register, by the number of the municipality."""
    for url in [u for u in toy.server.files if "A.ES.SDGC.BU." in u]:
        code = url[-9:-4]
        toy.server.files[url] = zipped({f"A.ES.SDGC.BU.{code}.building.gml": plan.register_file(towns[code])})


def metres(island: str, row: float, column: float) -> tuple[float, float]:
    """A point of the island's 10 m grid, in the register's metres. (0, 0) is its north-west corner."""
    r0, c0, _, _ = plan.corner(island)
    return TO_METRES.transform(plan.WEST + (c0 + column) * plan.PIXEL, plan.NORTH - (r0 + row) * plan.PIXEL)


def building(island: str, row: float, column: float, size: float, year: int | str) -> plan.Building:
    """A square building of `size` metres around a point of the island's 10 m grid."""
    x, y = metres(island, row, column)
    return plan.Building(x - size / 2, y - size / 2, size, f"{year}-01-01T00:00:00")
