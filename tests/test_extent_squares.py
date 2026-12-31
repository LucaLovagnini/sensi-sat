"""The 30 m squares that hold a building, which is how analysis 22 measures extent."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from sensisat import grid

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analysis_22_extent_and_surface_one_source.py"


@pytest.fixture(scope="module")
def analysis():
    spec = importlib.util.spec_from_file_location("analysis_22", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def squares():
    """Squares of 30 m on Fuerteventura, on the grid of the published layers."""
    ten, (height, width) = grid.for_island("Fuerteventura")
    return ten * ten.scale(3), (height // 3, width // 3)


def test_a_building_in_a_corner_counts_in_its_own_square_and_in_no_other(analysis, squares):
    """GDAL's `max` also marked the neighbour that the corner touches (issue #128). It does so where the
    two corners differ by a rounding error, as those of the two real files do."""
    transform, shape = squares
    at, small = grid.split(transform, shape, 6)
    at = at.translation(2e-11, -2e-11) * at
    built = np.zeros(small, bool)
    rows, cols = np.meshgrid(np.arange(10, shape[0] - 10, 9), np.arange(10, shape[1] - 10, 9), indexing="ij")
    for corner, (r, c) in enumerate(((0, 0), (0, 5), (5, 0), (5, 5))):
        mine = (rows + cols) // 9 % 4 == corner
        built[6 * rows[mine] + r, 6 * cols[mine] + c] = True
    out = analysis.squares_holding_any(built, at, transform, shape)
    assert out.sum() == rows.size
    assert out[rows, cols].all()


def test_squares_that_the_pixels_do_not_divide_are_refused(analysis, squares):
    transform, shape = squares
    at, small = grid.split(transform, shape, 6)
    with pytest.raises(ValueError, match="do not divide"):
        analysis.squares_holding_any(np.zeros(small, bool), at * at.translation(1, 0), transform, shape)
