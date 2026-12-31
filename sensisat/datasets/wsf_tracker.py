"""WSF Tracker (DLR + MindEarth) — 10 m, twice a year. Release 2607, up to July 2026.

**We build from a copy on disk, never from the producer's server.** The producer keeps only
the newest release and deletes the one before it, about every six months: the release behind
our maps of 2026 disappeared on 2026-12-10 (issue #58). `scripts/fetch_wsf_tracker.py` saves
the part with the islands under data/raw/wsf_tracker/, one file an island, about 2 MB in all.
The name of the release and the checksums of its values are written below, so a build uses
that release and no other. Moving to a newer one is a change of data: the producer revises
the past too (2607 no longer has 11 km2 that the release before it called built), so somebody
must compare the two first.

Encoding, from the producer's own README and array metadata (read 2026-12-26):
    uint8, 0 = no settlement or no data, 1..N = the EARLIEST half-yearly date at which
    built-up was detected. 1 = 2016-07-01, 2 = 2017-01-01, ..., 21 = 2026-07-01.
    N = 2 x (YY - 16) + (1 if MM is 07), for a release called World_WSF_YYMM.
    The grid is 1,536,433 x 4,007,502 pixels. Its zoomed-out copies (levels 1 to 11) hold the
    MEDIAN date of the pixels below, so only level 0, the full picture, can be measured.
The release before it was int8 and its copies held the earliest date. We never read them.

Two consequences worth stating plainly:

- Like WSF Evolution, this is a **growth-only** encoding. A pixel keeps the epoch
  it was first seen built, forever. It cannot express demolition, so it cannot
  show the La Palma 2021 lava burial either. No product in the WSF family can.
- Epoch 1 is a **baseline**, not a change: it carries everything already built by
  July 2016, i.e. most of the Canaries' footprint.

Produced from Sentinel-1 and Sentinel-2 inside Google Earth Engine, but
distributed openly — we consume the product, not the compute.

License: CC BY 4.0. Source: https://source.coop/mindearth/wsf
"""

from __future__ import annotations

import hashlib
from functools import cache
from pathlib import Path

import numpy as np
from rasterio.transform import Affine

from ..config import ISLAND_BBOX, RAW

NAME = "WSF Tracker (DLR + MindEarth)"
MEASURE = "extent"
ENCODING = "epoch first built"
RESOLUTION_M = 10
LICENSE = "CC BY 4.0"
SOURCE_URL = "https://source.coop/mindearth/wsf"

RELEASE = "World_WSF_2607"
#: SHA-256 of each island's values, row by row, so another compression of the same values
#: passes and another release does not.
VALUES_SHA256 = {
    "El Hierro": "a0d6e3c674ee2adf256e2057d9a42ec37afafa3fe4dfbf8050eb89d9e15e8863",
    "La Palma": "a67d751442b3893bceeb2237591027b463479b2a1a60ccbe7fcc3ede7148120a",
    "La Gomera": "5ca80e87f4e7c6e0fab422d80d2cc87b912ee325e00cd35c65ddfc6847dfad80",
    "Tenerife": "e1139efbe55fc964f3ce0d8da5d16e1521f053f61eeb517330816eb42240875d",
    "Gran Canaria": "469e9e11a9a489d42d3fab71096ebfbcf434ea11020e909e99d1d22a2c9f512f",
    "Fuerteventura": "2381335d353dc8bbd333f0789d38e3f6d1fc66f890c51a6d87d4581f53c461aa",
    "Lanzarote": "d54197078546f56a21e5c678c0c1fb3da1bd9277886b773e809bcf96d7fd205e",
    "La Graciosa": "fe5d1ef8ccfe655f62698210a29ca7d31ae8a74486a832f67a5121d02b94a591",
}
#: What M0 measured in September 2026. Its numbers stay in the documents as they were, and
#: the analyses behind them ask for it by name, so that none can be run again on other data.
M0_RELEASE = "World_WSF_20160701-20260101"

BUCKET = "us-west-2.opendata.source.coop"
PREFIX = "mindearth/wsf"
REGION = "us-west-2"

PIXEL_DEG = 8.983152841195216e-05
ORIGIN_LON = -180.00001488697754
ORIGIN_LAT = 78.0100585990529
SHAPE = (1536433, 4007502)
#: The store keeps the picture in blocks of this many rows and columns ("chunks"), counted from
#: its first corner (read 2026-12-31). One that is missing reads as zeros, without an error.
BLOCKS = (512, 512)


def epochs_in(release: str) -> int:
    """How many half-years a release holds, by the producer's own formula."""
    yymm = release.rsplit("_", 1)[-1]
    if len(yymm) != 4 or yymm[2:] not in ("01", "07"):
        raise ValueError(f"{release!r} does not end in a year and January or July (YYMM)")
    return 2 * (int(yymm[:2]) - 16) + (yymm[2:] == "07")


N_EPOCHS = epochs_in(RELEASE)


def epoch_to_decimal_year(epoch: int) -> float:
    """1 -> 2016.5 (July 2016), 2 -> 2017.0, ..., 21 -> 2026.5."""
    return 2016.0 + 0.5 * epoch


def epoch_to_label(epoch: int) -> str:
    year = 2016 + (epoch - 1) // 2
    return f"{year}-07" if epoch % 2 == 1 else f"{year + 1}-01"


#: The newest map's date, "2026-07": for every text that says how far the layer goes.
LAST_LABEL = epoch_to_label(N_EPOCHS)


def epochs_up_to(decimal_year: float) -> int:
    """Highest epoch index whose date is <= the given decimal year."""
    return max(0, min(N_EPOCHS, int((decimal_year - 2016.0) / 0.5)))


def window_for(bbox) -> tuple[slice, slice, Affine]:
    """Row/column slices of the producer's grid covering bbox, plus the transform of that window."""
    px, lon0, lat0 = PIXEL_DEG, ORIGIN_LON, ORIGIN_LAT
    lon_min, lat_min, lon_max, lat_max = bbox
    col0 = max(0, int((lon_min - lon0) / px))
    col1 = int(np.ceil((lon_max - lon0) / px))
    row0 = max(0, int((lat0 - lat_max) / px))
    row1 = int(np.ceil((lat0 - lat_min) / px))
    transform = Affine(px, 0.0, lon0 + col0 * px, 0.0, -px, lat0 - row0 * px)
    return slice(row0, row1), slice(col0, col1), transform


def island_path(island: str, release: str = RELEASE) -> Path:
    from ..catalog import _slug
    return RAW / "wsf_tracker" / release / f"{_slug(island)}.tif"


@cache
def _island(island: str) -> np.ndarray:
    """One island's values from our copy, checked against the checksum above."""
    import rasterio

    path = island_path(island)
    if not path.exists():
        raise FileNotFoundError(
            f"{path} is missing. WSF Tracker is read from a copy of our own, because its producer deletes "
            f"each release: `python scripts/fetch_wsf_tracker.py` saves {RELEASE} while it is still there")
    with rasterio.open(path) as src:
        values = src.read(1)
    rows, cols, _ = window_for(ISLAND_BBOX[island])
    if (values.shape != (rows.stop - rows.start, cols.stop - cols.start)
            or hashlib.sha256(values.tobytes()).hexdigest() != VALUES_SHA256[island]):
        raise ValueError(f"{path} does not hold the values of {RELEASE} that this code was written for")
    values.setflags(write=False)                     # shared by every caller of this process
    return values


def load(bbox, *, release: str = RELEASE):
    """Return (array of epoch indices, transform, crs) for a box inside one island's own box.

    `release` is for code whose results belong to one release (the analyses of M0). Asked for
    another than the one we build from, this refuses.
    """
    if release != RELEASE:
        raise LookupError(f"this was measured on {release}, which its producer has deleted. On {RELEASE} it "
                          "would give other numbers and write them over the evidence of a past decision")
    rows, cols, transform = window_for(bbox)
    for island, box in ISLAND_BBOX.items():
        r, c, _ = window_for(box)
        if r.start <= rows.start and rows.stop <= r.stop and c.start <= cols.start and cols.stop <= c.stop:
            part = _island(island)[rows.start - r.start:rows.stop - r.start, cols.start - c.start:cols.stop - c.start]
            return part, transform, "EPSG:4326"
    raise ValueError(f"{bbox} is not inside the box of one island, and our copy of WSF Tracker is cut by island")


def store_url(release: str = RELEASE) -> str:
    """Where the producer keeps the full picture of a release."""
    return f"s3://{BUCKET}/{PREFIX}/{release}.zarr/0/wsf_tracker"


def open_store(release: str = RELEASE):
    """The producer's own array, over the network. Only `scripts/fetch_wsf_tracker.py` calls this."""
    import zarr

    # Through zarr's own store: s3fs ties its connections to the event loop that made them,
    # and one made by hand beside zarr's fails much later with a misleading SSL error.
    store = zarr.storage.FsspecStore.from_url(
        store_url(release), read_only=True,
        storage_options={"anon": True, "client_kwargs": {"region_name": REGION}})
    return zarr.open_array(store=store, mode="r")
