"""The part of the M2 acceptance check that compares two measurements of the seam."""

from __future__ import annotations

import json
import sys

import pandas as pd
import pytest

from sensisat.config import PROCESSED, ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import verify_m2  # noqa: E402
from verify_m2 import seam_differences  # noqa: E402


def _both() -> tuple[pd.DataFrame, pd.DataFrame]:
    return (pd.DataFrame(json.loads((PROCESSED / "statistics" / "seam.json").read_text())).set_index("island"),
            pd.read_csv(verify_m2.AGAIN).set_index("island"))


def test_the_published_seam_agrees_with_the_second_measurement():
    assert seam_differences(*_both()) == ([], [])


@pytest.mark.parametrize("field", ["definition_factor_raw", "definition_factor_masked", "net_evo_to_tracker_masked", "trk_e1"])
@pytest.mark.parametrize("value", [float("nan"), 99.0])
def test_a_missing_or_wrong_value_is_a_difference(field, value):
    """A missing value is neither above nor below the limit, and it passed (review of #119)."""
    seam, again = _both()
    seam.loc["Tenerife", field] = value
    assert f"Tenerife.{field}" in sum(seam_differences(seam, again), [])


@pytest.mark.parametrize("wrong", [None, "net_evo_to_tracker_masked", "trk_e1"])
def test_a_check_says_that_all_is_within_the_limit_only_if_it_is(tmp_path, monkeypatch, capsys, wrong):
    """A failure printed "8 islands x 4 extents within 0.01 km2" before it named what differs."""
    import numpy as np
    import rasterio
    seam = json.loads((PROCESSED / "statistics" / "seam.json").read_text())
    if wrong:
        seam[0][wrong] += 1
    (tmp_path / "statistics").mkdir()
    (tmp_path / "buildings-dated").mkdir()
    for name, content in {"seam": seam, "layers": {"density-trend": {}}, "sizes": {"published_bytes": 0}}.items():
        (tmp_path / "statistics" / f"{name}.json").write_text(json.dumps(content))
    for island in verify_m2.ISLAND_BBOX:
        with rasterio.open(tmp_path / "buildings-dated" / f"{island.lower().replace(' ', '-')}.tif", "w", driver="GTiff",
                           height=1, width=1, count=1, dtype="uint8", crs="EPSG:4326",
                           transform=rasterio.Affine(1e-4, 0, -16, 0, -1e-4, 28)) as file:
            file.write(np.zeros((1, 1, 1), "uint8"))
    monkeypatch.setattr(verify_m2, "PROCESSED", tmp_path)
    monkeypatch.setattr(verify_m2, "CHECKS", [])
    assert verify_m2.main() == 1                      # there are no layers here
    said = {line.split("]")[1].split(",")[0].strip(): line for line in capsys.readouterr().out.splitlines() if "] seam" in line}
    for name, fields in (("seam factors", verify_m2.FACTORS), ("seam areas", verify_m2.AREAS)):
        assert ("FAIL" in said[name] and f"El Hierro.{wrong}" in said[name]) == (wrong in fields)
        assert ("PASS" in said[name]) == ("within" in said[name]) == (wrong not in fields)
