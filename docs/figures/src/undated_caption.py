"""Write the caption of undated_pixels_gran_canaria.png again, and nothing else in it.

The figure cannot be drawn again as it was (see undated_pixels.py), and its caption lacked
Esri's own credit. This replaces the white strip under the panels, and stops if any pixel
above it would change.
Run:  python docs/figures/src/undated_caption.py
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from sensisat.config import FIGURES
from undated_pixels import CAPTION

IMAGE = FIGURES / "undated_pixels_gran_canaria.png"
SIZE, STRIP, DPI = (1760, 1650), 1611, 110     # pixels; the first row under the panels; as it was drawn


def main():
    old = Image.open(IMAGE)
    before = np.asarray(old)
    assert old.size == SIZE, f"{IMAGE.name} is not the image this was written for"
    fig = plt.figure(figsize=(SIZE[0] / DPI, (SIZE[1] - STRIP) / DPI), dpi=DPI)
    fig.text(0.5, 0.1, CAPTION, ha="center", va="bottom", fontsize=8)
    fig.canvas.draw()
    after = before.copy()
    after[STRIP:] = np.asarray(fig.canvas.buffer_rgba())
    Image.fromarray(after).save(IMAGE, dpi=(DPI, DPI))
    assert np.array_equal(np.asarray(Image.open(IMAGE))[:STRIP], before[:STRIP]), "a panel changed"
    print("saved", IMAGE)


if __name__ == "__main__":
    main()
