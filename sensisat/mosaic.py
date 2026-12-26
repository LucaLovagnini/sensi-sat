"""Join a layer's per-island COGs into one archipelago-wide COG.

**Why this exists.** The viewer used to need an island chosen before it could draw
anything, because the data was one file per island and OpenLayers cannot composite
several GeoTIFF sources into one layer — passing multiple `sources` makes them
*bands* of one image, asserted to share an origin and resolution. So there was no
view in which the Canary Islands appeared as an archipelago with data on them,
which for a project about the Canary Islands is a gap rather than a detail.

**What it is NOT for.** The per-island split was never what made range reads cheap.
A Cloud-Optimized GeoTIFF is read in slices whatever its extent; that is what a COG
*is*. `catalog.py` used to justify the split partly as "per-island files make the
viewer fetch only what is on screen", and that reasoning is wrong — measured, the
same view costs the same bytes either way.

**What actually matters is the block size.** The archipelago grid is 1.38 gigapixels
and about four fifths ocean. DEFLATE squashes the ocean to almost nothing, so the
file grows only ~20 %; the cost that bites is the tile-offset table, which a reader
must fetch *in full* before it can draw a single pixel (OpenLayers walks every
overview level up front, and geotiff.js reads each level's offsets array when it
parses it). Measured on `buildings-dated` when it had 10 m pixels:

    per-island, 256 px blocks        927 tiles      9.3 KiB of header
    archipelago, 256 px blocks    28,360 tiles    334.4 KiB
    archipelago, 1024 px blocks    1,804 tiles     23.2 KiB

334 KiB before the first pixel is more than an entire cold visit costs today. At
1024 it is 23 KiB, and the archipelago layout stops being expensive. Hence
`blocksize`, chosen per layer by the caller — with one exception that is easy to get
wrong: a layer with many bands must stay small, because tiles are pixel-interleaved
and reading one band still decodes the whole tile. `density-trend` carries ten
uint16 epochs, so a 1024 tile would decode 20 MB to answer a question about one
epoch, and it keeps 256.

At 5 m the same layer has four times the pixels: 5,406 tiles at 1024. Smaller blocks were
measured again for it and are still worse: zooming into Las Palmas downloads 706 KiB at
1024, 771 at 512 and 964 at 256 (issue #86).

**Memory.** `raster.write_cog` builds the whole image in a `MemoryFile`, which is
right for one island and wrong here: two bands at 1.38 Gpx is 2.76 GB, and one band at
5 m is 4.1 GB. This streams
instead — one island read at a time into a tiled GeoTIFF on disk, then GDAL's COG
driver converts it in a second pass.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from rasterio.enums import Resampling

#: The tag of an island file that says which way of drawing made it (`LayerSpec.drawing`).
#: For the build alone: it is left out of the mosaic, whose name already tells versions apart.
DRAWING_TAG = "sensisat_drawing"
#: The island a file covers, in an island file, and all of them, in the mosaic.
ISLAND_TAG, ISLANDS_TAG = "sensisat_island", "sensisat_islands"


def labels_of(paths: list[Path]) -> dict[str, str]:
    """The labels of the mosaic made of these island files: small texts inside the file, which
    a mapping program shows as its properties.

    What every island file says, the mosaic says too. What only one says is true of that
    island and not of the file. They used to be copied from the first one, so all seven
    published files called themselves "El Hierro" (issue #77).
    """
    every = []
    for p in paths:
        with rasterio.open(p) as src:
            every.append(src.tags())
    same = {k: v for k, v in every[0].items()
            if k not in (DRAWING_TAG, ISLAND_TAG) and all(t.get(k) == v for t in every)}
    islands = [t[ISLAND_TAG] for t in every if ISLAND_TAG in t]
    return {**same, **({ISLANDS_TAG: ", ".join(sorted(islands))} if islands else {})}


def archipelago_grid(transforms: list[Affine], shapes: list[tuple[int, int]]
                     ) -> tuple[Affine, tuple[int, int], list[tuple[int, int]]]:
    """The grid covering every island, and each island's integer pixel offset in it.

    **The offsets must be whole pixels, and that is asserted rather than assumed.**
    Every published layer lands on one shared grid (`sensisat.grid`), so islands
    differ only by an integer number of rows and columns. If that ever stops being
    true, a mosaic would silently resample — and resampling a categorical layer
    invents years nothing was built in (CLAUDE.md #5). A half-pixel slip is invisible
    to every other check, which is why M2 added a grid-alignment gate; this is the
    same check at the packaging step.
    """
    px = abs(transforms[0].a)
    py = abs(transforms[0].e)
    for t in transforms:
        if abs(abs(t.a) - px) > 1e-12 or abs(abs(t.e) - py) > 1e-12:
            raise ValueError(f"islands differ in pixel size: {t.a} vs {px}")

    x0 = min(t.c for t in transforms)
    y0 = max(t.f for t in transforms)

    offsets: list[tuple[int, int]] = []
    for t in transforms:
        fcol = (t.c - x0) / px
        frow = (y0 - t.f) / py
        col, row = round(fcol), round(frow)
        # Tolerance in PIXELS, and deliberately not tighter. A transform's origin is
        # a float, and an offset of N pixels accumulates N * epsilon of error — on
        # GHSL's 1/1200-degree grid, which is not exactly representable in binary,
        # a real 1704-pixel offset measures 1704.000007. That is 0.6 mm of ground
        # and not a defect. The failure this guards against is a HALF-pixel slip,
        # three orders of magnitude larger, so 0.01 px sits comfortably between the
        # two: ~40x above the worst observed noise and 50x below a real slip.
        if abs(fcol - col) > 0.01 or abs(frow - row) > 0.01:
            raise ValueError(
                f"island is not on the shared grid: offset ({fcol:.6f}, {frow:.6f}) "
                "is not a whole number of pixels, so mosaicking would resample it")
        offsets.append((col, row))

    width = max(col + w for (col, _), (h, w) in zip(offsets, shapes, strict=True))
    height = max(row + h for (_, row), (h, w) in zip(offsets, shapes, strict=True))
    transform = Affine(px, 0.0, x0, 0.0, -py, y0)
    return transform, (height, width), offsets


def resampling_of(path: Path) -> Resampling:
    """How a COG's overviews were built, read back from the COG itself.

    GDAL's COG driver records `OVERVIEW_RESAMPLING` in the file, so the mosaic can
    inherit the choice instead of restating it. That matters because the choice is a
    correctness constraint, not a preference: categorical layers use MODE so that
    zooming out cannot invent a year nothing was built in, and the continuous ones
    use AVERAGE. Restating it in a LayerSpec would create two places to be right,
    and this reads what was ACTUALLY used rather than what was intended.
    """
    with rasterio.open(path) as src:
        name = src.tags().get("OVERVIEW_RESAMPLING", "NEAREST")
    return Resampling[name.lower()]


def _islands(paths: list[Path]) -> dict:
    """What the islands of one layer share, checked rather than assumed."""
    metas, transforms, shapes = [], [], []
    for p in paths:
        with rasterio.open(p) as src:
            metas.append(src.meta.copy())
            transforms.append(src.transform)
            shapes.append((src.height, src.width))
    first = metas[0]
    for p, m in zip(paths[1:], metas[1:], strict=True):
        if m["count"] != first["count"] or m["dtype"] != first["dtype"]:
            raise ValueError("islands disagree on band count or dtype")
        # Happens after a partial rebuild that changed what a layer declares (the
        # density layers went from nodata 0 to none, issue #18): the rebuilt island
        # files and the ones left on disk come from two versions of the layer.
        if m["nodata"] != first["nodata"]:
            raise ValueError(
                f"islands disagree on nodata: {p.name} declares {m['nodata']}, "
                f"{paths[0].name} declares {first['nodata']}. The files come from two "
                "versions of the layer: rebuild every island of it (--layer without --island)")
    # Ocean that no island covers is never written, and an unwritten block of a
    # GeoTIFF with no nodata reads as 0. That is right only while every layer's
    # "nothing here" is 0 (nodata 0, or no nodata at all, as on the density layers).
    # Anything else would leave the sea holding a value, so it is refused.
    if first["nodata"] not in (None, 0):
        raise ValueError(f"mosaic assumes nodata 0 or none; islands declare {first['nodata']}")
    transform, (height, width), offsets = archipelago_grid(transforms, shapes)
    return {"meta": first, "shapes": shapes, "transform": transform,
            "height": height, "width": width, "offsets": offsets}


def place(existing: np.ndarray, data: np.ndarray) -> np.ndarray:
    """One island's pixels laid over what is already placed.

    A 0 in an island file never overwrites anything: inside the island's own
    outline it is ground with nothing on it, which another island cannot have
    claimed (the island outlines are disjoint, `derive.island_mask`), and outside
    it is sea that must not blank a neighbour. Shared by `mosaic` and by
    `differences`, so the check and the writer apply one rule.
    """
    return np.where(data != 0, data, existing)


def mosaic(paths: list[Path], out: Path, *, blocksize: int,
           resampling: Resampling | None = None, compress: str = "deflate",
           predictor: int = 2) -> Path:
    """Write one archipelago COG from a layer's per-island COGs. `predictor` is the
    TIFF one, chosen per layer (`LayerSpec.mosaic_predictor`).

    Islands are disjoint apart from overlapping bounding boxes (La Graciosa sits
    inside Lanzarote's box), so a 0 in one island's file never overwrites
    something already placed (`place`). Without that, whichever file was written
    last would blank its neighbour's data with its own ocean.

    The staged file declares no nodata, and the islands' nodata reaches the COG
    step on the destination profile only, for the reason given in
    `raster.write_cog`: a nodata on the source of `cog_translate` makes GDAL's
    warper turn every 0 beside a non-zero band into 1 (issue #32). A layer whose
    islands declare no nodata (the density layers, where 0 is a real measurement,
    issue #18) gets a mosaic that declares none either.
    """
    from rio_cogeo.cogeo import cog_translate

    paths = [Path(p) for p in paths]
    if resampling is None:
        resampling = resampling_of(paths[0])
    grid = _islands(paths)
    first, nodata = grid["meta"], grid["meta"]["nodata"]

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(paths[0]) as src:
        descriptions = list(src.descriptions)
    tags = labels_of(paths)

    profile = {
        "driver": "GTiff", "height": grid["height"], "width": grid["width"],
        "count": first["count"], "dtype": first["dtype"], "crs": first["crs"],
        "transform": grid["transform"], "tiled": True, "blockxsize": 512, "blockysize": 512,
        "compress": compress, "predictor": predictor, "BIGTIFF": "IF_SAFER",
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        staged = Path(tmpdir) / "mosaic.tif"
        # "w+" rather than "w": the merge reads back what is already placed so an
        # island's ocean cannot blank its neighbour's land, and a write-only dataset
        # raises UnsupportedOperation on the first read.
        with rasterio.open(staged, "w+", **profile) as dst:
            for i, description in enumerate(descriptions, 1):
                if description:
                    dst.set_band_description(i, description)
            if tags:
                dst.update_tags(**{k: str(v) for k, v in tags.items()})
            for p, (col, row), (h, w) in zip(paths, grid["offsets"], grid["shapes"], strict=True):
                with rasterio.open(p) as src:
                    data = src.read()
                window = rasterio.windows.Window(col, row, w, h)
                dst.write(place(dst.read(window=window), data), window=window)

        dst_profile = {
            "driver": "GTiff", "tiled": True,
            "blockxsize": blocksize, "blockysize": blocksize,
            "compress": compress, "predictor": predictor,
        }
        if nodata is not None:
            dst_profile["nodata"] = nodata
        with rasterio.open(staged) as src:
            cog_translate(src, out, dst_profile,
                          overview_resampling=resampling.name,
                          forward_band_tags=True, use_cog_driver=True, quiet=True)
    return out


def differences(out: Path, paths: list[Path], *, rows: int = 1024) -> int:
    """How many values in a written mosaic differ from its island files. 0 is right.

    The read-back check for the file the viewer actually downloads. It rebuilds
    what the mosaic should hold, one strip of `rows` rows at a time (a whole 10 m
    layer would be over 2 GB in memory), from the island files, and compares it
    with what is on disk. Every other gate measures the arrays in memory, so a
    writer that changes values on the way to disk passes all of them; that is how
    issue #32 shipped. A mismatch of grid, band count, type or nodata raises.
    """
    paths = [Path(p) for p in paths]
    grid = _islands(paths)
    meta = grid["meta"]
    height, width, count = grid["height"], grid["width"], meta["count"]
    n = 0
    with rasterio.open(out) as got:
        if (got.height, got.width, got.count, got.dtypes[0]) != (height, width, count, meta["dtype"]):
            raise ValueError(f"mosaic is {got.count}x{got.height}x{got.width} {got.dtypes[0]}, "
                             f"islands make {count}x{height}x{width} {meta['dtype']}")
        if not got.transform.almost_equals(grid["transform"]):
            raise ValueError("mosaic is not on the islands' grid")
        if got.nodata != meta["nodata"]:
            raise ValueError(f"mosaic declares nodata {got.nodata}, islands {meta['nodata']}")
        srcs = [rasterio.open(p) for p in paths]
        try:
            for top in range(0, height, rows):
                h = min(rows, height - top)
                expected = np.zeros((count, h, width), dtype=meta["dtype"])
                for src, (col, row), (ih, iw) in zip(srcs, grid["offsets"], grid["shapes"], strict=True):
                    r0, r1 = max(top, row), min(top + h, row + ih)
                    if r0 >= r1:
                        continue
                    data = src.read(window=rasterio.windows.Window(0, r0 - row, iw, r1 - r0))
                    target = expected[:, r0 - top:r1 - top, col:col + iw]
                    expected[:, r0 - top:r1 - top, col:col + iw] = place(target, data)
                actual = got.read(window=rasterio.windows.Window(0, top, width, h))
                n += int((actual != expected).sum())
        finally:
            for s in srcs:
                s.close()
    return n


def band_totals(path: Path, *, classes: tuple[int, ...] = (), every_value: bool = False,
                rows: int = 1024) -> list[dict]:
    """Per band of a written raster, the totals its statistics are made of.

    For each band: `nonzero_km2`, the ground area of the pixels holding anything;
    `percent_km2`, each pixel's area weighted by its value / 100 (a sealing
    percentage turned into km2 sealed); `sum`, the plain sum of the values (square
    metres, on a layer whose cells hold m2 built); and `class_km2[c]`, the area of
    the pixels holding class code `c`, for each code asked for. With `every_value`, the
    first band of a one-byte layer also gets `value_km2`: 256 areas, one for each value.

    Areas integrate row by row with each row's own pixel area, as `raster.area_km2`
    and `raster.weighted_km2` do (CLAUDE.md #2: a pixel is a fixed size in degrees,
    so its ground area shrinks with latitude). Read one strip of `rows` rows at a
    time, for the same reason as `differences`: a whole 10 m mosaic does not fit in
    memory comfortably.
    """
    from .raster import row_areas_m2

    with rasterio.open(path) as src:
        totals = [{"nonzero_km2": 0.0, "percent_km2": 0.0, "sum": 0.0,
                   "class_km2": {c: 0.0 for c in classes}} for _ in range(src.count)]
        if every_value:
            totals[0]["value_km2"] = np.zeros(256)
        for top in range(0, src.height, rows):
            window = rasterio.windows.Window(0, top, src.width, min(rows, src.height - top))
            data = src.read(window=window)
            # One area per row, in km2. A row's (mask * area) summed is the row's
            # count times its area, which avoids a strip-sized float product.
            cell = row_areas_m2((data.shape[1], 1),
                                rasterio.windows.transform(window, src.transform)).ravel() / 1e6
            if every_value:
                r, c = np.nonzero(data[0])                  # most of a mosaic is sea
                counts = np.bincount(r * 256 + data[0][r, c], minlength=256 * data.shape[1])
                totals[0]["value_km2"] += cell @ counts.reshape(-1, 256)
            for band, t in zip(data, totals, strict=True):
                t["nonzero_km2"] += float((band != 0).sum(axis=1) @ cell)
                per_row = band.sum(axis=1, dtype=np.float64)
                t["percent_km2"] += float(per_row @ cell) / 100
                t["sum"] += float(per_row.sum())
                for c in classes:
                    t["class_km2"][c] += float((band == c).sum(axis=1) @ cell)
    return totals
