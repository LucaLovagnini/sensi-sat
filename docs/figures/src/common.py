"""Shared helpers for the documentation figures.

This is now a thin layer over the `sensisat` package so there is one download
cache and one implementation of the geometry maths. It keeps the names the figure
scripts already use.

Install the package once (editable) so these imports resolve from anywhere:

    pip install -e .
"""

from __future__ import annotations

import numpy as np

from sensisat.config import (
    CANARIES_BBOX,
    ESRI_LIGHT_GRAY as ESRI_GRAY,
    ESRI_SATELLITE as ESRI_SAT,
    FIGURES as FIG,
    HTTP_HEADERS as UA,
    RAW,
    ROOT,
)
from sensisat.datasets import wsf
from sensisat.raster import area_km2, read_window, row_areas_m2, to_web_mercator
from sensisat.tiles import basemap_window, mosaic, tile_bounds_3857, tile_xy

DATA = RAW / "wsf_evolution"
#: The box these figures were drawn with on 2026-09-19, in degrees: west, south, east,
#: north. Not `ISLAND_BBOX`, which is wider and adds a square kilometre of settled land:
#: the pictures state what is inside this one. The text of docs/concepts.md beside them is not
#: computed from it, and differs in the last digit of the growth to 2015.
GC_BBOX = (-15.87, 27.71, -15.33, 28.20)
GRAN_CANARIA_TILES = [(-16, 26), (-16, 28)]

# A WSF Evolution pixel is 0.00026949 deg square: ~30 m north-south but only ~26.5 m
# east-west at 28 N, so ~793 m2 rather than the nominal 900 m2. The value of 2026-09-19,
# kept for the same reason; new code passes a transform to `km2`.
PX_AREA_M2 = 793.0

# The basemap credits are the providers' own strings (each service's copyrightText,
# read 2026-12-01; the same ones viewer/app.js shows). The map streams these tiles, but
# a saved figure keeps a copy of them, so the caption says whose pixels they are and
# that SensiSat's CC BY 4.0 does not cover them (LICENSE-DATA.md, issue #25). It used
# to say "streamed, not stored", which is true of the map and not of the image.
ESRI_CREDIT_GRAY = "World Light Gray: Esri, HERE, Garmin, © OpenStreetMap contributors, and the GIS user community"
ESRI_CREDIT_SAT = "World Imagery: Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community"
ESRI_NOTE = "Basemap pixels in this image are Esri's and its licensors', not covered by SensiSat's CC BY 4.0."

ATTRIBUTION = (
    f"Basemaps — {ESRI_CREDIT_GRAY}; {ESRI_CREDIT_SAT}.\n"
    f"{ESRI_NOTE} Overlay: WSF Evolution © DLR, CC-BY-4.0."
)

__all__ = [
    "ROOT", "DATA", "FIG", "UA", "GC_BBOX", "GRAN_CANARIA_TILES", "PX_AREA_M2", "ATTRIBUTION",
    "ESRI_CREDIT_GRAY", "ESRI_CREDIT_SAT", "ESRI_NOTE",
    "ESRI_SAT", "ESRI_GRAY", "CANARIES_BBOX",
    "fetch_wsf_evo", "load_wsf_evo", "built_by", "km2",
    "tile_xy", "tile_bounds_3857", "mosaic", "basemap_window", "overlay_on",
]


def fetch_wsf_evo(tiles=None):
    """Download the WSF Evolution tiles covering Gran Canaria (cached)."""
    return wsf.fetch_tiles("wsf_evolution", GC_BBOX, tiles=tiles or GRAN_CANARIA_TILES, quiet=True)


def load_wsf_evo(bbox=GC_BBOX):
    """(array of 'year first built' with 0 = never, transform, crs) for bbox."""
    return wsf.load("wsf_evolution", bbox, paths=fetch_wsf_evo())


def built_by(arr, year):
    return (arr > 0) & (arr <= year)


def km2(mask, transform=None) -> float:
    """Area of a mask in km2.

    With a transform, the area is integrated row by row (correct). Without one,
    the older flat approximation is used so existing figure captions stay
    reproducible; pass the transform in new code.
    """
    if transform is not None:
        return area_km2(mask, transform)
    return float(np.asarray(mask).sum()) * PX_AREA_M2 / 1e6


def overlay_on(arr, tr, crs, bounds_3857, width, height):
    """Nearest-neighbour reprojection of the overlay onto a Web-Mercator mosaic."""
    return to_web_mercator(arr, tr, crs, bounds_3857, width, height)
