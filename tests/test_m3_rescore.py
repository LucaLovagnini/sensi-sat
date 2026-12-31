"""The accuracy of the 5 m building layer, from judgements made for the 10 m one.

`scripts/m3_rescore.py` is arithmetic over two small tables that git tracks (which old
class each new class came from, and what the photographs showed), so it is checked here
without any raster: against a hand-worked case, against simulated maps whose true accuracy
is known, and against the published figures when nothing changes class.
"""

from __future__ import annotations

import math
import sys

import numpy as np
import pandas as pd
import pytest

from sensisat.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import m3_rescore as rescore  # noqa: E402


def _tables():
    return pd.read_csv(rescore.AREAS), pd.read_csv(rescore.COUNTS)


def test_the_ratio_on_a_case_worked_by_hand():
    """Two old classes of 90 and 10 km². Four squares judged in each. In the large one a
    single square now carries the class, and it is wrong; in the small one all four do,
    and three are right."""
    x1, y1 = np.array([1., 0, 0, 0]), np.array([0., 0, 0, 0])
    x2, y2 = np.array([1., 1, 1, 1]), np.array([1., 1, 1, 0])
    R, se, X = rescore.ratio([(90, x1, y1), (10, x2, y2)])
    assert X == pytest.approx(90 / 4 + 10)                      # 32.5 km² taken to be the class
    assert R == pytest.approx((0 + 7.5) / 32.5)
    # y - R x: large class -R, 0, 0, 0 -> variance R²/4; small class 1-R three times and
    # -R once -> variance 1/4. Divided by 4 squares, times area squared.
    v = 90 ** 2 * R ** 2 / 4 / 4 + 10 ** 2 * 0.25 / 4
    assert se == pytest.approx(math.sqrt(v) / 32.5)


def test_the_ratio_finds_the_true_accuracy_of_a_map_that_changed():
    """A made-up country whose new map, old map and ground are all known. The estimate has
    to centre on the truth, and its 95 % interval to hold it about 95 times in 100. Scoring
    the same squares as if they had been drawn from the NEW classes misses it."""
    rng = np.random.default_rng(86)
    sizes, judged = np.array([60_000, 3_000]), (400, 200)
    new = [rng.random(n) < p for n, p in zip(sizes, (0.05, 0.90), strict=True)]
    right = [m & (rng.random(m.size) < p) for m, p in zip(new, (0.60, 0.95), strict=True)]
    truth = sum(r.sum() for r in right) / sum(m.sum() for m in new)
    estimates, held, naive = [], 0, []
    for _ in range(1500):
        strata, k, n = [], 0, 0
        for size, take, m, r in zip(sizes, judged, new, right, strict=True):
            at = rng.integers(0, size, take)
            strata.append((float(size), m[at].astype(float), r[at].astype(float)))
            k, n = k + r[at].sum(), n + m[at].sum()
        R, se, _ = rescore.ratio(strata)
        estimates.append(R)
        naive.append(k / n)
        held += abs(R - truth) <= 1.96 * se
    assert np.mean(estimates) == pytest.approx(truth, abs=0.01)
    assert 0.91 <= held / 1500 <= 0.97
    assert abs(np.mean(naive) - truth) > 0.1, "the case does not show why the old classes matter"


def test_the_tables_hold_every_judged_square_and_the_whole_frame():
    areas, counts = _tables()
    first = counts[counts["reading"] == "first"]
    assert first["squares"].sum() == 911
    assert first.loc[first["photographs"] != "unsure", "squares"].sum() == 838
    assert first.groupby("old")["squares"].sum().to_dict() == {
        "not_built": 569, "built_before_2015": 114, "new_2015_2024": 114, "undated": 114}
    # The areas the sample was drawn from (docs/validation.md §1), whatever moved since.
    assert areas.groupby("old")["km2"].sum().round(2).to_dict() == {
        "not_built": 7115.20, "built_before_2015": 324.41, "new_2015_2024": 5.90, "undated": 2.89}


def test_with_no_change_of_map_it_gives_back_the_published_figures(capsys):
    """`report` stops if it does not; and the figures are the ones in validation.md §3."""
    areas, counts = _tables()
    rescore.report(areas, counts, pd.read_csv(rescore.REASONS))
    assert "gives back the published figures" in capsys.readouterr().out
    same = areas.assign(km2=areas.groupby("old")["km2"].transform("sum").where(areas["old"] == areas["new"], 0.0))
    first = counts[counts["reading"] == "first"]
    got = {c: rescore.score(same, first.assign(new=first["old"]), c) for c in rescore.CLASSES}
    assert {c: (round(100 * s["estimate"], 1), round(100 * s["ci"], 1)) for c, s in got.items()} == {
        "built_before_2015": (98.1, 2.7), "not_built": (98.0, 1.2),
        "new_2015_2024": (64.1, 9.9), "undated": (71.8, 9.6)}
    assert all(s["whole"] for s in got.values())


def test_a_class_with_unjudged_land_is_not_scored_as_a_whole():
    """The point of the script. A quarter (24 %) of the new `new_2015_2024` is land no
    judged square stands for: the formula gives a number and an interval all the same."""
    areas, counts = _tables()
    first = counts[counts["reading"] == "first"]
    scores = {c: rescore.score(areas, first, c) for c in rescore.CLASSES}
    assert [c for c, s in scores.items() if s["whole"]] == ["not_built"]
    new = scores["new_2015_2024"]
    unseen = [p for p in new["parts"] if p["old"] == "not_built"][0]
    assert unseen["usable"] == 0 and unseen["km2"] > 1
    assert new["km2_estimated"] < 0.8 * new["km2"], "the formula takes the unseen land for absent"
    assert new["lowest"] < new["estimate"] < new["highest"]


# --- the M3 scripts count in 10 m pixels, whatever the layer's own ---------------------

def test_the_same_map_in_finer_pixels_gives_the_same_30_m_squares(monkeypatch, tmp_path):
    """A 10 m layer and its copy with every pixel cut in four describe the same ground, so
    the sampling script must find the same classes and the same areas in both."""
    import m3_sample
    from rasterio.transform import from_origin

    from sensisat import derive
    from sensisat.grid import PIXEL_DEG, split
    from sensisat.raster import write_cog

    rng = np.random.default_rng(3)
    year = rng.choice(np.array([0] * 40 + [80, 116, 118, 125, 255], "uint8"), (100, 110))   # not a multiple of 3
    coarse, shape = from_origin(-15.5, 28.1, PIXEL_DEG, PIXEL_DEG), year.shape
    monkeypatch.setattr(derive, "island_mask", lambda island, t, s, crs: np.ones(s, bool))
    monkeypatch.setattr(m3_sample, "PROCESSED", tmp_path)
    found = []
    for parts in (1, 2):
        transform, _ = split(coarse, shape, parts)
        write_cog(tmp_path / "buildings-dated" / "tenerife.tif",
                  year.repeat(parts, 0).repeat(parts, 1), transform, "EPSG:4326")
        areas, pools = m3_sample.survey(["Tenerife"], unit_px=3)
        steps = [t.a / PIXEL_DEG for p in pools.values() for _, t, *_ in p]
        assert steps and steps == pytest.approx([3] * len(steps)), "the cells are not three 10 m pixels wide, 30 m"
        found.append((areas, {k: [(r.tolist(), c.tolist(), v.tolist()) for _, _, r, c, v in p] for k, p in pools.items()}))
    assert found[0][1] == found[1][1]
    assert found[0][0] == pytest.approx(found[1][0])
    assert found[0][0]["new_2015_2024"] > 0


def test_a_10_m_file_is_not_scored_as_the_new_map(monkeypatch, tmp_path):
    """The two maps have the same file names, so a checkout that was not rebuilt would
    compare the 10 m map with itself, find that nothing changed and overwrite the results."""
    from types import SimpleNamespace

    from sensisat.grid import PIXEL_DEG, for_island, split
    from sensisat.raster import write_cog

    transform, shape = for_island("La Graciosa")[0], (60, 40)
    was = SimpleNamespace(transform=transform, shape=shape)
    monkeypatch.setattr(rescore, "PROCESSED", tmp_path)
    path = tmp_path / "buildings-dated" / "la-graciosa.tif"

    fine, fine_shape = split(transform, shape, 2)
    write_cog(path, np.ones(fine_shape, "uint8"), fine, "EPSG:4326")
    years, at = rescore.new_map("La Graciosa", was)
    assert years.shape == (120, 80) and at.a == pytest.approx(PIXEL_DEG / 2)

    write_cog(path, np.ones(shape, "uint8"), transform, "EPSG:4326")
    with pytest.raises(SystemExit, match="--layer buildings-dated --no-seam, or --all if"):
        rescore.new_map("La Graciosa", was)

    # The right size of pixel, half a 10 m pixel off.
    write_cog(path, np.ones(fine_shape, "uint8"), fine * fine.translation(1, 0), "EPSG:4326")
    with pytest.raises(SystemExit, match="not the 5 m layer"):
        rescore.new_map("La Graciosa", was)
