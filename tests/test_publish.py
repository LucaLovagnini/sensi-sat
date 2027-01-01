"""What gets published, and the arithmetic that assembles it.

`scripts/publish.py` turns the per-island statistics the build measured into the
archipelago figures the viewer reads. That sum is not a simple addition, and the
tests here exist because it was wrong in a way nothing else could see.
"""

from __future__ import annotations

import itertools
import json
import posixpath
import re
import shutil
import subprocess
import sys
import urllib.error
from functools import partial
from pathlib import Path

import pytest

from sensisat import catalog, translation
from sensisat.config import PROCESSED, ROOT
from sensisat.facts import cadastre_read_date
from sensisat.layers import LAYERS

sys.path.insert(0, str(ROOT / "scripts"))
from publish import (  # noqa: E402
    CLASS_AREA_KEYS,
    CUMULATIVE_SERIES,
    NOTICES,
    VIEWER,
    VIEWER_FILES,
    _sum_cumulative,
    archipelago_stats,
    is_extensive,
    viewer_files,
)

#: The per-island statistics the build published. Tracked in git (see .gitignore),
#: so the tests that read it run in every checkout, built or not.
STATISTICS = PROCESSED / "statistics" / "layers.json"


def _node() -> str:
    node = shutil.which("node")
    if node is None:
        pytest.fail("node is not on PATH; this FAILS rather than skips (CLAUDE.md #11)")
    return node


def _real_per_island() -> dict[str, dict[str, dict]]:
    """{layer: {island: properties}} exactly as the build wrote them."""
    stats = json.loads(STATISTICS.read_text())
    return {layer: {island: entry.get("properties", {}) for island, entry in islands.items()}
            for layer, islands in stats.items()}

# Tests that read what the local build wrote under data/processed (rasters, STAC
# items, catalog.json, index.json), none of it in git, carry @pytest.mark.needs_rasters
# or @pytest.mark.needs_index from tests/conftest.py.

#: Three islands with series of different lengths — the shape that broke it.
UNEVEN = [
    {"2024": 1, "2025": 2, "2026": 3},      # records new building every year
    {"2024": 10, "2025": 20},               # nothing new in 2026
    {"2024": 100},                          # nothing new since 2024
]


def test_a_running_total_carries_forward_when_an_island_stops_recording():
    """The defect, at fixture size.

    A published per-island series ends at that island's last recorded construction.
    Adding only the islands that HAVE an entry for a year silently drops the rest,
    so the archipelago total FALLS — 93.87 km2 at 2026 against 102.96 at 2025, with
    Fuerteventura's 7.622 and La Gomera's 1.522 simply absent.

    An island with no new building in 2026 still has all the ones it had in 2025.
    """
    assert _sum_cumulative(UNEVEN) == {"2024": 111.0, "2025": 122.0, "2026": 123.0}


def test_a_cumulative_sum_can_never_decrease():
    """The invariant that would have caught it without anyone noticing the shape."""
    out = _sum_cumulative(UNEVEN)
    values = [out[k] for k in sorted(out, key=float)]
    assert values == sorted(values), f"a running total went down: {values}"


def test_a_per_period_series_is_not_carried_forward():
    """Gains and losses per period are NOT a running total.

    `change_km2` holds what happened during each period. Carrying it forward would
    invent a repeat of the previous period's construction, which is the opposite
    error and just as invisible.
    """
    assert "change_km2" not in CUMULATIVE_SERIES
    out = archipelago_stats({
        "a": {"stats": {"change_km2": {"2018-2021": {"new_cover_km2": 1.0}}}},
        "b": {"stats": {"change_km2": {"2021-2024": {"new_cover_km2": 2.0}}}},
    })
    assert out["change_km2"] == {"2018-2021": {"new_cover_km2": 1.0},
                                 "2021-2024": {"new_cover_km2": 2.0}}


def test_the_javascript_and_python_sums_agree():
    """Two implementations of one rule, so they are checked against each other.

    The viewer sums islands in the browser (`count.js`) and the build sums them for
    `index.json` (`publish.py`). Both are needed — one runs where there is no Python,
    the other where there is no browser — so the guard is parity, the same guard
    `tests/test_api_parity.py` puts on `stats.zonal()`.
    """
    node = shutil.which("node")
    if node is None:
        pytest.fail("node is not on PATH; this FAILS rather than skips (CLAUDE.md #11)")

    islands = {chr(97 + i): {"stats": {"extent_by_year": s}} for i, s in enumerate(UNEVEN)}
    script = (
        "import {sumStats} from './count.js';"
        f"const per = {json.dumps([{'extent_by_year': s} for s in UNEVEN])};"
        "console.log(JSON.stringify(sumStats(per).extent_by_year));"
    )
    result = subprocess.run([node, "--input-type=module", "-e", script],
                            cwd=ROOT / "viewer", capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    from_js = {k: float(v) for k, v in json.loads(result.stdout).items()}
    from_py = {k: float(v) for k, v in archipelago_stats(islands)["extent_by_year"].items()}
    assert from_js == from_py, f"js {from_js} != python {from_py}"


def test_islands_that_share_a_period_add_up_rather_than_the_first_one_winning():
    """The defect of issue #29, at fixture size.

    `change_km2` is nested two deep — `{period: {new_cover_km2, loss_of_cover_km2}}`
    — and the sum went one level deep only. For a dict at the second level
    `setdefault` kept whichever island came first, so index.json published El
    Hierro's 2018-2021 row (+0.05 km² new, 0 lost) as the archipelago's, where the
    eight islands add to +1.95 and 0.26. The old test above gave its two islands
    DISJOINT periods, which is the one arrangement where first-wins looks right.
    """
    out = archipelago_stats({
        "a": {"stats": {"change_km2": {"2018-2021": {"new_cover_km2": 1.0, "loss_of_cover_km2": 0.5}}}},
        "b": {"stats": {"change_km2": {"2018-2021": {"new_cover_km2": 2.0, "loss_of_cover_km2": 0.25}}}},
    })
    assert out["change_km2"] == {"2018-2021": {"new_cover_km2": 3.0, "loss_of_cover_km2": 0.75}}


def test_a_label_is_never_added():
    """Only amounts are summed. A calendar year is a number, and that is all it has
    in common with one: eight greenhouse surveys (2021 to 2025) added up to
    "surveyed 16187" on the map and in index.json (issue #29).

    Identical labels pass through; differing years become the span they cover;
    anything else that differs is left out rather than one island speaking for all.
    """
    out = archipelago_stats({
        "a": {"stats": {"area_km2": 1.0, "survey_year": 2021, "epochs": 20,
                        "municipalities": 3, "caveat": "one survey"}},
        "b": {"stats": {"area_km2": 2.0, "survey_year": 2025, "epochs": 20,
                        "municipalities": 31, "caveat": "one survey"}},
    })
    assert out == {"area_km2": 3.0, "survey_year": "2021–2025", "epochs": 20,
                   "caveat": "one survey"}
    same = archipelago_stats({i: {"stats": {"survey_year": 2022}} for i in "ab"})
    assert same == {"survey_year": 2022}, "an agreed year must stay a year, not become 2022–2022"


#: Numbers in the real statistics that are deliberately NOT added across islands,
#: each with the reason. A statistic that is neither an amount (`is_extensive`), a
#: share, a year, nor listed here fails the test below — so the next new key forces
#: the choice, the way a new figure does at the figure gate, instead of being summed
#: or dropped by default.
NOT_AN_AMOUNT = {
    "municipalities": "municipalities whose extent overlaps the island's box "
                      "(cadastre.codes_for), so one spanning two islands is counted on "
                      "both: the eight add to 90 against the 88 the cadastre lists",
    "epochs": "how many epochs a series has, the same on every island",
}


def test_every_number_in_the_real_statistics_is_classified():
    """Fail closed: no statistic is summed, or left out, because nobody looked at it."""
    unclassified = set()
    for layer, islands in _real_per_island().items():
        for props in islands.values():
            for key, value in props.items():
                if not (isinstance(value, (int, float)) and not isinstance(value, bool)):
                    continue
                if is_extensive(key) or key.endswith("_pct") or "share" in key:
                    continue
                if key.endswith("_year") or key in NOT_AN_AMOUNT:
                    continue
                unclassified.add(f"  {layer}.{key}")
    assert not unclassified, (
        "statistics that are neither an amount, a share, a year nor a declared "
        "non-amount:\n" + "\n".join(sorted(unclassified))
        + "\n\nDecide which it is: an area belongs in publish.is_extensive (and "
          "count.js isExtensive); anything else in NOT_AN_AMOUNT, with the reason.")


def test_the_archipelago_figures_are_the_sums_of_the_real_islands():
    """Every amount equals the plain sum of the islands, recomputed here by hand —
    including the nested gains and losses that were El Hierro's — and no label is
    ever a sum."""
    for layer, islands in _real_per_island().items():
        out = archipelago_stats({i: {"stats": p} for i, p in islands.items()})
        rows = list(islands.values())
        # The loop below checks only keys the function returned, so an amount both
        # aggregators dropped would pass it. Every amount any island carries must be there.
        amounts = {k for p in rows for k in p if is_extensive(k) or k in CUMULATIVE_SERIES}
        assert not amounts - out.keys(), f"{layer}: amounts left out: {sorted(amounts - out.keys())}"
        # The same one level down: a period, or a gain or loss inside it, that both
        # aggregators dropped would pass the sum checks below, which walk `out`.
        for key in amounts - set(CUMULATIVE_SERIES):
            def pairs(d):
                return {(period, field) for period, inner in d.items()
                        for field in (inner if isinstance(inner, dict) else (None,))}
            want = set().union(*(pairs(p[key]) for p in rows if isinstance(p.get(key), dict)))
            got = pairs(out[key]) if isinstance(out[key], dict) else set()
            assert not want - got, f"{layer}.{key}: left out: {sorted(map(str, want - got))}"
        for key, value in out.items():
            values = [p[key] for p in rows if key in p]
            if key in CUMULATIVE_SERIES:
                continue                    # carry-forward, pinned by the tests above
            if is_extensive(key) and isinstance(value, dict):
                for period, inner in value.items():
                    for k, v in inner.items():
                        expected = sum(p[key][period][k] for p in rows if period in p[key])
                        assert v == pytest.approx(expected, abs=1e-9), f"{layer}.{key}.{period}.{k}"
            elif is_extensive(key):
                assert value == pytest.approx(sum(values), abs=1e-9), f"{layer}.{key}"
            elif all(v == values[0] for v in values):
                assert value == values[0], f"{layer}.{key}: an agreed label changed"
            else:
                assert value == f"{min(values)}–{max(values)}", f"{layer}.{key}: {value!r}"
        for key in NOT_AN_AMOUNT:
            values = [p[key] for p in rows if key in p]
            if values and len({json.dumps(v) for v in values}) > 1:
                assert key not in out, f"{layer}.{key}: differing counts were published as one"


def test_the_two_sums_agree_on_the_real_statistics_of_every_layer(tmp_path):
    """The parity that would have caught issue #29 the day either twin drifted.

    The test above uses fixtures, and fixtures hold the shapes their author thought
    of: the change-layer test gave its islands disjoint periods, so neither the
    first-island-wins bug nor the summed survey years could show. This runs
    `sumStats` (viewer/count.js) and `archipelago_stats` (publish.py) over the REAL
    per-island statistics of all seven layers — every island together, every pair
    (what the far regime sums when a view straddles two islands) and every island
    alone — and requires them to agree exactly.
    """
    per_island = _real_per_island()
    combos = {}
    for layer, islands in per_island.items():
        names = sorted(islands)
        groups = [names, *itertools.combinations(names, 2), *([n] for n in names)]
        for group in groups:
            combos[f"{layer}|{'+'.join(group)}"] = [islands[n] for n in group]
    data = tmp_path / "combos.json"
    data.write_text(json.dumps(combos))
    script = (
        "import {readFileSync} from 'node:fs';"
        "import {sumStats, CLASS_AREA_KEYS} from './count.js';"
        "const combos = JSON.parse(readFileSync(process.argv[1], 'utf8'));"
        "const out = {};"
        "for (const [k, entries] of Object.entries(combos)) out[k] = sumStats(entries);"
        "console.log(JSON.stringify({sums: out, classAreas: [...CLASS_AREA_KEYS].sort()}));"
    )
    result = subprocess.run([_node(), "--input-type=module", "-e", script, str(data)],
                            cwd=ROOT / "viewer", capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    from_js = json.loads(result.stdout)

    assert from_js["classAreas"] == sorted(CLASS_AREA_KEYS), (
        "count.js CLASS_AREA_KEYS no longer matches encoding.PROVENANCE")
    differ = []
    for key, entries in combos.items():
        from_py = archipelago_stats({str(i): {"stats": e} for i, e in enumerate(entries)})
        if from_py != from_js["sums"][key]:
            differ.append(f"  {key}")
    assert not differ, (f"{len(differ)} of {len(combos)} sums differ between count.js and "
                        "publish.py:\n" + "\n".join(differ[:12]))


@pytest.mark.needs_index
def test_every_published_running_total_rises():
    """The same invariant, over what is actually published.

    A fixture proves the function; this proves the file a reader will be served.
    """
    index = json.loads((PROCESSED / "index.json").read_text())
    problems = []
    for name, layer in index["layers"].items():
        for series in CUMULATIVE_SERIES:
            values = layer.get("stats", {}).get(series)
            if not isinstance(values, dict):
                continue
            ordered = [values[k] for k in sorted(values, key=float)]
            for before, after in zip(ordered, ordered[1:], strict=False):
                if after < before - 1e-9:
                    problems.append(f"  {name}.{series}: {before} -> {after}")
                    break
    assert not problems, "a published running total decreases:\n" + "\n".join(problems)


@pytest.mark.needs_rasters      # runtime_index() lists only the layers whose raster is built
def test_the_per_island_asset_is_gone_and_the_per_island_statistics_are_not():
    """The CONTRACT of expand-migrate-contract, done 2026-10-06.

    This test replaces `test_the_index_serves_both_viewers_so_there_is_no_flag_day`,
    whose docstring said deleting it is how this decision gets made deliberately.
    So: it was made. index.json sits at ONE URL every viewer fetches, and between
    2026-09-25 and 2026-10-06 it carried BOTH shapes — `layers[id].asset` for the
    archipelago viewer and `layers[id].islands[island].asset` for the one deployed
    before it — so the data and the bundle could be deployed in either order. On
    2026-10-06 production was verified serving the archipelago viewer (bundle
    byte-identical to the build, `allIslands` present in it and absent from the
    previous one), which left the per-island asset with no reader.

    The DANGEROUS half of this test is the check that the statistics stayed, not
    that the asset went (the shape check is split out below, to run in CI). The
    per-island `bbox` and `stats` are not compatibility shims: the far regime sums
    the published figures of the islands a view touches, so deleting the islands
    dict along with the asset would silently empty every zoomed-out readout — the
    2026-09-24 failure again, in the other direction. Asset out, statistics in.
    """
    from publish import runtime_index

    from sensisat.layers import LAYERS
    index = runtime_index()

    stray, missing = [], []
    for name in LAYERS:
        layer = index["layers"].get(name)
        if layer is None:
            continue                      # not built in this checkout
        if not layer.get("asset"):
            missing.append(f"  {name}: no layer-level asset — the viewer draws nothing")
        for island, entry in layer["islands"].items():
            if "asset" in entry:
                stray.append(f"  {name}/{island}: per-island asset survived the contract")
            if "bbox" not in entry or "stats" not in entry:
                missing.append(f"  {name}/{island}: lost bbox or stats — the far regime needs both")
    assert not stray, "\n".join(stray)
    assert not missing, "\n".join(missing)


def test_the_index_no_longer_advertises_the_per_island_shape():
    """The first half of the contract above. It needs no build, so it runs in CI:
    `runtime_index()` sets the shape whether or not any layer is built."""
    from publish import runtime_index

    assert runtime_index()["shape"] == "archipelago", "the shape field still advertises the shim"


@pytest.mark.needs_rasters      # reads the STAC item folders of buildings-dated
def test_one_rule_decides_the_island_slug():
    """"Gran Canaria" is stored as gran-canaria.tif, and ONE rule must decide that.

    A second naming rule resolves for the islands whose name happens to match and
    404s for the rest — which is how this was first written, and it gave three of
    eight.

    It used to be asserted on the per-island asset href in index.json. The contract
    of 2026-10-06 removed that href, and the `_slug` import from publish.py with it,
    so the duplication cannot recur there. The rule still decides where the
    catalogue writes items, so that is where it is checked now.
    """
    from sensisat.catalog import _slug
    from sensisat.config import ISLAND_BBOX

    layer_dir = PROCESSED / "buildings-dated"

    slugs = {_slug(i) for i in ISLAND_BBOX}
    found = {d.name.removeprefix("buildings-dated-")
             for d in layer_dir.iterdir() if d.is_dir()}
    assert found, "no per-island item directories on disk"
    assert found <= slugs, f"item directories no island slug explains: {sorted(found - slugs)}"


def test_publish_has_no_island_slug_rule_of_its_own():
    """The other half of the test above. It needs no build, so it runs in CI.

    publish.py must not grow its own copy of the island naming rule again."""
    assert "_slug" not in (ROOT / "scripts" / "publish.py").read_text(), (
        "publish.py imports _slug again: it has no per-island paths left to build")


@pytest.mark.needs_rasters      # reads catalog.json and the STAC items
def test_every_item_links_only_to_files_that_are_published():
    """The published catalogue must not link to a build intermediate.

    Found 2026-10-07. Every STAC item named its own island's COG — Tenerife's item
    carried `href: ../tenerife.tif` — while `publish.py` ships one raster per layer,
    `archipelago.tif`. So the published items linked to files the published tree does
    not contain. On the live bucket those links answered 200 only because the objects
    uploaded before the archipelago migration had never been deleted; pruning them as
    orphans, which is what prompted this check, would have 404'd every item at once.

    `assets-resolve` cannot see it. That gate runs inside build.py against
    `data/processed/`, where the intermediates are present by construction — they
    were just written. It proves the catalogue is usable WHERE IT WAS BUILT, which is
    not the claim a reader needs. CLAUDE.md #14 says a valid catalogue is not a usable
    one; this adds that one usable in the source tree is not a published one.

    So the invariant is asserted against the predicate that decides what ships, not
    against a directory listing: no item may resolve to a file `publish.py` would
    leave behind. That holds whether or not dist/ has been assembled.
    """
    import pystac

    from sensisat.catalog import is_build_intermediate

    root = PROCESSED / "catalog.json"

    unpublished = []
    checked = 0
    for child in pystac.Catalog.from_file(str(root)).get_children():
        for item in child.get_items():
            item_dir = Path(item.get_self_href()).parent
            for key, asset in item.assets.items():
                target = (item_dir / asset.href).resolve()
                checked += 1
                if is_build_intermediate(target.name, target.parent.name):
                    unpublished.append(f"  {item.id}.{key} -> {target.name}")
    assert checked, "no assets found to check"
    assert not unpublished, (
        "published items link to files publish.py does not ship:\n"
        + "\n".join(unpublished[:12]))


def test_publish_refuses_links_a_reader_cannot_follow(tmp_path):
    """The gate that would have caught the 2026-09-24 defect the day it shipped.

    Runs on a fixture, not on dist/, so it proves the rule in a checkout with no
    build. Three cases, because "resolves" is two separate properties and both have
    to hold: the target must exist, AND it must sit inside the published tree. An
    href climbing out to data/processed/ resolves on the machine that built it and
    on no host anywhere.
    """
    import json

    import numpy as np
    from publish import broken_published_links
    from rasterio.transform import from_origin

    from sensisat import catalog, layers
    from sensisat.grid import PIXEL_DEG
    from sensisat.raster import write_cog

    data = tmp_path / "dist" / "data"
    layer_dir = data / "buildings-dated"
    layer_dir.mkdir(parents=True)
    arr = np.zeros((2, 64, 64), "uint8")
    t = from_origin(-15.5, 28.1, PIXEL_DEG, PIXEL_DEG)
    island = write_cog(layer_dir / "gran-canaria.tif", arr, t, "EPSG:4326")
    mosaic = write_cog(layer_dir / catalog.mosaic_file("buildings-dated"), arr, t, "EPSG:4326")

    # A year series, because the cadastre's time span ends where it does.
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            {"extent_by_year": {"2026": 0.0}}, island, base_dir=data)
    catalog.save(catalog.build_catalog(
        [catalog.collection_for(layers.LAYERS["buildings-dated"], [item])]), data)
    (data / "index.json").write_text(json.dumps(
        {"layers": {"buildings-dated": {"asset": f"buildings-dated/{mosaic.name}"}}}))
    island.unlink()                         # what publish.py does: intermediates stay behind
    assert broken_published_links(data) == [], "a correct published tree was refused"

    # 1. The original defect: the mosaic is what is linked, so without it, every link fails.
    mosaic.rename(tmp_path / "away.tif")
    broken = broken_published_links(data)
    assert any("not published" in b for b in broken), broken
    assert any("index.json:buildings-dated" in b for b in broken), (
        "the viewer's own link was not checked")
    (tmp_path / "away.tif").rename(mosaic)

    # 2. An href that resolves only on the build machine, by climbing out of dist/.
    outside = tmp_path / "processed.tif"
    write_cog(outside, arr, t, "EPSG:4326")
    item_json = next(data.rglob("buildings-dated-gran-canaria.json"))
    doc = json.loads(item_json.read_text())
    doc["assets"]["data"]["href"] = "../../../../processed.tif"
    item_json.write_text(json.dumps(doc))
    assert (item_json.parent / "../../../../processed.tif").resolve().exists()
    broken = broken_published_links(data)
    assert any("outside the published tree" in b for b in broken), broken


def test_prune_refuses_what_the_live_site_still_links_to():
    """The deletion that would have taken the catalogue down, refused by construction.

    On 2026-10-06 the plan said to prune 56 "orphaned" per-island COGs. Every live
    STAC item linked to one. The order that makes them deletable — upload the items
    that point at the mosaic, THEN prune — was only a sentence in a PR description.
    This asserts the script enforces it: the same keys are refused while the live
    catalogue still links to them, and freed once it does not. No network: the trees
    are dictionaries.
    """
    from prune_r2 import link_targets, refusals

    def tree(item_href: str) -> dict[str, str]:
        return {
            "catalog.json": json.dumps({"links": [
                {"rel": "child", "href": "./buildings-dated/collection.json"}]}),
            "buildings-dated/collection.json": json.dumps({"links": [
                {"rel": "item", "href": "./buildings-dated-tenerife/buildings-dated-tenerife.json"}]}),
            "buildings-dated/buildings-dated-tenerife/buildings-dated-tenerife.json":
                json.dumps({"assets": {"data": {"href": item_href}}}),
            "index.json": json.dumps({"layers": {
                "buildings-dated": {"asset": "buildings-dated/archipelago.tif"}}}),
        }

    before, after = tree("../tenerife.tif"), tree("../archipelago.tif")
    key = "buildings-dated/tenerife.tif"
    published = {"buildings-dated/archipelago.tif"}

    live_before = link_targets(before.__getitem__, "")
    assert key in live_before, "the walk missed the item's own asset"

    # Corrected items built locally but NOT yet uploaded: the live site still links.
    local_after = link_targets(after.__getitem__, "")
    refused = refusals([key], published, local_after, live_before)
    assert key in refused and "LIVE" in refused[key], (
        "pruning before the upload was allowed — the 2026-10-06 outage")

    # Uploaded: nothing links to it anywhere, so it really is an orphan now.
    live_after = link_targets(after.__getitem__, "")
    assert refusals([key], published, local_after, live_after) == {}

    # CodeRabbit, PR #14: the corrected ITEMS uploaded but the index not yet — which
    # is what an upload interrupted after the items and before index.json (uploaded
    # last) leaves behind. The live index is still the pre-contract "both" shape and
    # links every island's COG from islands[*].asset.
    half = dict(after)
    half["index.json"] = json.dumps({"layers": {"buildings-dated": {
        "asset": "buildings-dated/archipelago.tif",
        "islands": {"Tenerife": {"asset": "buildings-dated/tenerife.tif"}}}}})
    refused = refusals([key], published, local_after, link_targets(half.__getitem__, ""))
    assert key in refused and "LIVE" in refused[key], (
        "a key the live index still links to was called free")

    # And a published file is never an orphan, whatever links to it.
    now = f"covered-agriculture/{catalog.mosaic_file('covered-agriculture')}"
    assert "published" in refusals([now], {now}, set(), set())[now]


def test_the_ten_metre_file_stays_on_the_server_when_nothing_links_to_it():
    """A map opened before the 5 m release, or one reading an index.json from the browser's
    cache, asks for the old file by its old name. It must find the old file: not the new one
    (it would report four times the buildings, issue #86) and not nothing."""
    from prune_r2 import refusals

    from sensisat.catalog import mosaic_file

    old = "buildings-dated/archipelago.tif"
    assert mosaic_file("buildings-dated") != "archipelago.tif", "the new file took the old one's name"
    assert "10 m building layer" in refusals([old], set(), set(), set())[old]


def test_the_file_with_the_years_out_of_place_stays_on_the_server():
    """The same for the settlement layer: a map left open over the release would read the old
    file's index of blocks and then blocks of the new one (issue #69)."""
    from prune_r2 import refusals

    from sensisat.catalog import mosaic_file

    old = "settlement-era-a/archipelago.tif"
    assert mosaic_file("settlement-era-a") != "archipelago.tif"
    assert "out of place" in refusals([old], set(), set(), set())[old]


def test_the_files_of_the_release_before_stay_on_the_server():
    """All seven files took a new name in the data update of December 2026, so every map and
    every index.json from before it asks for a file under its old one."""
    from prune_r2 import refusals

    from sensisat.catalog import mosaic_file
    from sensisat.layers import LAYERS

    before = {name: "archipelago.tif" for name in LAYERS} | {
        "buildings-dated": "archipelago-5m.tif", "settlement-era-a": "archipelago-aligned.tif"}
    keys = [f"{name}/{file}" for name, file in before.items()]
    assert not set(keys) & {f"{name}/{mosaic_file(name)}" for name in LAYERS}, "a new file took an old name"
    kept = refusals(keys, set(), set(), set())
    assert all("KEPT" in kept[key] for key in keys)


def test_prune_does_not_read_a_failed_check_as_absence(monkeypatch):
    """Only a 404 means "gone". A 403 or a timeout means "unknown", and stops.

    Not hypothetical: Cloudflare answered this script's first run with 403 on every
    request because of its User-Agent. When `_exists` turned every failure into
    False, that run would have reported all 56 objects "already gone" and finished
    green having checked nothing (CodeRabbit, PR #14).
    """
    import io
    import urllib.error
    import urllib.request

    import prune_r2

    def answer(code):
        def fake(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO())
        return fake

    monkeypatch.setattr(urllib.request, "urlopen", answer(404))
    assert prune_r2._exists("k") is False

    for code in (403, 500):
        monkeypatch.setattr(urllib.request, "urlopen", answer(code))
        with pytest.raises(SystemExit, match=str(code)):
            prune_r2._exists("k")

    def timeout(req, timeout=None):
        raise TimeoutError("timed out")
    monkeypatch.setattr(urllib.request, "urlopen", timeout)
    with pytest.raises(SystemExit, match="refusing to guess"):
        prune_r2._exists("k")


# ---------------------------------------------------------------------------
# Third-party notices: the licences of the bundled JavaScript travel with the site
# ---------------------------------------------------------------------------

def test_runtime_packages_leave_out_build_tools(tmp_path):
    """The notices list what the bundle can contain: the lockfile's runtime packages,
    nested ones included, never a dev-only build tool. Each is named by where it is
    installed, so a nested copy is not mistaken for a top-level one."""
    from publish import runtime_packages

    lock = tmp_path / "package-lock.json"
    lock.write_text(json.dumps({"packages": {
        "": {"name": "sensisat-viewer"},
        "node_modules/ol": {"version": "10.0.0"},
        "node_modules/geotiff/node_modules/pako": {"version": "2.0.0"},
        "node_modules/esbuild": {"version": "0.24.0", "dev": True},
    }}))
    assert runtime_packages(lock) == ["geotiff/node_modules/pako", "ol"]


def test_notices_read_each_installation_where_it_is(tmp_path):
    """npm nests a second copy of a package when two dependants need different
    versions. The notice must come from the copy that is actually installed there:
    reading node_modules/<name> instead crashes when there is no top-level copy, and
    when there is one it reports that copy's version and licence for both."""
    from publish import third_party_notices

    def install(path: str, version: str, licence_text: str) -> None:
        root = tmp_path / "node_modules" / path
        root.mkdir(parents=True)
        (root / "package.json").write_text(json.dumps({"version": version, "license": "MIT"}))
        (root / "LICENSE").write_text(licence_text)

    lock = tmp_path / "package-lock.json"
    packages = {"": {"name": "sensisat-viewer"},
                "node_modules/geotiff": {"version": "2.1.0"},
                "node_modules/geotiff/node_modules/pako": {"version": "2.1.0"}}
    install("geotiff", "2.1.0", "geotiff licence")
    install("geotiff/node_modules/pako", "2.1.0", "nested pako licence")

    # Only a nested copy: the old lookup read node_modules/pako and crashed.
    lock.write_text(json.dumps({"packages": packages}))
    text = third_party_notices(tmp_path / "node_modules", lock)
    assert "\npako 2.1.0 " in text and "nested pako licence" in text

    # A different top-level copy as well: both are listed, each with its own notice.
    packages["node_modules/pako"] = {"version": "1.0.11"}
    install("pako", "1.0.11", "top-level pako licence")
    lock.write_text(json.dumps({"packages": packages}))
    text = third_party_notices(tmp_path / "node_modules", lock)
    assert "\npako 1.0.11 " in text and "top-level pako licence" in text
    assert "\npako 2.1.0 " in text and "nested pako licence" in text
    assert "node_modules/geotiff/node_modules/pako" in text


def test_every_runtime_package_has_its_notice_in_the_shipped_file():
    """OpenLayers (BSD-2-Clause) and geotiff.js (MIT) require their notice to travel
    with every copy of their code; the bundle is minified with legal comments dropped,
    so this file is where the notices live. Every runtime package must appear in it,
    and OpenLayers' own copyright line with it."""
    from publish import VIEWER, runtime_packages, third_party_notices

    if not (VIEWER / "node_modules").exists():
        pytest.skip("viewer/node_modules not installed")
    text = third_party_notices()
    for path in runtime_packages():
        name = path.split("node_modules/")[-1]
        assert f"\n{name} " in text, f"{path} is bundled but has no entry in the notices"
    assert "OpenLayers Contributors" in text, "the OpenLayers BSD notice is missing"
    assert "Permission is hereby granted" in text, "no MIT notice text was included"
    lerc = text.split("\nlerc ")[1].split("-" * 78)[0]
    assert "END OF TERMS AND CONDITIONS" in lerc, "lerc is under Apache-2.0, which asks for a copy of the licence"


def test_a_package_without_a_licence_file_gets_the_text_or_stops_the_publication(tmp_path):
    from publish import third_party_notices

    root = tmp_path / "node_modules" / "bare"
    root.mkdir(parents=True)
    lock = tmp_path / "package-lock.json"
    lock.write_text(json.dumps({"packages": {"": {}, "node_modules/bare": {"version": "1.0.0"}}}))
    package = {"version": "1.0.0", "repository": {"url": "https://example.org/bare"}}
    (root / "package.json").write_text(json.dumps({**package, "license": "Apache-2.0"}))
    text = third_party_notices(tmp_path / "node_modules", lock)
    assert "\nbare 1.0.0 — Apache-2.0\n" in text and "https://example.org/bare" in text
    assert "Version 2.0, January 2004" in text and "END OF TERMS AND CONDITIONS" in text

    # An MIT text names its author, so there is none to fall back on. And what a package
    # declares is never made into the name of a file.
    (tmp_path / "Secret.txt").write_text("not a licence")
    for declared in ("MIT", str(tmp_path / "Secret"), "../../README.md/../Apache-2.0", ["Apache-2.0"], None):
        (root / "package.json").write_text(json.dumps({**package, "license": declared}))
        with pytest.raises(SystemExit, match="bare ships no licence file.*LICENCE_TEXTS"):
            third_party_notices(tmp_path / "node_modules", lock)


def test_every_link_between_the_published_pages_leads_to_a_published_file(tmp_path):
    """On a site assembled as copy_tree does, links as a browser reads them. The notices
    exist only there, so no check on the repository can see their name change."""
    from publish import broken_page_links

    site = tmp_path / "site"
    for name in viewer_files():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        if (VIEWER / name).exists():
            shutil.copy2(VIEWER / name, site / name)
        else:
            (site / name).touch()                           # the built files, not in git
    bundle = site / "app.bundle.js"
    bundle.write_text("""a='<a href="about-the-data.html#accuracy">';b="<a href=\\"es/\\">"[0]""")
    (site / NOTICES).touch()
    # From es/, the second link of the script points at es/es/: the only one that is wrong.
    assert broken_page_links(site) == ["  es/index.html -> es/"]
    # A version in the address of the script does not hide its links.
    page = site / "es" / "index.html"
    page.write_text(page.read_text().replace("app.bundle.js", "app.bundle.js?v=2"))
    assert "app.bundle.js?v=2" in page.read_text()
    assert broken_page_links(site) == ["  es/index.html -> es/"]
    bundle.write_text("")
    assert broken_page_links(site) == []

    (site / NOTICES).rename(site / "NOTICES.txt")
    assert broken_page_links(site) == [f"  about-the-data.html -> {NOTICES}",
                                       f"  es/about-the-data.html -> ../{NOTICES}"]
    (site / "NOTICES.txt").rename(site / NOTICES)

    page = site / "how-it-works.html"
    for link, good in {"https://sensisat.org/es/about-the-data": True, "/about-the-data": True, "es/": True,
                       "https://sensisat.org/gone": False, "gone.png": False, "pictures/": False,
                       "../outside.txt": False, "https://example.org/gone": True,
                       # Our own site, written in the other ways that a browser accepts.
                       "//sensisat.org/gone": False, "http://sensisat.org/gone": False, "HTTPS://SensiSat.org/gone": False,
                       "https://sensisat.org:443/gone": False, "//sensisat.org/es/": True, "http://SENSISAT.ORG:80/es/": True,
                       "//example.org/gone": True, "https://sensisat.org.example.com/gone": True,
                       "https://data.sensisat.org/gone": True, "mailto:somebody@sensisat.org": True,
                       "#here": True, "#gone": False, "about-the-data.html#accuracy": True,
                       "about-the-data.html#gone": False, "https://sensisat.org/es/about-the-data#accuracy": True,
                       # The disk of a Mac finds this one, and the site does not have it.
                       "Pictures/place.jpg": False, "pictures/place.jpg": True, "ES/": False}.items():
        page.write_text(f'<!-- <a href="old.html"> --><p id="here"><a class="x" href="{link}">')
        (tmp_path / "outside.txt").touch()
        assert broken_page_links(site) == ([] if good else [f"  how-it-works.html -> {link}"]), link


# --- the pages: what they link to, and what they tell other sites ---------

#: page -> the address it is served at. The host drops ".html" and redirects the long
#: form (/about-the-data.html answers 307 to /about-the-data), and a canonical address
#: must be one that answers itself, not one that redirects.
URLS = {"index.html": "https://sensisat.org/", "about-the-data.html": "https://sensisat.org/about-the-data",
        "how-it-works.html": "https://sensisat.org/how-it-works",
        "es/index.html": "https://sensisat.org/es/",
        "es/about-the-data.html": "https://sensisat.org/es/about-the-data"}
#: The pages there are. The Spanish ones join the day they are added (issue #80).
PAGES = [name for name in viewer_files() if name.endswith(".html")]
REPORT_FORM = ROOT / ".github" / "ISSUE_TEMPLATE" / "report-an-error.yml"


def _attributes(page: str) -> list[str]:
    html = re.sub(r"(?s)<!--.*?-->", "", (VIEWER / page).read_text())
    return re.findall(r'(?<![\w-])(?:href|src|content)="([^"]*)"', html)


def _meta(page: str) -> dict[str, str]:
    return dict(re.findall(r'<meta (?:name|property)="([^"]+)"\s+content="([^"]*)"',
                           (VIEWER / page).read_text()))


def _social_picture(page: str) -> str:
    """The picture has words in it, so there is one per language."""
    return "social-preview-es.png" if page.startswith("es/") else "social-preview.png"


@pytest.mark.parametrize("page", PAGES)
def test_every_local_file_a_page_names_is_shipped(page):
    """publish.py copies a fixed list. A picture or icon added to a page and not to the
    list works in the repository and answers 404 on the site. Covers relative links and
    the absolute sensisat.org ones, which social networks need. A relative link is read
    from the page's own folder, as a browser does."""
    shipped = {*viewer_files(), NOTICES}
    routes = {url: name for name, url in URLS.items()}
    local = set()
    for value in _attributes(page):
        value = value.split("#")[0]
        if value in routes:
            local.add(routes[value])
        elif value.startswith("https://sensisat.org/"):
            local.add(value.removeprefix("https://sensisat.org/"))
        elif re.fullmatch(r"[\w./-]+\.\w+", value):
            local.add(posixpath.normpath(posixpath.join(posixpath.dirname(page), value)))
    assert {"icon.svg", _social_picture(page)} <= local
    assert local <= shipped, f"{page} names files that are not shipped: {sorted(local - shipped)}"
    assert "favicon.ico" in shipped         # asked for by address, never named in a page


def test_every_file_a_stylesheet_names_is_shipped():
    """The same for pictures and fonts named inside the stylesheets. None is today, so
    this is here for the first one. Not ol.css: OpenLayers' own, it exists only after a
    build, and names no file."""
    for sheet in ("style.css", "about.css"):
        assert _missing_from_stylesheet((VIEWER / sheet).read_text()) == set(), sheet
    # Names are compared as the browser reads them: URL() is url(), ./a is a.
    for css, missing in {"a { background: url('new.png') }": {"new.png"},
                         "a { background: URL(New.png) }": {"New.png"},
                         '@IMPORT "new.css";': {"new.css"},
                         "a { mask: url(icon.svg ) } b { mask: url('./icon.svg') }": set(),
                         "a { mask: url(data:image/png;base64,AA) } /* url(old.png) */": set()}.items():
        assert _missing_from_stylesheet(css) == missing, css


def _missing_from_stylesheet(css: str) -> set[str]:
    css = re.sub(r"(?s)/\*.*?\*/", "", css)
    named = re.findall(r"""(?i)url\(\s*["']?([^"')]+)|@import\s+["']([^"']+)""", css)
    names = {(a or b).strip() for a, b in named}
    return {posixpath.normpath(n) for n in names
            if not n.lower().startswith(("data:", "#"))} - set(VIEWER_FILES)


def test_every_shipped_file_that_is_not_in_git_is_made_by_the_build():
    """OpenLayers' stylesheet was once copied by hand: publish.py worked on the machine that
    had the copy and on no other, and told the others to run a build that does not make it."""
    tracked = subprocess.run(["git", "ls-files", "."], cwd=VIEWER, capture_output=True, text=True, check=True)
    build = json.loads((VIEWER / "package.json").read_text())["scripts"]["build"]
    made = set(VIEWER_FILES) - set(tracked.stdout.splitlines())
    assert made == {"app.bundle.js", "ol.css"}
    assert all(re.search(rf"[ =]{re.escape(name)}( |$)", build) for name in made), build


def test_the_check_above_would_see_a_missing_file(monkeypatch):
    import publish
    monkeypatch.setattr(publish, "VIEWER_FILES",
                        [n for n in publish.VIEWER_FILES if n != "social-preview.png"])
    with pytest.raises(AssertionError, match="social-preview.png"):
        test_every_local_file_a_page_names_is_shipped("index.html")


def test_the_pages_in_spanish_are_shipped_and_checked_like_the_others(tmp_path, monkeypatch):
    """With Spanish pages made from the real ones, in a copy of viewer/: publish.py puts
    them in dist/site/es/, and the checks here follow their links from that folder."""
    import publish
    viewer = tmp_path / "viewer"
    viewer.mkdir()
    (viewer / "pictures").mkdir()
    for name in [*(n for n in VIEWER_FILES if (VIEWER / n).exists()), translation.TEXTS_EN]:
        shutil.copy2(VIEWER / name, viewer / name)
    for built in ("app.bundle.js", "ol.css"):              # not in git
        (viewer / built).touch()
    translation.create(viewer)
    pages = ["es/about-the-data.html", "es/index.html"]
    monkeypatch.setattr(sys.modules[__name__], "VIEWER", viewer)
    monkeypatch.setattr(publish, "VIEWER", viewer)
    assert viewer_files() == [*VIEWER_FILES, *pages]
    for page in pages:
        test_every_local_file_a_page_names_is_shipped(page)
        test_a_shared_link_has_a_title_a_sentence_and_a_picture(page)

    for name, folder in (("DIST", "dist"), ("SITE", "dist/site"), ("DATA", "dist/data")):
        monkeypatch.setattr(publish, name, tmp_path / folder)
    monkeypatch.setattr(publish, "PROCESSED", tmp_path / "processed")
    (tmp_path / "processed").mkdir()
    monkeypatch.setattr(publish, "third_party_notices", lambda: "")
    publish.copy_tree()
    assert all((tmp_path / "dist/site" / page).read_text() == (viewer / page).read_text() for page in pages)

    # A link left as it is in English points inside es/, where there is no such file.
    page = viewer / pages[0]
    page.write_text(page.read_text().replace('"../about.css"', '"about.css"'))
    with pytest.raises(AssertionError, match="es/about.css"):
        test_every_local_file_a_page_names_is_shipped(pages[0])


@pytest.mark.parametrize("page", PAGES)
def test_a_shared_link_has_a_title_a_sentence_and_a_picture(page):
    from PIL import Image
    meta, html = _meta(page), (VIEWER / page).read_text()
    assert f'<link rel="canonical" href="{URLS[page]}">' in html
    assert meta["og:url"] == URLS[page]
    assert meta["og:description"] == meta["description"]
    assert f"<title>{meta['og:title']}</title>" in html
    other = URLS.get(page.removeprefix("es/") if page.startswith("es/") else f"es/{page}")
    if page.removeprefix("es/") in translation.PAGES and (VIEWER / "es" / page.removeprefix("es/")).exists():
        # Search engines believe a pair only when each page names itself and the other.
        english, spanish = sorted((URLS[page], other), key=lambda url: "/es/" in url)
        assert re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', html) == [
            ("en", english), ("es", spanish), ("x-default", english)]
        locales = ["en_GB", "es_ES"][::-1 if page.startswith("es/") else 1]
        assert [meta["og:locale"], meta["og:locale:alternate"]] == locales
    assert meta["twitter:card"] == "summary_large_image" and meta["og:image:alt"]
    picture = _social_picture(page)
    assert meta["og:image"] == f"https://sensisat.org/{picture}"
    with Image.open(VIEWER / picture) as im:
        assert im.size == (int(meta["og:image:width"]), int(meta["og:image:height"]))
        # Some chat programs give up on a large picture.
        assert (VIEWER / picture).stat().st_size < 300 * 1024


@pytest.mark.parametrize("name", ["social-preview.png", "social-preview-es.png"])
def test_the_picture_was_drawn_from_the_current_reading_of_the_cadastre(name):
    """The picture shows the building layer and prints the date the register was read.
    Both are pixels, so the check is on the copy of the date that the same run of
    scripts/social_image.py writes into the file."""
    from PIL import Image
    with Image.open(VIEWER / name) as im:
        source = im.text["Source"]
    drawn = re.search(r"Dirección General del Catastro \(Spain\), accessed (\S+);", source)
    assert drawn, f"no access date in the picture's metadata: {source!r}"
    assert drawn.group(1) == cadastre_read_date(), (
        f"viewer/{name} was drawn from the cadastre as read on {drawn.group(1)}, "
        f"and the layer now holds the reading of {cadastre_read_date()}. "
        "Redraw it: python scripts/social_image.py")


def _colours_of_the_map() -> dict:
    """The colours in the map's code, by what they mean, as (red, green, blue)."""
    def rgb(text: str) -> tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", text)[:3])

    app, change = ((VIEWER / n).read_text() for n in ("app.js", "change.js"))
    own = re.search(r"^const C = \{(.*?)^\};", app, re.M | re.S).group(1)
    ramps = {kind: re.search(rf"def\.kind === '{kind}'\) \{{\s*return \['case'.*?band,(.*?)\]\];", app, re.S).group(1)
             for kind in ("percent", "trend")}
    return {"own": {name: rgb(c) for name, c in re.findall(r"(\w+):\s*\[([^\]]+)\]", own)},
            "ramps": {kind: [(int(at), rgb(c)) for at, c in re.findall(r"(\d+), \[([^\]]+)", stops + "]")]
                      for kind, stops in ramps.items()},
            # As the legend shows them: `swatch`, where a class has one.
            "change": {int(code): rgb(swatch or c) for code, c, swatch in re.findall(
                r"code: (\d+), colour: \[([^\]]+)\](?:,\s*swatch: \[([^\]]+)\])?", change)}}


def test_the_pictures_have_the_colours_of_the_map():
    """The map's colours for new and lost ground were changed and the picture and the text
    were not: the page said "green is new" of a layer that draws it light blue."""
    import layer_pictures as drawn
    colours = _colours_of_the_map()
    assert colours["own"].items() >= {"built": drawn.BUILT, "undated": drawn.UNDATED, "green": drawn.GREENHOUSE}.items()
    assert colours["ramps"] == {"percent": drawn.SEALED[1:], "trend": drawn.SURFACE[1:]}
    assert colours["change"] == {1: drawn.GAINED, 2: drawn.LOST, 10: drawn.UNCHANGED, 11: drawn.DENSER, 12: drawn.THINNER}
    # And what is painted, class by class: a constant with the right colour can be put on the wrong one.
    import numpy as np
    codes = sorted(colours["change"])
    painted = drawn.paint("loss-events", np.array([codes]))[0]
    assert {code: tuple(int(v) for v in rgb) for code, rgb in zip(codes, painted, strict=True)} == colours["change"]


def test_the_violet_square_in_the_text_is_the_violet_of_the_map():
    """Table 1 shows the colour of a building without a year beside the word."""
    red, green, blue = _colours_of_the_map()["own"]["undated"]
    square = re.search(r"\.violet \{([^}]*)\}", (VIEWER / "about.css").read_text())[1]
    assert f"background: #{red:02x}{green:02x}{blue:02x};" in square
    for page in ("about-the-data.html", "es/about-the-data.html"):
        shown = re.sub(r"(?s)<!--.*?-->", "", (VIEWER / page).read_text())    # a comment holds the English
        assert re.search(r'violeta? <span class="violet" aria-hidden="true"></span>', shown), page


def test_the_page_calls_new_and_lost_ground_by_the_colours_of_the_map():
    """Two colours are named in words. Their hue is checked, so that a new colour in change.js
    asks for a new word here and on both pages."""
    import colorsys
    change = _colours_of_the_map()["change"]
    hue = {code: 360 * colorsys.rgb_to_hsv(*(v / 255 for v in rgb))[0] for code, rgb in change.items()}
    assert 180 < hue[1] < 220, "new cover is no longer light blue"
    assert min(hue[2], 360 - hue[2]) < 15, "lost cover is no longer red"
    for name, words in {"about-the-data.html": "Light blue is new, red is gone,",
                        "es/about-the-data.html": "El azul claro es lo nuevo, el rojo es lo que ha desaparecido"}.items():
        page = " ".join(re.sub(r"<!--.*?-->", "", (VIEWER / name).read_text(), flags=re.S).split())
        assert words in page, name


@pytest.mark.parametrize("layer", LAYERS)
def test_the_picture_of_a_layer_was_drawn_from_the_published_one(layer, monkeypatch):
    """A rebuild changes the layers and not the pictures of them on the page. The check is
    on the digest of the layer's statistics that scripts/layer_pictures.py writes in each file."""
    from copy import deepcopy

    import layer_pictures
    from PIL import Image

    from sensisat import facts
    with Image.open(VIEWER / "pictures" / f"{layer}.png") as im:
        drawn = im.text[layer_pictures.STATISTICS_KEY]
    assert drawn == layer_pictures.statistics_digest(layer), (
        f"viewer/pictures/{layer}.png was drawn from another build of the layer. "
        "Redraw the pictures: python scripts/layer_pictures.py")
    other = deepcopy(facts.stats())                 # the same total, another number inside
    other[layer]["Tenerife"]["properties"]["anything"] = 1
    monkeypatch.setattr(facts, "stats", lambda: other)
    assert drawn != layer_pictures.statistics_digest(layer)


@pytest.mark.parametrize("name", ["tracker", "evolution", "ours"])
def test_the_pictures_of_the_village_were_drawn_from_the_published_layers(name):
    """By the statistics of the two layers, not by their pixels: scripts/layer_pictures.py
    says what that leaves out."""
    import layer_pictures
    from PIL import Image
    with Image.open(VIEWER / "pictures" / f"years-{name}.jpg") as im:
        drawn = im.info["comment"].decode()
    assert drawn == f"{layer_pictures.STATISTICS_KEY}: " + " ".join(
        map(layer_pictures.statistics_digest, layer_pictures.VILLAGE_LAYERS)), (
        "Redraw the pictures: python scripts/layer_pictures.py")


@pytest.mark.parametrize("page", ["viewer/index.html", "viewer/about-the-data.html", "viewer/how-it-works.html", "README.md",
                                  *(f"viewer/{name}" for name in PAGES if name.startswith("es/"))])
def test_the_report_link_opens_a_form_that_exists(page):
    """GitHub opens the form by its file name, and falls back to an empty issue without
    a word when no such file is there."""
    linked = re.findall(r"/issues/new\?template=([\w.-]+)", (ROOT / page).read_text())
    assert set(linked) == {REPORT_FORM.name}
    assert REPORT_FORM.exists()


def test_the_report_form_is_one_github_accepts():
    """GitHub drops a form it cannot read and shows an empty issue instead, with no
    message to anyone, so its rules are checked here."""
    import yaml
    form = yaml.safe_load(REPORT_FORM.read_text())
    assert form["name"] and form["description"]
    fields = [b for b in form["body"] if b["type"] != "markdown"]
    ids = [b["id"] for b in fields]
    assert len(ids) == len(set(ids)) and all(b["attributes"]["label"] for b in fields)
    assert {b["type"] for b in fields} <= {"input", "textarea", "dropdown", "checkboxes"}
    required = {b["id"] for b in fields if b.get("validations", {}).get("required")}
    # A typo on the page has no place, year or proof, so none of those may block the report.
    assert required == {"layer", "expected"} and {"place", "year", "evidence"} <= set(ids)
    options = next(b for b in fields if b["id"] == "layer")["attributes"]["options"]
    assert len(options) == len(set(options)) and all(isinstance(o, str) for o in options)

    intro = next(b for b in form["body"] if b["type"] == "markdown")["attributes"]["value"]
    assert "This report is public" in intro and "home address" in intro
    assert "También puedes escribir en español." in intro
    assert yaml.safe_load((REPORT_FORM.parent / "config.yml").read_text())["blank_issues_enabled"] is True


def test_the_map_says_so_when_its_script_never_runs():
    """The message is in the page and shown by a timer in CSS; the script's first act is
    to remove it. Lose any one of the three and readers see "Loading…" for ever, or the
    message over a working map."""
    html, css, js = ((VIEWER / n).read_text() for n in ("index.html", "style.css", "app.js"))
    assert 'id="stalled"' in html and re.search(r"#stalled \{[^}]*animation: stalled", css)
    assert js.index("el('stalled')?.remove()") < js.index("\nstart();\n")


def test_the_map_the_page_and_the_form_name_the_layers_alike():
    """The menu's titles, in text.en.js, are the source. The page's download table and the form's list
    are read by someone who has just looked at that menu."""
    from sensisat.catalog import mosaic_file
    js = (VIEWER / "text.en.js").read_text()
    menu = dict(re.findall(r"^    '([a-z0-9-]+)': \{\n(?:      \.\.\.\w+,\n)?      title: '([^']+)'", js, re.M))
    assert set(menu) == set(LAYERS)

    page = (VIEWER / "about-the-data.html").read_text()
    for layer, title in menu.items():
        url = f"https://data.sensisat.org/{layer}/{mosaic_file(layer)}"
        assert f'<td class="layer"><a href="{url}">{title}</a></td>' in page, layer
        assert f'pixel_meaning("{layer}")' in page, layer
    # The page says that all the files share one name, if they do. It does not say which: that went out of date.
    one_name = len({mosaic_file(layer) for layer in LAYERS}) == 1
    assert ("All seven files\n  have the same name, so rename" in page) == one_name
    assert "<code>archipelago" not in page

    import yaml
    options = next(b for b in yaml.safe_load(REPORT_FORM.read_text())["body"]
                   if b.get("id") == "layer")["attributes"]["options"]
    assert options[:len(menu)] == list(menu.values())


def test_the_spanish_map_and_page_name_the_layers_alike():
    """The titles of text.es.js are the menu; the page names the layers in three tables and
    in its text. A layer renamed in one place would send a reader to look for another."""
    from sensisat.catalog import mosaic_file
    titles = dict(re.findall(r"^    '([a-z0-9-]+)': \{\n(?:      \.\.\.\w+,\n)?      // en [^\n]*\n      title: '([^']+)'",
                             (VIEWER / "text.es.js").read_text(), re.M))
    assert set(titles) == set(LAYERS)
    page = re.sub(r"<!--.*?-->", "", (VIEWER / "es/about-the-data.html").read_text(), flags=re.S)
    for layer, title in titles.items():
        url = f"https://data.sensisat.org/{layer}/{mosaic_file(layer)}"
        assert f'<td class="layer"><a href="{url}">{title}</a></td>' in page, layer
        assert re.search(rf'<td class="layer" role="cell">{re.escape(title)}\s*<img src="\.\./pictures/{layer}\.png"', page), layer
    one_name = len({mosaic_file(layer) for layer in LAYERS}) == 1
    assert ("Los siete archivos\n  tienen el mismo nombre, así que cambie" in page) == one_name
    assert "<code>archipelago" not in page
    # In the text a name can lose what stands in brackets, and nothing else.
    short = {re.sub(r" \([^)]*\)$", "", t) for t in titles.values()}
    named = {" ".join(n.split()) for n in re.findall(r"<em>([A-ZÁÉ][^<]*)</em>", page)}
    layers = {n for n in named if re.match(r"(Edificios|Zonas|Invernaderos|Suelo|Tendencia)", n)}
    assert len(layers) >= 6 and layers <= short | set(titles.values()), layers
    # The words of the map's own buttons, where the page quotes them.
    menu = (VIEWER / "es/index.html").read_text()
    assert "La vista «Añadido desde»" in page and ">Añadido desde</button>" in menu
    glossary = (ROOT / "docs/spanish-glossary.md").read_text()
    assert all(f"| {title} |" in glossary for title in titles.values())


def test_a_map_that_disagrees_with_its_statistics_is_named_with_a_command_that_works(tmp_path, monkeypatch, capsys):
    """`--layer` is refused while other layers are of an earlier version, so --all is there too."""
    import publish

    from sensisat import qa
    (tmp_path / "statistics").mkdir()
    (tmp_path / "statistics" / "layers.json").write_text("{}")
    monkeypatch.setattr(publish, "PROCESSED", tmp_path)
    monkeypatch.setattr(qa, "mosaic_statistics", lambda path, name, *a: qa.Gate(
        "statistics", name, "archipelago", name != "loss-events", 1.0, "the same"))
    monkeypatch.setattr(qa, "same_places", lambda *a: qa.Gate("places", "settlement-era-a", "archipelago", True, 1.0, ""))
    assert not publish.maps_are_right()
    assert "build.py --layer loss-events --no-seam, or --all if" in capsys.readouterr().out


def test_publish_stops_while_the_spanish_is_not_current(tmp_path, monkeypatch, capsys):
    import publish
    import sync_docs
    import translation
    (tmp_path / "catalog.json").touch()
    monkeypatch.setattr(publish, "PROCESSED", tmp_path)
    monkeypatch.setattr(publish, "copy_tree", lambda: pytest.fail("dist/ was assembled"))
    monkeypatch.setattr(publish.subprocess, "run", lambda *a, **k: pytest.fail("it went on"))
    monkeypatch.setattr(sys, "argv", ["publish.py"])
    monkeypatch.setattr(sync_docs, "run", lambda check: 0)
    monkeypatch.setattr(sync_docs, "whole_suite", lambda: pytest.fail("the tests spoke first"))
    monkeypatch.setattr(translation, "check", lambda: 6)
    assert publish.main() == 3
    assert "a Spanish text is not current" in capsys.readouterr().out


@pytest.mark.parametrize("link, good", [("../how-it-works.html", True), ("../", True), ("./", True),
                                        ("../about-the-data.html#accuracy", True), ("how-it-works.html", False),
                                        ("../../how-it-works.html", False)])
def test_a_spanish_page_is_read_from_its_own_folder(link, good, tmp_path):
    from publish import broken_page_links
    (tmp_path / "es").mkdir()
    for name in ("index.html", "how-it-works.html", "app.bundle.js", "es/index.html"):
        (tmp_path / name).touch()
    (tmp_path / "about-the-data.html").write_text('<h2 id="accuracy">')
    (tmp_path / "es" / "about-the-data.html").write_text(f'<a href="{link}">')
    assert broken_page_links(tmp_path) == ([] if good else [f"  es/about-the-data.html -> {link}"])


def test_a_gate_that_cannot_start_says_why(monkeypatch, capsys):
    """pytest writes nothing on its standard output when a package or conftest.py is broken."""
    import sync_docs
    monkeypatch.setattr(sync_docs, "_as_a_gate", lambda *selection: subprocess.CompletedProcess(
        selection, 4, stdout="", stderr="ImportError while loading conftest"))
    assert sync_docs.figure_gate() == 4
    assert "ImportError while loading conftest" in capsys.readouterr().out
    assert sync_docs.whole_suite() == 1
    assert capsys.readouterr().out.count("ImportError while loading conftest") == 2


def _publish_as_far_as_the_tests(tmp_path, monkeypatch, suite, unnamed=(), index=None) -> int:
    """publish.main() over an empty build in which every check before the tests passes."""
    import publish
    import sync_docs
    import translation

    from sensisat import data_version, qa
    (tmp_path / "statistics").mkdir()
    (tmp_path / "statistics" / "layers.json").write_text("{}")
    (tmp_path / "catalog.json").touch()
    monkeypatch.setattr(publish, "PROCESSED", tmp_path)
    monkeypatch.setattr(publish, "require_node", lambda: None)
    monkeypatch.setattr(publish, "runtime_index", lambda: index or {"layers": {}})
    monkeypatch.setattr(qa, "mosaic_statistics", lambda *a: qa.Gate("m", "", "", True, 0, ""))
    monkeypatch.setattr(qa, "same_places", lambda *a: qa.Gate("m", "", "", True, 0, ""))
    monkeypatch.setattr(data_version, "problems", lambda folder: list(unnamed))
    monkeypatch.setattr(publish, "sources_are_listed", lambda: True)          # not the files of this computer
    monkeypatch.setattr(sync_docs, "run", lambda check: 0)
    monkeypatch.setattr(translation, "check", lambda: 0)
    monkeypatch.setattr(sync_docs, "whole_suite", suite)
    monkeypatch.setattr(sys, "argv", ["publish.py"])
    return publish.main()


def test_publish_stops_when_any_test_fails(tmp_path, monkeypatch, capsys):
    """The figure gate alone let a mistake in the arithmetic through, on a machine from
    which nothing had been pushed (issue #72). index.json is there before the tests run:
    a rebuild deletes it, and the tests that read it cannot be skipped here."""
    import publish
    monkeypatch.setattr(publish, "copy_tree", lambda: pytest.fail("dist/ was assembled"))
    monkeypatch.setattr(publish.subprocess, "run", lambda *a, **k: pytest.fail("it went on"))
    seen = []

    def suite():
        seen.append((tmp_path / "index.json").exists())
        return 1
    assert _publish_as_far_as_the_tests(tmp_path, monkeypatch, suite) == 3
    assert seen == [True]
    assert "while a test fails" in capsys.readouterr().out


@pytest.mark.parametrize("before", [None, '{"the one": "of the release before"}'])
@pytest.mark.parametrize("stops", ["a test", "the figure review", "a link", "the keyboard", "nothing"])
def test_a_refused_release_does_not_stay_on_the_map_of_this_computer(tmp_path, monkeypatch, stops, before):
    """The map reads this index.json, and it would show what was refused (issue #103)."""
    import publish
    index = tmp_path / "index.json"
    if before:
        index.write_text(before)
    refused = '{"layers":{},"version":"refused"}'

    def suite():
        assert index.read_text() == refused                                 # what the tests have to read
        if stops == "the keyboard":
            raise KeyboardInterrupt
        return int(stops == "a test")
    monkeypatch.setattr(publish.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, int(stops == "the figure review")))
    for name, value in {"build_bundle": lambda: None, "copy_tree": lambda: (tmp_path / "data").mkdir(),
                        "DATA": tmp_path / "data", "SITE": tmp_path / "site", "report": lambda: 1.0,
                        "keep_version": lambda data: data / "versions" / "x", "broken_published_links": lambda *a: [],
                        "broken_page_links": lambda site: ["a -> b"] if stops == "a link" else []}.items():
        monkeypatch.setattr(publish, name, value)

    def release() -> int:
        return _publish_as_far_as_the_tests(tmp_path, monkeypatch, suite, index={"layers": {}, "version": "refused"})
    if stops == "the keyboard":
        with pytest.raises(KeyboardInterrupt):
            release()
    else:
        assert release() == {"a test": 3, "the figure review": 3, "a link": 4, "nothing": 0}[stops]
    there = index.read_text() if index.exists() else None
    assert there == (refused if stops == "nothing" else before)


@pytest.mark.parametrize("failing", [None, "figures", "others"])
def test_the_whole_suite_is_two_halves_that_leave_nothing_out(failing, monkeypatch, capsys):
    import sync_docs
    halves = {}

    def gate(*selection):
        name = "figures" if selection == (sync_docs.GATE,) else "others"
        halves[name] = selection
        return subprocess.CompletedProcess(selection, int(name == failing), stdout=f"{name}: 5 passed", stderr="")
    monkeypatch.setattr(sync_docs, "_as_a_gate", gate)
    assert sync_docs.whole_suite() == int(failing is not None)
    # One half is the gate's file and the other is everything but that file, by its name:
    # a list of the other files would leave out the next one.
    assert halves == {"figures": (sync_docs.GATE,), "others": (f"--ignore={sync_docs.GATE}",)}
    assert (ROOT / sync_docs.GATE).exists()
    assert ("FAIL" in capsys.readouterr().out) == (failing is not None)


def test_the_hook_is_started_with_an_empty_input(tmp_path):
    """Started from a terminal, scripts/verify_m4c.py let the pre-push hook read the
    terminal, and waited for ever (issue #72). Here the parent's input is a pipe that stays
    open and silent, as a terminal does."""
    hook = tmp_path / "hook"
    hook.write_text("#!/bin/sh\nwhile read -r line; do :; done\nexit 7\n")
    hook.chmod(0o755)
    code = f"import sys, verify_m4c; from pathlib import Path; sys.exit(verify_m4c.hook_exit(Path({str(hook)!r})))"
    process = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT / "scripts", stdin=subprocess.PIPE)
    try:
        assert process.wait(timeout=20) == 7
    finally:
        process.kill()
        process.stdin.close()


#: The pages to read, with sections, tables and figures that cite each other.
READING_PAGES = ["about-the-data.html", "how-it-works.html", "es/about-the-data.html"]


def _reading_page(name: str) -> str:
    """The page without its comments. A Spanish one with the words of a citation, and only
    those, as in English: the same rules then read both."""
    page = re.sub(r"<!--.*?-->", "", (VIEWER / name).read_text(), flags=re.S)
    if name.startswith("es/"):
        for spanish, english in (("sección", "Section"), ("tabla", "Table"), ("figura", "Figure"), ("anexo", "Appendix")):
            page = re.sub(rf"\b{spanish}(?=\s(?:\d|[A-Z]\b))", english, page, flags=re.I)
    return page


@pytest.mark.parametrize("name", READING_PAGES)
def test_the_contents_of_the_page_list_every_heading_in_order(name):
    """Each heading's text stands twice in the page, so a reworded or added one could
    leave the contents behind. The numbers are the browser's, by position, in both."""
    page = _reading_page(name)
    contents = re.search(r'<nav class="toc".*?</nav>', page, re.S).group(0)
    headings = re.findall(r'<section id="([^"]+)"[^>]*>\s*<h2>(.*?)</h2>|<h3 id="([^"]+)">(.*?)</h3>', page, re.S)
    assert len(headings) == len(re.findall(r"<h[23]\b", page)), "a heading without an id"
    assert (re.findall(r'<a href="#([^"]+)">(.*?)</a>', contents, re.S)
            == [(a or c, b or d) for a, b, c, d in headings])


@pytest.mark.parametrize("name", READING_PAGES)
def test_every_section_table_and_appendix_is_cited_by_its_own_number(name):
    """A section moved or a table added renumbers the rest, and "Section 7" would then
    send a reader to another subject. So the number in a citation is checked against the
    place it links to, and a section or an appendix is never cited without a link."""
    page = _reading_page(name)
    place = {i: f"Section {n}" for n, i in enumerate(re.findall(r'<section id="([^"]+)">', page), 1)}
    tables = re.findall(r'<caption id="([^"]+)">(Table \d+)\. ', page)
    assert [name for _, name in tables] == [f"Table {n}" for n in range(1, len(re.findall(r"<table\b", page)) + 1)]
    appendices = re.findall(r'<section id="([^"]+)" class="appendix">\s*<h2>(Appendix [A-Z])\. ', page)
    assert [name for _, name in appendices] == [f"Appendix {c}" for c in "ABCDEFGH"[:len(appendices)]]
    pictures = re.findall(r'<figure id="([^"]+)">.*?<figcaption>(Figure \d+)\. ', page, re.S)
    assert [name for _, name in pictures] == [f"Figure {n}" for n in range(1, page.count("<figure") + 1)]
    place |= dict(tables) | dict(appendices) | dict(pictures)

    cited = re.findall(r'<a href="#([^"]+)">((?:Section|Table|Figure) \d+|Appendix [A-Z])</a>', page)
    assert cited and [(i, text) for i, text in cited if place.get(i) != text] == []
    assert {name for _, name in tables + appendices + pictures} <= {text for _, text in cited}, "one is never cited"
    unlinked = re.sub(r"<a [^>]*>.*?</a>|<h2>.*?</h2>", "", page, flags=re.S)
    assert re.findall(r"(?i)\bsection\s+\d+|\bAppendix\s+[A-Z]\b", unlinked) == []
    assert {int(n) for n in re.findall(r"\bTable\s+(\d+)", page)} <= set(range(1, len(tables) + 1))
    notes = re.findall(r'<li id="n(\d+)">', page)
    assert re.findall(r'<sup><a href="#n(\d+)">\1</a></sup>', page) == notes, "numbered in the order cited"


def test_the_two_reading_pages_and_the_readme_link_to_each_other():
    how, data = ((VIEWER / n).read_text() for n in ("how-it-works.html", "about-the-data.html"))
    assert 'href="how-it-works.html"' in data and 'href="about-the-data.html"' in how
    assert "https://sensisat.org/how-it-works" in (ROOT / "README.md").read_text()
    assert 'href="https://github.com/LucaLovagnini/sensi-sat#readme"' in how


def test_every_link_from_one_page_into_the_repository_or_another_page_has_a_target():
    """scripts/verify_m4b.py checks the links on the network; this runs without one. A file
    or a heading renamed here would otherwise leave a link on the site that leads nowhere."""
    def anchor(heading: str) -> str:                       # as GitHub makes it
        return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")

    for name in READING_PAGES:
        page = _reading_page(name)
        ids = set(re.findall(r'\bid="([^"]+)"', page))
        assert {h for h in re.findall(r'href="#([^"]+)"', page)} <= ids, name
        for other, place in re.findall(r'href="([\w-]+\.html)#([^"]+)"', page):
            assert f'id="{place}"' in (VIEWER / other).read_text(), f"{name}: {other}#{place}"
        for path, _, place in re.findall(r'sensi-sat/blob/main/([^"#]+)(#([^"]+))?"', page):
            assert (ROOT / path).exists(), f"{name}: {path}"
            if place:
                headings = re.findall(r"(?m)^#+ (.+)$", (ROOT / path).read_text())
                assert place in map(anchor, headings), f"{name}: {path}#{place}"


def test_the_limit_the_page_states_is_the_one_publish_enforces():
    from publish import SIZE_BUDGET_MIB
    page = " ".join((VIEWER / "how-it-works.html").read_text().split())
    assert f"refuses to publish more than {SIZE_BUDGET_MIB:.0f} MiB, unless" in page


# ---------------------------------------------------------------------------
# The data is published from the source files that the list in git names (issue #75)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("content, unlisted, goes_on", [
    (b"the coast", False, True), (b"the coast, drawn again", False, False), (b"the coast", True, True), (None, False, True)],
    ids=["the listed one", "another content", "one more, not listed", "not here"])
def test_the_data_is_not_published_from_other_source_files(toy, monkeypatch, capsys, content, unlisted, goes_on):
    import publish
    import sync_docs
    import translation
    from toy import more
    coast = toy.zones / "islands.geojson"
    coast.write_bytes(b"the coast")
    toy.run("list_downloads.py")
    listed = (toy.figures / "data" / "downloads.csv").read_text()
    coast.write_bytes(content) if content else coast.unlink()
    if unlisted:
        (toy.raw / "hrl" / "1.zip").write_bytes(b"an order")
    toy.processed.mkdir(exist_ok=True)
    (toy.processed / "catalog.json").write_text("{}")
    monkeypatch.setattr(publish, "PROCESSED", toy.processed)
    monkeypatch.setattr(sync_docs, "run", lambda check: 0)
    monkeypatch.setattr(translation, "check", lambda: 0)
    monkeypatch.setattr(publish, "maps_are_right", lambda: True)
    # The next thing that it looks at, so that the test ends there.
    monkeypatch.setattr(publish.data_version, "problems", lambda folder: ["it went on"])
    monkeypatch.setitem(sys.modules, "list_downloads", more.load("list_downloads.py"))      # with the toy's folders
    assert publish.assemble(150) == 3
    said = capsys.readouterr().out
    assert ("it went on" in said) == goes_on
    assert ("--replace zones" in said and "refusing to assemble dist/ while the list names" in said) != goes_on
    assert ("data/raw/hrl/1.zip" in said) == unlisted
    assert (toy.figures / "data" / "downloads.csv").read_text() == listed


# ---------------------------------------------------------------------------
# The pages alone (issue #110)
# ---------------------------------------------------------------------------

def _as_online(version: str = "2000-01-02") -> dict[str, str]:
    """The copy of the data version that `_pages_alone` has, as the data server holds it."""
    from publish import index_json, runtime_index
    index = {**runtime_index(built=False), "version": version}
    for layer in index["layers"].values():
        layer.update(asset=f"../../{layer['asset']}", bytes=1, title="worded otherwise since")
    return {f"versions/{version}/statistics/version.json": json.dumps({"version": version, "files": {"a": "b"}}),
            f"versions/{version}/index.json": index_json(index)}


def _pages_alone(tmp_path, monkeypatch, online, suite=lambda without_maps: 0, unnamed=()) -> int:
    """publish.py --pages, in a checkout that has the statistics and no map file."""
    import publish
    import sync_docs
    import translation
    import upload_r2
    processed = tmp_path / "processed"
    shutil.copytree(PROCESSED / "statistics", processed / "statistics")
    (processed / "statistics" / "version.json").write_text('{"files": {"a": "b"}, "version": "2000-01-02"}')
    monkeypatch.setattr(publish, "PROCESSED", processed)
    monkeypatch.setattr(publish, "DIST", tmp_path / "dist")
    monkeypatch.setattr(publish, "SITE", tmp_path / "dist" / "site")
    monkeypatch.setattr(publish, "require_node", lambda: None)
    monkeypatch.setattr(publish, "build_bundle", lambda: None)
    monkeypatch.setattr(publish, "third_party_notices", lambda: "notices")
    monkeypatch.setattr(publish, "viewer_files", lambda: ["index.html"])
    monkeypatch.setattr(publish, "broken_page_links", lambda folder: [])
    monkeypatch.setattr(publish, "maps_are_right", lambda: pytest.fail("there are no maps to look at"))
    monkeypatch.setattr(publish, "sources_are_listed", lambda: pytest.fail("there are no downloads to look at"))
    monkeypatch.setattr(publish.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(publish.data_version, "problems", lambda folder: list(unnamed))
    monkeypatch.setattr(upload_r2, "online_text", online)
    monkeypatch.setattr(sync_docs, "run", lambda check: 0)
    monkeypatch.setattr(translation, "check", lambda: 0)
    monkeypatch.setattr(sync_docs, "whole_suite", suite)
    monkeypatch.setattr(sys, "argv", ["publish.py", "--pages"])
    return publish.main()


def test_the_pages_alone_are_assembled_without_the_map_files(tmp_path, monkeypatch, capsys):
    ran = []
    online = _as_online()
    assert _pages_alone(tmp_path, monkeypatch, online.get, lambda without_maps: ran.append(without_maps) or 0) == 0
    assert ran == [True]
    assert sorted(f.relative_to(tmp_path / "dist").as_posix() for f in (tmp_path / "dist").rglob("*") if f.is_file()) \
        == ["site/THIRD-PARTY-NOTICES.txt", "site/index.html"]
    said = capsys.readouterr().out
    assert "npx wrangler deploy" in said and "upload_r2.py" not in said


def _refused():
    raise urllib.error.URLError("no connection")


@pytest.mark.parametrize("change, why", [
    (lambda online: online.clear(), "2000-01-02 is not online"),
    (lambda online: online.update({"versions/2000-01-02/statistics/version.json": '{"version": "2000-01-02", "files": {}}'}),
     "is online with other data"),
    (lambda online: online.update({key: text.replace('"start":', '"begin":') for key, text in online.items()}),
     "is not the one that this code makes"),
    (None, "did not say whether it has"),
], ids=["not online", "other data", "another index", "no answer"])
def test_pages_whose_data_is_not_online_are_not_assembled(tmp_path, monkeypatch, capsys, change, why):
    """They read it there, so the map would not start, or would show what they were not written about."""
    online = _as_online()
    if change:
        change(online)
    asked = online.get if change else lambda key: _refused()
    assert _pages_alone(tmp_path, monkeypatch, asked, lambda **_: pytest.fail("it went on")) == 3
    assert why in capsys.readouterr().out and not (tmp_path / "dist").exists()


def test_old_maps_beside_new_pages_are_not_given_the_name_of_the_new_data(tmp_path, monkeypatch, capsys):
    """After a merge the statistics are new and the maps, which are not in git, are those of the last build."""
    assert _pages_alone(tmp_path, monkeypatch, _as_online().get, unnamed=["a map has changed"]) == 3
    said = capsys.readouterr().out
    assert "a map has changed" in said and "fresh clone" in said and "--catalog-only" not in said


def test_the_pages_alone_want_all_the_maps_or_none(tmp_path, monkeypatch, capsys):
    from sensisat.catalog import mosaic_path
    one = mosaic_path(tmp_path / "processed", "loss-events")
    one.parent.mkdir(parents=True)
    one.touch()
    monkeypatch.setattr(shutil, "copytree", partial(shutil.copytree, dirs_exist_ok=True))
    assert _pages_alone(tmp_path, monkeypatch, lambda key: pytest.fail("it went on")) == 3
    assert "the maps of 1 of the 7 layers (loss-events)" in capsys.readouterr().out


def test_without_the_map_files_only_the_tests_that_read_them_may_skip(monkeypatch):
    """GitHub's rule (tests/conftest.py, rule 3), which counts them in a run of the whole suite.
    With the map files it is the rule of every gate: none may."""
    import sync_docs
    seen = []

    def run(command, env, **_):
        seen.append((env.get("SENSISAT_CI"), env.get("SENSISAT_NO_SKIPS"), sync_docs.GATE in " ".join(command)))
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
    monkeypatch.setattr(sync_docs.subprocess, "run", run)
    for setting in ("SENSISAT_CI", "SENSISAT_NO_SKIPS"):
        monkeypatch.setenv(setting, "1")
    assert sync_docs.whole_suite(without_maps=True) == sync_docs.whole_suite() == 0
    assert seen == [("1", None, False)] + [(None, "1", True)] * 2
