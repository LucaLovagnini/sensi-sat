"""The building layer as it was when the accuracy sample was drawn: 10 m pixels.

The published layer has had 5 m pixels since 2026-12-25 (issue #86). A script that asks
"what did the map say here?" about the September 2026 assessment must ask the map that
was assessed: read from the published file, `m3_diagnose.py` paired the old claims with
the new map, and printed "map says new" beside a building dated 1970.

The old file is not kept, and does not have to be. The same register drawn on the same
10 m grid gives it back pixel for pixel (compared with the saved files of all eight
islands on 2026-12-25), and `m3_rescore.py` checks it against all 911 recorded claims
each time it runs. It needs the downloaded register, `data/raw/catastro`.
"""

from __future__ import annotations

import sys
from functools import cache
from pathlib import Path

import numpy as np
import rasterio
from rasterio.io import MemoryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import encoding as enc  # noqa: E402
from sensisat.datasets import cadastre  # noqa: E402
from sensisat.derive import island_mask  # noqa: E402
from sensisat.grid import for_island  # noqa: E402

_KEEP: list[MemoryFile] = []        # a dataset closes when the file under it is dropped


@cache
def ten_metre_map(island: str) -> rasterio.DatasetReader:
    """One island of the 10 m building layer, open for reading as its file was: band 1
    holds the year codes of `sensisat.encoding`."""
    transform, shape = for_island(island)
    years, _, crs = cadastre.year_first_built(island, transform=transform, shape=shape, progress=False)
    years = np.where(island_mask(island, transform, shape, crs), years, enc.NOT_BUILT).astype(enc.DTYPE)
    memory = MemoryFile()
    _KEEP.append(memory)
    with memory.open(driver="GTiff", height=shape[0], width=shape[1], count=1, dtype=enc.DTYPE,
                     crs=crs, transform=transform, nodata=0, tiled=True, compress="deflate") as dst:
        dst.write(years, 1)
    return memory.open()
