"""Draw viewer/pictures/ — one town in each of the seven layers, for the first table of
the page about the data, and one village in the two satellite datasets behind the layer
"Settlement extent to 2015", for the figure that explains why some places have no year.

    python scripts/layer_pictures.py                 # the layers and the village
    python scripts/layer_pictures.py --only loss-events    # one layer
    python scripts/layer_pictures.py --photograph    # also fetch the aerial photographs

The same square of ground, five kilometres wide, over Vecindario on Gran Canaria: a dense
town, scattered houses and greenhouses side by side, so every layer looks different. Each
picture follows the rules of scripts/social_image.py: full-resolution pixels only (never
the overviews, which paint a coarse cell if it holds ANY building, CLAUDE.md #13), shrunk
by averaging so that a half-covered picture pixel comes out at half strength, and scaled
to metres so that the town is not stretched. The colours are the map's own (viewer/app.js
and change.js; tests/test_publish.py compares them), on the page's dark background. No number is drawn: the figure gate cannot read a picture.

Run it again after any rebuild. Each file carries a digest of its layer's published
statistics (every area, by island and year) at the time it was drawn, and
tests/test_publish.py fails when those are no longer the published ones.

What that does not see: it compares statistics, not pixels. Squares moved about inside an
island, with the same area for every year, would pass. So would another file of WSF Evolution,
whose own picture shows places that are in no layer of ours. CI has neither the rasters nor
the tiles, so it cannot look at them; redraw and look at the pictures if either could be new.

The photographs are PNOA, by the Instituto Geográfico Nacional (CC BY 4.0 scne.es), fetched
from its public map service. They are kept, not redrawn: they show the place, not our data.

The village is typical, not picked for effect: of its settled land about a third has no
year, close to the share of all the islands, and WSF Tracker measures less there than WSF
Evolution by an ordinary amount. It has no greenhouse, so none is taken out. Its pictures
lie over the darkened photograph, and need the WSF Evolution tiles in data/raw.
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
UNDATED_BRIGHT = (178, 136, 250)  # the same violet, lighter: it lies over a dark photograph
# change.js CHANGE_CLASSES. The grey is the one of the legend (`swatch`): the map draws it half
# transparent, and over a dark page that would look blue.
UNCHANGED, GAINED, LOST = (195, 201, 206), (90, 200, 255), (255, 70, 70)
DENSER, THINNER = (45, 75, 190), (255, 185, 40)
VILLAGE = (-15.4468, 28.06583)
VILLAGE_M = 900.0
VILLAGE_SIZE = 600               # shown at up to about 430 wide
SEALED = [(0, BACKGROUND), (1, (255, 245, 200)), (30, (255, 190, 90)), (60, (240, 120, 50)), (100, (150, 25, 20))]
SURFACE = [(0, BACKGROUND), (1, (255, 245, 200)), (1500, (255, 180, 70)), (4000, (230, 100, 40)),
           (8500, (140, 20, 20))]
LAYERS = ["buildings-dated", "settlement-era-a", "settlement-era-b", "covered-agriculture",
          "density-current", "density-trend", "loss-events"]
VILLAGE_LAYERS = ["settlement-era-a", "settlement-era-b"]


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
        for code, colour in ((10, UNCHANGED), (11, DENSER), (12, THINNER), (1, GAINED), (2, LOST)):
            rgb[values == code] = colour
    elif layer == "covered-agriculture":
        rgb[values > 0] = GREENHOUSE
    else:
        rgb[values != enc.NOT_BUILT] = BUILT
        if layer != "settlement-era-b":          # its codes are half-years, and none means "unknown"
            rgb[values == enc.UNDATED] = UNDATED
    return rgb


def ground(path: Path, centre=CENTRE, side_m: float = SIDE_M, n: int = SIZE * SUPERSAMPLE,
           last_band: bool = False) -> np.ndarray:
    """n x n points of a square of ground, evenly spaced in metres: the stored value at each."""
    import rasterio
    from rasterio.windows import Window

    lon, lat = centre
    with rasterio.open(path) as src:
        px = src.transform.a
        north_south = px * EARTH_MERIDIONAL_M_PER_DEG
        east_west = pixel_area_m2(px, lat) / north_south
        metres = (np.arange(n) - n / 2 + .5) * side_m / n
        cols = np.floor((lon - src.transform.c) / px + metres / east_west).astype(int)
        rows = np.floor((src.transform.f - lat) / px + metres / north_south).astype(int)
        window = Window(cols[0], rows[0], cols[-1] - cols[0] + 1, rows[-1] - rows[0] + 1)
        stored = src.read(src.count if last_band else 1, window=window)       # full resolution: no out_shape, no overview
    if stored.shape != (window.height, window.width):
        raise SystemExit("the picture reaches outside the raster — move CENTRE")
    return stored[np.ix_(rows - rows[0], cols - cols[0])]


def picture(layer: str, path: Path) -> np.ndarray:
    """SIZE x SIZE pixels of ground, each the mean of the layer's pixels inside it."""
    # The newest date is the last band in the two layers with a band per date.
    rgb = paint(layer, ground(path, last_band=layer in ("density-trend", "loss-events")))
    return rgb.reshape(SIZE, SUPERSAMPLE, SIZE, SUPERSAMPLE, 3).mean(axis=(1, 3))


def village(photo: np.ndarray) -> dict[str, np.ndarray]:
    """The three pictures drawn over the photograph: each dataset, and the layer made of them."""
    from sensisat.config import RAW

    tile = RAW / "wsf_evolution" / "WSFevolution_v1_-16_28.tif"
    evolution, tracker, ours = (ground(p, VILLAGE, VILLAGE_M, VILLAGE_SIZE) for p in (
        tile, mosaic_path(PROCESSED, "settlement-era-b"), mosaic_path(PROCESSED, "settlement-era-a")))

    def over(*marks) -> np.ndarray:
        rgb = photo * .5
        for where, colour in marks:
            rgb[where] = photo[where] * .25 + np.array(colour) * .75
        return rgb

    first_map = tracker == 1                       # code 1 is July 2016, the first of its dates
    if not np.array_equal(first_map, ours != enc.NOT_BUILT):
        raise SystemExit("the layer to 2015 no longer draws the places of WSF Tracker's first map: "
                         "the figure and its text say that it does")
    return {"years-tracker": over((first_map, BUILT)), "years-evolution": over((evolution > 0, BUILT)),
            "years-ours": over(((ours != enc.NOT_BUILT) & (ours != enc.UNDATED), BUILT),
                               (ours == enc.UNDATED, UNDATED_BRIGHT))}


def photograph(centre=CENTRE, side_m: float = SIDE_M, size: int = SIZE):
    import requests
    from PIL import Image

    from sensisat.config import HTTP_HEADERS
    lon, lat = centre
    up = side_m / 2 / EARTH_MERIDIONAL_M_PER_DEG
    across = side_m / 2 / (pixel_area_m2(1e-4, lat) / (1e-4 * EARTH_MERIDIONAL_M_PER_DEG) * 1e4)
    r = requests.get("https://www.ign.es/wms-inspire/pnoa-ma", headers=HTTP_HEADERS, timeout=60, params={
        "service": "WMS", "version": "1.1.1", "request": "GetMap", "layers": "OI.OrthoimageCoverage",
        "styles": "", "srs": "EPSG:4326", "bbox": f"{lon - across},{lat - up},{lon + across},{lat + up}",
        "width": size, "height": size, "format": "image/jpeg"})
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photograph", action="store_true", help="fetch the aerial photographs again")
    ap.add_argument("--only", choices=LAYERS, help="redraw the picture of one layer, and no other")
    args = ap.parse_args()
    if args.only and args.photograph:
        ap.error("--only redraws the picture of one layer, so it fetches no photograph: use one or the other")

    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    layers = [args.only] if args.only else LAYERS
    missing = [name for name in layers if not mosaic_path(PROCESSED, name).exists()]
    if missing:
        print(f"not in {PROCESSED}: {', '.join(missing)} — run scripts/build.py first")
        return 1
    OUT.mkdir(exist_ok=True)
    for name in layers:
        meta = PngInfo()
        meta.add_itxt("Copyright", "SensiSat, CC BY 4.0, https://sensisat.org")
        meta.add_itxt(STATISTICS_KEY, statistics_digest(name))
        im = Image.fromarray(np.rint(picture(name, mosaic_path(PROCESSED, name))).astype("uint8"))
        im.quantize(64).save(OUT / f"{name}.png", optimize=True, pnginfo=meta)
    if args.only:
        return 0
    if args.photograph:
        photograph().save(OUT / "place.jpg", quality=82, optimize=True)
        photograph(VILLAGE, VILLAGE_M, VILLAGE_SIZE).save(OUT / "years-place.jpg", quality=82, optimize=True)
    with Image.open(OUT / "years-place.jpg") as im:
        photo = np.asarray(im.convert("RGB"), dtype=float)
    drawn = f"{STATISTICS_KEY}: " + " ".join(statistics_digest(name) for name in VILLAGE_LAYERS)
    for name, rgb in village(photo).items():
        Image.fromarray(np.rint(rgb).astype("uint8")).save(OUT / f"{name}.jpg", quality=80, optimize=True,
                                                          comment=drawn)
    for p in sorted(OUT.iterdir()):
        print(f"  {p.relative_to(ROOT)}: {p.stat().st_size / 1024:.0f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
