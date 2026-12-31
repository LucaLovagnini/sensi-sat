"""The background maps of the figures: squares of 256 pixels on the web's own flat map."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from sensisat import tiles

HALF_THE_EQUATOR = 20_037_508.34             # metres: pi x 6,378,137


def test_a_place_is_in_the_square_the_web_puts_it_in():
    """At zoom 1 the world is four squares, and 0, 0 is the corner of the south-eastern one.
    The square of Las Palmas at zoom 10 was worked out by hand: x = (180 - 15.43) / 360 x 1024."""
    assert tiles.tile_xy(0.0, 0.0, 1) == (1, 1)
    assert tiles.tile_xy(-15.43, 28.12, 10) == (468, 428)


def test_the_bounds_of_the_whole_world_and_of_a_quarter():
    edge = HALF_THE_EQUATOR
    assert tiles.tile_bounds_3857(0, 0, 0, 0, 0) == pytest.approx((-edge, -edge, edge, edge), abs=0.01)
    assert tiles.tile_bounds_3857(0, 0, 0, 0, 1) == pytest.approx((-edge, 0, 0, edge), abs=0.01)


def test_a_window_is_pasted_together_and_a_missing_square_stays_grey(toy, capsys):
    def picture(colour) -> bytes:
        out = io.BytesIO()
        Image.new("RGB", (256, 256), colour).save(out, "PNG")
        return out.getvalue()
    toy.server.files.update({"https://m/1/0/0": picture("red"), "https://m/1/1/1": picture("blue"),
                             "https://m/1/0/1": b"not a picture"})
    image, bounds, extent = tiles.basemap_window((-90, -45, 90, 45), 1, "https://m/{z}/{x}/{y}")
    assert image.size == (512, 512)
    assert image.getpixel((10, 10)) == (255, 0, 0) and image.getpixel((500, 500)) == (0, 0, 255)
    assert image.getpixel((500, 10)) == image.getpixel((10, 500)) == (235, 235, 235)
    assert capsys.readouterr().out.count("basemap tile failed") == 2
    west, south, east, north = bounds
    assert extent == (west, east, south, north)


def test_a_screen_pixel_is_narrower_away_from_the_equator():
    """At zoom 0 the equator, 40,075,017 m, is 256 pixels. At 60 degrees it is half of that."""
    assert tiles.ground_resolution_m(0, 0) == pytest.approx(40_075_016.7 / 256, rel=1e-6)
    assert tiles.ground_resolution_m(60, 3) == pytest.approx(40_075_016.7 / 256 / 8 / 2, rel=1e-6)
