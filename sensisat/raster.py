"""Reading, windowing and measuring rasters.

Two things here are easy to get wrong and are therefore done explicitly:

1. **Area on a geographic grid.** WSF and most of our sources are in EPSG:4326,
   where a pixel is a fixed number of degrees, so its ground area shrinks as
   latitude increases. `area_km2` integrates the true area row by row instead of
   multiplying a pixel count by a nominal 30x30 m.
2. **Resampling of categorical data.** "Year first built" and class labels must
   never be averaged. Every reprojection here uses nearest-neighbour.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import rasterio
import rasterio.windows
from rasterio.merge import merge
from rasterio.transform import Affine, from_bounds
from rasterio.warp import Resampling, reproject

from .config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG

BBox = tuple[float, float, float, float]  # lon_min, lat_min, lon_max, lat_max


def read_window(paths: list[Path] | list[str], bbox: BBox, nodata=0):
    """Merge the given tiles over `bbox`, every pixel in its own place.

    Returns (array, transform, crs). `bbox` is in the tiles' own coordinates. The result
    covers it and up to one source pixel more on each side.

    rasterio's merge reads just the requested window from each file, so passing a
    whole archipelago's worth of tiles and asking for one island is cheap. But it returns
    the corner of the box it was asked for as the position of the first pixel, wherever
    that pixel really begins, so a box that starts inside a pixel moves the picture by up
    to one pixel (issue #69: the GHSL layer was drawn 46 m north and 41 m east of its
    place). So the box asked for is first widened to whole pixels of the source (`_outward`).
    """
    srcs = [rasterio.open(p) for p in paths]
    try:
        arr, transform = merge(srcs, bounds=_outward(bbox, srcs), nodata=nodata)
        return arr[0], transform, srcs[0].crs
    finally:
        for s in srcs:
            s.close()


#: How far, in pixels, a position may be from a whole number and still count as one. Corners
#: are stored in floating point: over a few million pixels the error reaches some 1e-5.
_WHOLE = 1e-3


def _outward(bounds: BBox, srcs) -> BBox:
    """`bounds` widened to the edges of the sources' own pixels.

    Tiles that do not share one lattice (the same pixel size, a whole number of pixels
    apart) are refused: no box can be right for all of them. `place_tiles` takes those.
    """
    t = srcs[0].transform
    px, py = t.a, -t.e
    for s in srcs[1:]:
        cols, rows = (s.transform.c - t.c) / px, (t.f - s.transform.f) / py
        if (abs(s.transform.a / px - 1) > 1e-9 or abs(s.transform.e / t.e - 1) > 1e-9
                or max(abs(cols - round(cols)), abs(rows - round(rows))) > _WHOLE):
            raise ValueError(f"{s.name} is not on the pixel grid of {srcs[0].name}, so the two cannot "
                             "be joined without moving one of them: use place_tiles")
    west, south, east, north = bounds
    return (t.c + math.floor((west - t.c) / px + _WHOLE) * px,
            t.f - math.ceil((t.f - south) / py - _WHOLE) * py,
            t.c + math.ceil((east - t.c) / px - _WHOLE) * px,
            t.f - math.floor((t.f - north) / py + _WHOLE) * py)


def place_tiles(paths: list[Path] | list[str], transform: Affine, shape: tuple[int, int],
                crs="EPSG:4326", nodata=0) -> np.ndarray:
    """The tiles' values on the given grid, each tile placed by itself from its own corner.

    Every pixel of the grid takes the value of the source pixel its centre falls in
    (nearest-neighbour, so a year is copied and never computed). Where tiles overlap, the
    first one with a value there wins.

    For values wanted on a grid that is not the source's. `read_window` answers on the
    source's own pixels, and needs all the tiles to share them; here neither is needed,
    because positions are compared in degrees and only the last step picks a pixel. It
    replaced a plain rasterio merge that moved each tile to fit the box asked for: on Gran
    Canaria the years south of 28.01 N were drawn one 30 m row too far north (issue #69).
    """
    height, width = shape
    lons = transform.c + (np.arange(width) + 0.5) * transform.a
    lats = transform.f + (np.arange(height) + 0.5) * transform.e
    out = None
    for path in paths:
        with rasterio.open(path) as src:
            if src.crs != rasterio.crs.CRS.from_user_input(crs):
                raise ValueError(f"{path} is in {src.crs}, the grid in {crs}")
            if out is None:
                out = np.full(shape, nodata, dtype=src.dtypes[0])
            cols = np.floor((lons - src.transform.c) / src.transform.a).astype(int)
            rows = np.floor((lats - src.transform.f) / src.transform.e).astype(int)
            in_c = np.flatnonzero((cols >= 0) & (cols < src.width))
            in_r = np.flatnonzero((rows >= 0) & (rows < src.height))
            if not in_c.size or not in_r.size:
                continue
            c0, r0 = cols[in_c[0]], rows[in_r[0]]
            data = src.read(1, window=rasterio.windows.Window(
                c0, r0, cols[in_c[-1]] - c0 + 1, rows[in_r[-1]] - r0 + 1))
            # The pixels of the grid under this tile are one rectangle.
            region = out[in_r[0]:in_r[-1] + 1, in_c[0]:in_c[-1] + 1]
            values = data[np.ix_(rows[in_r] - r0, cols[in_c] - c0)]
            np.copyto(region, values, where=region == nodata)
    if out is None:
        raise ValueError("no tiles were given")
    return out


def pixel_size_deg(transform: Affine) -> tuple[float, float]:
    return abs(transform.a), abs(transform.e)


def row_areas_m2(shape: tuple[int, int], transform: Affine) -> np.ndarray:
    """Ground area of one pixel in each raster row, for a geographic (degree) grid.

    Returned shape is (height, 1) so it broadcasts against the raster.
    """
    height, _ = shape
    dx_deg, dy_deg = pixel_size_deg(transform)
    # Latitude at the centre of each row.
    rows = np.arange(height) + 0.5
    lats = transform.f + transform.e * rows
    ns = dy_deg * EARTH_MERIDIONAL_M_PER_DEG
    ew = dx_deg * EARTH_EQUATORIAL_M_PER_DEG * np.cos(np.radians(lats))
    return (ns * ew).reshape(height, 1)


def area_km2(mask: np.ndarray, transform: Affine) -> float:
    """Area of the True pixels of a boolean mask, in km2, latitude-corrected."""
    if mask.dtype != bool:
        mask = mask.astype(bool)
    return float((mask * row_areas_m2(mask.shape, transform)).sum() / 1e6)


def weighted_km2(values: np.ndarray, transform: Affine) -> float:
    """Area-weighted sum for fractional rasters (e.g. 0-100 % sealed) -> km2."""
    return float((values * row_areas_m2(values.shape, transform)).sum() / 1e6)


def is_geographic(crs) -> bool:
    try:
        return bool(crs and crs.is_geographic)
    except AttributeError:
        return False


def to_web_mercator(arr: np.ndarray, transform: Affine, crs, bounds_3857, width: int, height: int,
                    nodata=0, resampling: Resampling = Resampling.nearest) -> np.ndarray:
    """Reproject onto an explicit EPSG:3857 grid (used to overlay on basemap tiles)."""
    dst = np.zeros((height, width), dtype=arr.dtype)
    reproject(
        arr, dst,
        src_transform=transform, src_crs=crs,
        dst_transform=from_bounds(*bounds_3857, width, height), dst_crs="EPSG:3857",
        resampling=resampling, src_nodata=nodata, dst_nodata=nodata,
    )
    return dst


def resample_to(arr: np.ndarray, transform: Affine, crs,
                ref_transform: Affine, ref_shape: tuple[int, int], ref_crs,
                nodata=0, resampling: Resampling = Resampling.nearest, **gdal_options) -> np.ndarray:
    """Put `arr` onto the grid of another raster, so the two can be compared pixel by pixel.
    `gdal_options` go to GDAL's warper as they are.

    `tolerance=0` makes GDAL work out the position of every pixel. By default it works out a
    few in each row and draws straight lines between them, allowing an error of an eighth of
    a pixel: enough to pick the neighbour for 4 % of the coloured pixels of the 20 m change
    layer on La Gomera and El Hierro (issue #69).
    """
    dst = np.zeros(ref_shape, dtype=arr.dtype)
    reproject(
        arr, dst,
        src_transform=transform, src_crs=crs,
        dst_transform=ref_transform, dst_crs=ref_crs,
        resampling=resampling, src_nodata=nodata, dst_nodata=nodata, tolerance=0,
        **gdal_options,
    )
    return dst


def fraction_grid(mask: np.ndarray, transform: Affine, crs, cell_deg: float = 0.001):
    """Share of each coarse cell that is built (0..1), plus its transform.

    This is the bridge between EXTENT products (10/30 m pixels containing
    settlement) and SURFACE products (m2 built per 100 m cell): summing the
    fractions gives surface, counting cells above a threshold gives extent.
    `cell_deg` of 0.001 deg is roughly 100 m.
    """
    dx, dy = pixel_size_deg(transform)
    fy = max(1, int(round(cell_deg / dy)))
    fx = max(1, int(round(cell_deg / dx)))
    h, w = mask.shape
    hh, ww = (h // fy) * fy, (w // fx) * fx
    block = mask[:hh, :ww].astype(np.float32).reshape(hh // fy, fy, ww // fx, fx)
    frac = block.mean(axis=(1, 3))
    coarse_transform = Affine(transform.a * fx, transform.b, transform.c,
                              transform.d, transform.e * fy, transform.f)
    return frac, coarse_transform


def iou(a: np.ndarray, b: np.ndarray) -> float:
    """Intersection over union of two boolean masks: both-built / either-built.

    Plain agreement is useless here because ~95 % of pixels are 'neither built',
    which would score any two maps above 0.9. IoU only looks at the union of what
    the two maps call built.
    """
    a, b = a.astype(bool), b.astype(bool)
    union = np.logical_or(a, b).sum()
    if union == 0:
        return float("nan")
    return float(np.logical_and(a, b).sum() / union)


def write_cog(path: Path, arr: np.ndarray, transform: Affine, crs, *,
              nodata=0, compress: str = "deflate", predictor: int = 2,
              band_descriptions: list[str] | None = None, tags: dict | None = None,
              resampling: Resampling = Resampling.nearest) -> Path:
    """Write a dense (never sparse), tiled, overview-bearing Cloud-Optimized GeoTIFF.

    Accepts a 2D array (one band) or a 3D array shaped (bands, height, width), so a
    year layer can ship its provenance band, and a trend layer its epochs, inside
    one file that the viewer fetches once.

    **Why this goes through GDAL's COG driver rather than adding overviews to a
    plain GeoTIFF.** A COG is not just a GeoTIFF with overviews in it - the *order
    of the bytes* is the whole point. A reader on the other side of an HTTP range
    request has to be able to fetch the header, learn the layout, and then ask for
    exactly the tiles it needs. That requires the overviews to be laid out before
    the full-resolution image. Building overviews in place after writing leaves
    them at the end, and `rio cogeo validate --strict` rejects the result with "the
    offset of the first block of the main resolution image should be after the one
    of the overview of index 4" - which is precisely the failure this replaced.

    **SPARSE_OK is deliberately NOT used**, although it looks like exactly the right
    option for islands surrounded by ocean. It writes zero-length entries in the
    tile offset table for all-nodata blocks, and geotiff.js - the library every
    browser-side COG reader is built on - cannot read those: it fails with
    "Cannot read properties of undefined (reading 'offset')" and the layer never
    renders. Measured, it was not buying much anyway: Gran Canaria's building layer
    is 1.435 MiB sparse and 1.513 MiB dense, a 5 % difference, because DEFLATE
    already compresses a 256x256 block of ocean to a few dozen bytes. Five percent
    is not worth a file the intended client cannot open.

    Overviews default to nearest resampling; callers pass `Resampling.mode` for
    categorical layers (so sparse features survive zooming out without inventing
    values) and `Resampling.average` for the continuous ones. See
    `sensisat.layers.Built`.

    **`nodata` goes on the output file only, never on the in-memory source.**
    *Nodata* is the value a file declares to mean "nothing measured here": readers
    skip it, and GDAL leaves it out when it builds the overviews. rio-cogeo copies
    the source through GDAL's *warper* (its reprojection engine; nothing is
    reprojected here, but every pixel still passes through it). Given a source
    nodata of 0, the warper counts a pixel as measured when ANY of its bands is
    non-zero, and then will not write a measured 0, because 0 would read back as
    "nothing measured": it bumps it to 1. So in a multi-band file every 0 sitting
    beside a non-zero band became 1. On `loss-events`, where 1 is the class "new
    built-up cover", that painted 92.9 km2 of new cover against the 1.95 km2 in the
    layer's own statistics (issue #32). Declared on the destination profile
    instead, the value reaches the output file and its overviews without passing
    through the warper. Single-band files come out byte-identical either way
    (measured), so only the multi-band layers change. `qa.readback` reopens every
    written file and compares it with the array: the check that would have caught
    this, since every other gate looks at the array in memory.
    """
    from rasterio.io import MemoryFile
    from rio_cogeo.cogeo import cog_translate

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stack = arr if arr.ndim == 3 else arr[np.newaxis, ...]
    count, height, width = stack.shape

    src_profile = {
        "driver": "GTiff", "height": height, "width": width, "count": count,
        "dtype": stack.dtype.name, "crs": crs, "transform": transform,
    }
    dst_profile = {
        "driver": "GTiff", "tiled": True, "blockxsize": 256, "blockysize": 256,
        "compress": compress, "predictor": predictor,
    }
    if nodata is not None:
        dst_profile["nodata"] = nodata
    with MemoryFile() as memfile:
        with memfile.open(**src_profile) as tmp:
            tmp.write(stack)
            if band_descriptions:
                for i, description in enumerate(band_descriptions, 1):
                    tmp.set_band_description(i, description)
            if tags:
                tmp.update_tags(**{k: str(v) for k, v in tags.items()})
        with memfile.open() as src:
            cog_translate(
                src, path, dst_profile,
                overview_resampling=resampling.name,
                forward_band_tags=True,
                use_cog_driver=True,
                quiet=True,
            )

    # Band descriptions and tags are set on the in-memory source above and survive
    # the translate (verified). They cannot be added afterwards: GDAL refuses to
    # reopen a finished COG for writing, because editing it would break the byte
    # layout that makes it a COG at all.
    return path


def describe(path: Path) -> dict:
    """Small summary of a raster file, for the evaluation tables."""
    with rasterio.open(path) as src:
        dx, dy = abs(src.transform.a), abs(src.transform.e)
        lat_mid = src.bounds.bottom + (src.bounds.top - src.bounds.bottom) / 2
        approx_m = math.sqrt(dx * EARTH_MERIDIONAL_M_PER_DEG * dy * EARTH_EQUATORIAL_M_PER_DEG
                             * math.cos(math.radians(lat_mid))) if src.crs and src.crs.is_geographic else dx
        return {
            "path": str(path),
            "MiB": round(Path(path).stat().st_size / 1048576, 3),
            "width": src.width, "height": src.height,
            "dtype": src.dtypes[0], "nodata": src.nodata,
            "crs": str(src.crs),
            "pixel_deg": round(dx, 8) if src.crs and src.crs.is_geographic else None,
            "pixel_m_approx": round(approx_m, 1),
            "overviews": src.overviews(1),
            "bounds": tuple(round(v, 4) for v in src.bounds),
        }
