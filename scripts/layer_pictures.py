"""Draw viewer/pictures/ — one town in each of the seven layers, for the first table of
the page about the data.

    python scripts/layer_pictures.py                 # the seven layers
    python scripts/layer_pictures.py --photograph    # also fetch the aerial photograph

The same square of ground, five kilometres wide, over Vecindario on Gran Canaria: a dense
town, scattered houses and greenhouses side by side, so every layer looks different. Each
picture follows the rules of scripts/social_image.py: full-resolution pixels only (never
the overviews, which paint a coarse cell if it holds ANY building, CLAUDE.md #13), shrunk
by averaging so that a half-covered picture pixel comes out at half strength, and scaled
to metres so that the town is not stretched. The colours are the map's own (viewer/app.js),
on the page's dark background. No number is drawn: the figure gate cannot read a picture.

Run it again after any rebuild. Each file carries a digest of its layer's published
statistics (every area, by island and year) at the time it was drawn, and
tests/test_publish.py fails when those are no longer the published ones.

The photograph is PNOA, by the Instituto Geográfico Nacional (CC BY 4.0 scne.es), fetched
from its public map service. It is kept, not redrawn: it shows the place, not our data.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import encoding as enc  # noqa: E402
from sensisat import facts  # noqa: E402
from sensisat.catalog import mosaic_path  # noqa: E402
from sensisat.config import EARTH_MERIDIONAL_M_PER_DEG, PROCESSED, ROOT, pixel_area_m2  # noqa: E402

OUT = ROOT / "viewer" / "pictures"
CENTRE = (-15.445, 27.845)       # lon, lat
SIDE_M = 5000.0
SIZE = 360                       # shown at half this size, so it stays sharp on a phone
SUPERSAMPLE = 4
STATISTICS_KEY = "Layer statistics when drawn"

BACKGROUND = (38, 49, 60)        # about.css: figure .empty
BUILT, UNDATED, GREENHOUSE = (255, 178, 0), (150, 110, 220), (80, 210, 140)   # app.js C
UNCHANGED, GAINED, LOST = (110, 122, 134), (80, 210, 140), (255, 90, 60)
SEALED = [(0, BACKGROUND), (1, (255, 245, 200)), (30, (255, 190, 90)), (60, (240, 120, 50)), (100, (150, 25, 20))]
SURFACE = [(0, BACKGROUND), (1, (255, 245, 200)), (1500, (255, 180, 70)), (4000, (230, 100, 40)),
           (8500, (140, 20, 20))]
LAYERS = ["buildings-dated", "settlement-era-a", "settlement-era-b", "covered-agriculture",
          "density-current", "density-trend", "loss-events"]


def statistics_digest(layer: str) -> str:
    """Of every published number of the layer: its total alone would miss a change of year."""
    return hashlib.sha256(json.dumps(facts.stats()[layer], sort_keys=True).encode()).hexdigest()[:16]


def paint(layer: str, values: np.ndarray) -> np.ndarray:
    stops = {"density-current": SEALED, "density-trend": SURFACE}.get(layer)
    if stops:
        at = [v for v, _ in stops]
        return np.stack([np.interp(values, at, [c[i] for _, c in stops]) for i in range(3)], axis=-1)
    rgb = np.empty(values.shape + (3,))
    rgb[:] = BACKGROUND
    if layer == "loss-events":
        for codes, colour in (((10, 11, 12), UNCHANGED), ((1,), GAINED), ((2,), LOST)):
            rgb[np.isin(values, codes)] = colour
    elif layer == "covered-agriculture":
        rgb[values > 0] = GREENHOUSE
    else:
        rgb[values != enc.NOT_BUILT] = BUILT
        if layer != "settlement-era-b":          # its codes are half-years, and none means "unknown"
            rgb[values == enc.UNDATED] = UNDATED
    return rgb


def picture(layer: str, path: Path) -> np.ndarray:
    """SIZE x SIZE pixels of ground, each the mean of the layer's pixels inside it."""
    import rasterio
    from rasterio.windows import Window

    lon, lat = CENTRE
    n = SIZE * SUPERSAMPLE
    with rasterio.open(path) as src:
        px = src.transform.a
        north_south = px * EARTH_MERIDIONAL_M_PER_DEG
        east_west = pixel_area_m2(px, lat) / north_south
        metres = (np.arange(n) - n / 2 + .5) * SIDE_M / n
        cols = np.floor((lon - src.transform.c) / px + metres / east_west).astype(int)
        rows = np.floor((src.transform.f - lat) / px + metres / north_south).astype(int)
        # The newest date is the last band in the two layers with a band per date.
        band = src.count if layer in ("density-trend", "loss-events") else 1
        window = Window(cols[0], rows[0], cols[-1] - cols[0] + 1, rows[-1] - rows[0] + 1)
        stored = src.read(band, window=window)       # full resolution: no out_shape, no overview
    if stored.shape != (window.height, window.width):
        raise SystemExit("the picture reaches outside the raster — move CENTRE")
    rgb = paint(layer, stored[np.ix_(rows - rows[0], cols - cols[0])])
    return rgb.reshape(SIZE, SUPERSAMPLE, SIZE, SUPERSAMPLE, 3).mean(axis=(1, 3))


def photograph():
    import requests
    from PIL import Image

    from sensisat.config import HTTP_HEADERS
    lon, lat = CENTRE
    up = SIDE_M / 2 / EARTH_MERIDIONAL_M_PER_DEG
    across = SIDE_M / 2 / (pixel_area_m2(1e-4, lat) / (1e-4 * EARTH_MERIDIONAL_M_PER_DEG) * 1e4)
    r = requests.get("https://www.ign.es/wms-inspire/pnoa-ma", headers=HTTP_HEADERS, timeout=60, params={
        "service": "WMS", "version": "1.1.1", "request": "GetMap", "layers": "OI.OrthoimageCoverage",
        "styles": "", "srs": "EPSG:4326", "bbox": f"{lon - across},{lat - up},{lon + across},{lat + up}",
        "width": SIZE, "height": SIZE, "format": "image/jpeg"})
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photograph", action="store_true", help="fetch the aerial photograph again")
    args = ap.parse_args()

    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    missing = [name for name in LAYERS if not mosaic_path(PROCESSED, name).exists()]
    if missing:
        print(f"not in {PROCESSED}: {', '.join(missing)} — run scripts/build.py first")
        return 1
    OUT.mkdir(exist_ok=True)
    for name in LAYERS:
        meta = PngInfo()
        meta.add_itxt("Copyright", "SensiSat, CC BY 4.0, https://sensisat.org")
        meta.add_itxt(STATISTICS_KEY, statistics_digest(name))
        im = Image.fromarray(np.rint(picture(name, mosaic_path(PROCESSED, name))).astype("uint8"))
        im.quantize(64).save(OUT / f"{name}.png", optimize=True, pnginfo=meta)
    if args.photograph:
        photograph().save(OUT / "place.jpg", quality=82, optimize=True)
    for p in sorted(OUT.iterdir()):
        print(f"  {p.relative_to(ROOT)}: {p.stat().st_size / 1024:.0f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
