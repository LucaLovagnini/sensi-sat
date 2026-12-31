"""Check M2 against its acceptance criteria, as written in the plan.

Separate from `build.py` on purpose. The build's QA gates ask "is this output
sane?" — they run every time and know nothing about milestones. This asks the
narrower question "did M2 deliver what M2 promised?", by comparing the published
layers against the numbers M0 measured independently.

    python scripts/verify_m2.py
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import rasterio  # noqa: E402

from sensisat import encoding as enc  # noqa: E402
from sensisat.config import FIGURES, ISLAND_BBOX, PROCESSED  # noqa: E402
from sensisat.datasets.wsf_tracker import RELEASE  # noqa: E402
from sensisat.layers import LAYERS  # noqa: E402
from sensisat.raster import area_km2  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, passed: bool, detail: str) -> None:
    CHECKS.append((name, passed, detail))
    print(f"  [{'PASS' if passed else 'FAIL'}] {name:38s} {detail}")


AREAS = ["evo30", "wsf15", "trk_e1", "trk_e1_nogh"]
#: Each published factor, and the two areas it divides. The last is the jump between the two
#: settlement datasets that the public page gives as a range.
FACTORS = {"definition_factor_raw": ("trk_e1", "wsf15"), "definition_factor_masked": ("trk_e1_nogh", "wsf15"),
           "net_evo_to_tracker_masked": ("trk_e1_nogh", "evo30")}
#: The second measurement of the release that the build uses, by analysis 28.
AGAIN = FIGURES / "data" / f"seam_{RELEASE[-4:]}.csv"


def seam_differences(seam: pd.DataFrame, again: pd.DataFrame) -> tuple[list[str], list[str]]:
    """Which factors, and which areas, of the seam record are not those of the second measurement.

    seam_record rounds its areas to two decimals before it divides them, and the factor too. Each
    island is allowed what that can do and no more: 0.01 on Tenerife, 0.08 on La Graciosa, where
    there are only 0.14 km2 to divide by. Written as "not within", so that a missing value, which
    is neither above nor below anything, counts as a difference.
    """
    off = []
    for name, (top, bottom) in FACTORS.items():
        want = again[top] / again[bottom]
        allowed = 0.0051 + want * (0.0051 / again[top] + 0.0051 / again[bottom])
        off += [f"{island}.{name}" for island in ISLAND_BBOX
                if not abs(seam.loc[island, name] - want[island]) <= allowed[island]]
    return off, [f"{island}.{col}" for island in ISLAND_BBOX for col in AREAS
                 if not abs(seam.loc[island, col] - again.loc[island, col]) <= 0.011]


def main() -> int:
    print("M2 acceptance — measured against M0's independent figures\n")

    # 1. Seven layers, eight islands.
    missing = [f"{layer}/{island}" for layer in LAYERS for island in ISLAND_BBOX
               if not (PROCESSED / layer / f"{island.lower().replace(' ', '-')}.tif").exists()]
    check("seven layers x eight islands", not missing,
          f"{len(LAYERS) * len(ISLAND_BBOX) - len(missing)}/{len(LAYERS) * len(ISLAND_BBOX)} files"
          + (f"; missing {missing[:3]}" if missing else ""))

    # 2. The cadastre layer reproduces analysis 8 (~100.3 km2 by 2020).
    total_2020 = 0.0
    for island in ISLAND_BBOX:
        path = PROCESSED / "buildings-dated" / f"{island.lower().replace(' ', '-')}.tif"
        with rasterio.open(path) as src:
            years = src.read(1)
            total_2020 += area_km2(enc.built_by(years, 2020), src.transform)
    ratio = total_2020 / 100.3
    check("cadastre footprint by 2020 ~ 100.3 km2", 0.95 <= ratio <= 1.08,
          f"{total_2020:.2f} km2 = {ratio:.3f}x M0 "
          f"({LAYERS['buildings-dated'].resolution_m} m rasterisation vs HISDAC-ES exact polygon area)")

    # 3. and 4. The seam record agrees with a second measurement of the same release, made without
    # our readers (analysis 28). M0's own numbers belong to a release that no longer exists.
    seam = pd.DataFrame(json.loads((PROCESSED / "statistics" / "seam.json").read_text())).set_index("island")
    again = pd.read_csv(AGAIN).set_index("island")
    off, diffs = seam_differences(seam, again)
    check("seam factors, by a second measurement", not off,
          f"differs {off}" if off else f"{len(ISLAND_BBOX)} islands x {len(FACTORS)} factors within the rounding")
    check("seam areas, by a second measurement", not diffs,
          f"differs {diffs}" if diffs else f"{len(ISLAND_BBOX)} islands x {len(AREAS)} extents within 0.01 km2")

    # 5. GHSL trend reproduces M0's 152.9 km2 for 2020.
    stats = json.loads((PROCESSED / "statistics" / "layers.json").read_text())
    trend = sum(v["headline_km2"] for v in stats["density-trend"].values())
    check("GHSL built surface 2020 ~ 152.9 km2", abs(trend - 152.9) < 1.0, f"{trend:.2f} km2")

    # 6. Size. Reported, not asserted — see the note below.
    total_mib = sum(f.stat().st_size for f in PROCESSED.rglob("*") if f.is_file()) / 1048576
    published = json.loads((PROCESSED / "statistics" / "sizes.json").read_text())["published_bytes"] / 1048576
    print(f"\n  {total_mib:.1f} MiB on disk, {published:.1f} MiB of it published")

    passed = sum(1 for _, ok, _ in CHECKS if ok)
    print(f"\n  {passed}/{len(CHECKS)} acceptance checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
