"""The part of the M2 acceptance check that compares two measurements of the seam."""

from __future__ import annotations

import json
import sys

import pandas as pd
import pytest

from sensisat.config import FIGURES, PROCESSED, ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from verify_m2 import seam_differences  # noqa: E402


def _both() -> tuple[pd.DataFrame, pd.DataFrame]:
    return (pd.DataFrame(json.loads((PROCESSED / "statistics" / "seam.json").read_text())).set_index("island"),
            pd.read_csv(FIGURES / "data" / "seam_2607.csv").set_index("island"))


def test_the_published_seam_agrees_with_the_second_measurement():
    assert seam_differences(*_both()) == ([], [])


@pytest.mark.parametrize("field", ["definition_factor_masked", "trk_e1"])
@pytest.mark.parametrize("value", [float("nan"), 99.0])
def test_a_missing_or_wrong_value_is_a_difference(field, value):
    """A missing value is neither above nor below the limit, and it passed (review of #119)."""
    seam, again = _both()
    seam.loc["Tenerife", field] = value
    assert f"Tenerife.{field}" in sum(seam_differences(seam, again), [])
