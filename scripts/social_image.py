"""Draw viewer/social-preview.png — the picture a shared link to the site shows — with
its copy in Spanish, social-preview-es.png, and viewer/favicon.ico, the browser-tab icon.

    python scripts/social_image.py                    # rewrite all three in viewer/
    python scripts/social_image.py --out-dir DIR      # or write them elsewhere

Social networks and chat programs do not show a page, they show a card: a title, a
sentence and one image, read from the `og:image` line in the page's head. This is
that image, drawn from our own published layer so that it can be redrawn after any
rebuild. It needs the published building layer (`catalog.mosaic_path`), no network.

What it shows, and the choices that keep it honest:

  * **One city, at full resolution.** Las Palmas de Gran Canaria, every registered
    building coloured by its year. Not the whole archipelago: a raster file carries
    smaller copies of itself for zoomed-out views ("overviews"), and in ours a coarse
    cell takes a colour if it holds ANY building (CLAUDE.md #13). That is right for a
    map someone can zoom into and wrong for a still picture, where it paints many
    times more land than is built. So this reads the full-resolution pixels only.
  * **True proportion.** The city is shrunk by averaging, so a picture pixel that is
    half covered by buildings comes out at half strength, never fully lit.
  * **True shape.** A pixel of ours is a fixed number of degrees, which this far
    north is narrower east-west than north-south (CLAUDE.md #2). Both directions are
    scaled to metres, or the city would look stretched sideways.
  * **No basemap.** The usual backgrounds belong to Esri and may not be copied into
    a file we hand out (LICENSE-DATA.md). Everything here is our layer.
  * **One figure only: the date the cadastre was read**, which its licence asks to be
    cited beside the source. The figure gate reads text, not pictures (CLAUDE.md #22),
    so any other number drawn here would go stale with nothing to notice; that is why
    the legend says "earlier" and "later". This one comes from `facts`, and the same
    run writes it into the file's metadata, where a test can read it.

**Run this again whenever the cadastre is read again** (`LayerSpec.read` in layers.py).
tests/test_publish.py fails until then, because the date in the metadata is the old one.

The icon is drawn from the rectangles of viewer/icon.svg, so there is one design. The
.ico is there for what does not read the page's `<link rel="icon">` or cannot draw an
SVG: those ask for /favicon.ico, which answered 404.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import encoding as enc  # noqa: E402
from sensisat import facts  # noqa: E402
from sensisat.catalog import mosaic_path  # noqa: E402
from sensisat.config import (  # noqa: E402
    EARTH_MERIDIONAL_M_PER_DEG,
    PROCESSED,
    ROOT,
    pixel_area_m2,
)

VIEWER = ROOT / "viewer"
#: The size the large card uses on every network that has one. Stated again in the
#: pages' `og:image:width` and `og:image:height`; tests/test_publish.py compares them.
SIZE = (1200, 630)

CENTRE = (-15.392, 28.1215)      # lon, lat: the city left of centre, open sea to its right
METRES_PER_PIXEL = 14.0
SUPERSAMPLE = 4                  # sub-samples per picture pixel, along each axis

BACKGROUND = (17, 22, 28)        # style.css --bg
TEXT, MUTED = (240, 244, 248), (165, 180, 195)
#: The viewer's own colour for "built, year unknown" (app.js `C.undated`).
UNDATED = (150, 110, 220)
#: Year -> colour, dark to light so that later reads as brighter without colour vision.
RAMP = [(1900, (150, 40, 85)), (1950, (200, 55, 80)), (1970, (235, 95, 60)),
        (1990, (255, 155, 45)), (2010, (255, 210, 85)), (facts.last_year(), (255, 250, 205))]


def colours(years: np.ndarray) -> np.ndarray:
    at = [y for y, _ in RAMP]
    return np.stack([np.interp(years, at, [c[i] for _, c in RAMP]) for i in range(3)], axis=-1)


def city(path: Path) -> np.ndarray:
    """The buildings as an RGB array of SIZE, each pixel at its true coverage."""
    import rasterio
    from rasterio.windows import Window

    width, height = SIZE
    lon, lat = CENTRE
    with rasterio.open(path) as src:
        px = src.transform.a
        north_south = px * EARTH_MERIDIONAL_M_PER_DEG
        east_west = pixel_area_m2(px, lat) / north_south
        # Which source pixel each sub-sample falls in: whole pixels around index(),
        # never a fractional window (CLAUDE.md #26).
        row0, col0 = src.index(lon, lat)
        step = METRES_PER_PIXEL / SUPERSAMPLE
        rows = (np.arange(height * SUPERSAMPLE) - height * SUPERSAMPLE / 2 + .5) * step / north_south
        cols = (np.arange(width * SUPERSAMPLE) - width * SUPERSAMPLE / 2 + .5) * step / east_west
        rows, cols = np.rint(rows).astype(int) + row0, np.rint(cols).astype(int) + col0
        window = Window(cols[0], rows[0], cols[-1] - cols[0] + 1, rows[-1] - rows[0] + 1)
        stored = src.read(1, window=window)          # full resolution: no out_shape, no overview
    if stored.shape != (window.height, window.width):
        raise SystemExit("the picture reaches outside the raster — move CENTRE")
    stored = stored[np.ix_(rows - rows[0], cols - cols[0])]

    rgb = colours(enc.decode_year(stored).astype(float))
    rgb[stored == enc.UNDATED] = UNDATED
    rgb[stored == enc.NOT_BUILT] = BACKGROUND
    # The mean of the sub-samples IS the coverage: a pixel half covered by buildings
    # comes out half building colour, half background.
    return rgb.reshape(height, SUPERSAMPLE, width, SUPERSAMPLE, 3).mean(axis=(1, 3))


def font(size: int, bold: bool = False):
    """DejaVu Sans, from matplotlib's own files: the same letters on every machine."""
    import matplotlib
    from PIL import ImageFont
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / name), size)


#: Every word in the picture, in one place so a test can check that the access date is
#: the only figure among them.
WORDS = {
    "name": "SensiSat",
    "what": ["Urban growth in the", "Canary Islands"],
    "legend": ["Buildings, by year built or rebuilt"],
    "earlier": "earlier", "later": "later", "undated": "year unknown",
    "place": "Las Palmas de Gran Canaria",
    "credit": ["Derived from the Spanish cadastre (Dirección General",
               f"del Catastro), accessed {facts.cadastre_read_date()}",
               "Cut to island outlines © OpenStreetMap contributors"],
}
#: The words of docs/spanish-glossary.md.
WORDS_ES = {
    "name": "SensiSat",
    "what": ["Expansión urbana", "en Canarias"],
    "legend": ["Edificios, según su año de construcción", "o de rehabilitación integral"],
    "earlier": "antes", "later": "después", "undated": "sin año",
    "place": "Las Palmas de Gran Canaria",
    "credit": ["Derivado de los datos de la Dirección General",
               f"del Catastro, consultados el {facts.cadastre_read_date()}",
               "Contornos de las islas: © colaboradores de OpenStreetMap"],
}


def draw(background, words: dict):
    """The picture in one language: the city, which has no words, and `words` beside it."""
    from PIL import Image, ImageDraw
    im = Image.fromarray(np.rint(background).astype("uint8"))
    d = ImageDraw.Draw(im)
    x = 720
    d.text((x, 92), words["name"], font=font(84, bold=True), fill=TEXT)
    for i, line in enumerate(words["what"]):
        d.text((x + 3, 206 + 46 * i), line, font=font(36), fill=TEXT)

    for i, line in enumerate(reversed(words["legend"])):
        d.text((x + 3, 356 - 26 * i), line, font=font(21), fill=MUTED)
    bar = np.repeat(colours(np.linspace(RAMP[0][0], RAMP[-1][0], 400))[None], 20, axis=0)
    im.paste(Image.fromarray(np.rint(bar).astype("uint8")), (x + 3, 392))
    d.text((x + 3, 420), words["earlier"], font=font(21), fill=MUTED)
    d.text((x + 403, 420), words["later"], font=font(21), fill=MUTED, anchor="ra")
    d.rectangle((x + 3, 464, x + 22, 483), fill=UNDATED)
    d.text((x + 34, 460), words["undated"], font=font(21), fill=MUTED)

    for i, line in enumerate(words["credit"]):
        d.text((x + 3, 536 + 22 * i), line, font=font(15), fill=MUTED)
    d.text((28, 590), words["place"], font=font(21), fill=TEXT, stroke_width=5, stroke_fill=BACKGROUND)
    return im


def icon(svg: str):
    """viewer/icon.svg as pixels. It holds only plain rectangles on a 32-unit square, so
    this reads those rather than pulling in an SVG library."""
    from PIL import Image, ImageDraw
    scale = 8                        # drawn large; PIL shrinks it for each size in the .ico
    im = Image.new("RGBA", (32 * scale, 32 * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for tag in re.findall(r"<rect\b[^>]*>", svg):
        a = dict(re.findall(r'(\w+)="([^"]*)"', tag))
        x, y, w, h = (int(a[k]) * scale for k in ("x", "y", "width", "height"))
        d.rounded_rectangle((x, y, x + w - 1, y + h - 1), int(a.get("rx", 0)) * scale, fill=a["fill"])
    return im


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=VIEWER)
    args = ap.parse_args()

    from PIL.PngImagePlugin import PngInfo

    layer = mosaic_path(PROCESSED, "buildings-dated")
    if not layer.exists():
        print(f"{layer} is missing — this picture is drawn from the published layer; "
              "run scripts/build.py first, or copy the file this release publishes, not an older one")
        return 1
    meta = PngInfo()
    meta.add_itxt("Copyright", "SensiSat, CC BY 4.0, https://sensisat.org")
    meta.add_itxt("Source", "Derived from INSPIRE Buildings, Dirección General del Catastro (Spain), "
                            f"accessed {facts.cadastre_read_date()}; a transformation, not cadastral "
                            "cartography. Clipped to island outlines © OpenStreetMap contributors (ODbL).")
    background = city(layer)
    pictures = {args.out_dir / "social-preview.png": WORDS, args.out_dir / "social-preview-es.png": WORDS_ES}
    for picture, words in pictures.items():
        draw(background, words).save(picture, optimize=True, pnginfo=meta)
    ico = args.out_dir / "favicon.ico"
    icon((VIEWER / "icon.svg").read_text()).save(ico, sizes=[(16, 16), (32, 32), (48, 48)])
    for p in (*pictures, ico):
        print(f"  {p}: {p.stat().st_size / 1024:.0f} KiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
