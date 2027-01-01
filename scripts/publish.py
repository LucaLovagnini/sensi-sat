"""Assemble the deployable site into dist/ — everything a static host needs, nothing else.

    python scripts/publish.py            # build dist/
    python scripts/upload_r2.py --allow-index    # dist/data/ -> R2 (you run this), before the merge
    python scripts/publish.py --pages    # build dist/site/ alone, also without the map files: GitHub does

Three things happen here that do not happen in `build.py`, and each exists for a
reason measured in `docs/design/scaling.md`:

1. **One runtime index instead of a 64-request STAC walk (guardrail G2).** The
   viewer used to learn what exists by fetching the catalogue, then 7 collections,
   then 56 items. STAC's nested form is right for a catalogue someone browses with
   their own tools; it is wrong for a page load. `index.json` carries the same
   information in one file. **The STAC catalogue is still published** — it is a
   deliverable in its own right, and dropping it would cost interoperability to buy
   speed we can get another way.

2. **Two trees, because they go to two places.** The repository is not the website:
   scripts, docs, raw downloads and notebooks have no business on a public host.
   `dist/site/` is the shell (HTML, CSS, one JS bundle) served by Workers Assets;
   `dist/data/` is the published layers, uploaded to R2. They are split because
   Workers Assets has no way to exclude a directory from upload — `.assetsignore`
   was tried and is NOT honoured by this wrangler, it merely uploads the ignore file
   too — and because the rasters need a host that implements `Range`, which the
   assets platform does not.

3. **A size budget (guardrail G6).** The build fails if dist/ exceeds a threshold,
   so a future layer cannot quietly multiply what every visitor pays for. The
   sealing layer is already more than half the total; this is not hypothetical.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sensisat import data_version  # noqa: E402
from sensisat import encoding as enc  # noqa: E402
from sensisat.config import PROCESSED, ROOT  # noqa: E402
from sensisat.layers import LAYERS, temporal_end  # noqa: E402

DIST = ROOT / "dist"
SITE = DIST / "site"      # -> Workers Assets (wrangler.jsonc points here)
DATA = DIST / "data"      # -> R2 (scripts/upload_r2.py)
VIEWER = ROOT / "viewer"
SIZE_BUDGET_MIB = 100.0

# Files the viewer needs. Anything not listed does not reach the public host.
VIEWER_FILES = ["index.html", "about-the-data.html", "how-it-works.html", "style.css", "about.css",
                "ol.css", "app.bundle.js",
                # The tab icon (the .ico for browsers and pages that ask for
                # /favicon.ico) and the picture a shared link shows, which other
                # sites' servers fetch: scripts/social_image.py draws them.
                "icon.svg", "favicon.ico", "social-preview.png", "social-preview-es.png",
                # The pictures of the first table: scripts/layer_pictures.py draws them.
                "pictures/place.jpg", *(f"pictures/{layer}.png" for layer in LAYERS),
                # One village in two datasets and in the layer made of them, same script.
                *(f"pictures/years-{name}.jpg" for name in ("place", "tracker", "evolution", "ours")),
                "_headers"]          # security headers, read by the assets platform


def viewer_files() -> list[str]:
    """What dist/site/ gets: the list above and the pages in Spanish, found rather than
    listed. `sensisat/translation.py` refuses any other file in that folder."""
    return VIEWER_FILES + sorted(p.relative_to(VIEWER).as_posix() for p in (VIEWER / "es").rglob("*.html"))


def require_node() -> None:
    """Refuse before anything slow when Node or the viewer's packages are missing.

    Refuse rather than warn: carrying on would ship whatever app.bundle.js is on disk,
    which may predate the last edit to app.js. The tests of the map and the third-party
    notices need them too.
    """
    if shutil.which("node") is None:
        raise SystemExit("  refusing to assemble dist/: Node is not installed (or not on PATH), and the "
                         "map is built and tested with it. CONTRIBUTING.md says which version.")
    if not (VIEWER / "node_modules").exists():
        raise SystemExit("  refusing to assemble dist/: viewer/node_modules is missing, so the "
                         "bundle cannot be rebuilt and app.bundle.js may be stale.\n"
                         "  run `npm ci` in viewer/")


def build_bundle() -> None:
    """Rebuild the JavaScript bundle (guardrail G3) so dist/ is never stale."""
    print("  bundling javascript…")
    subprocess.run(["npm", "run", "build", "--silent"], cwd=VIEWER, check=True,
                   capture_output=True)


#: Series that are CUMULATIVE — a running total, not a per-period amount. The
#: distinction decides what a MISSING entry means, and getting it wrong produces a
#: number that falls when it can only rise. Mirrored in `viewer/count.js`; the two
#: are checked against each other by `tests/test_publish.py`.
CUMULATIVE_SERIES = {"extent_by_year", "extent_by_epoch", "surface_km2"}


def _sum_cumulative(series: list[dict]) -> dict:
    """Sum running totals across islands, carrying each one's last value forward.

    A published per-island series ends at that island's last recorded construction:
    Fuerteventura and La Gomera stop at 2025, La Graciosa at 2023. Adding only the
    islands that HAVE a 2026 entry dropped the others, and the archipelago read
    93.87 km2 at 2026 against 102.96 at 2025.

    Before an island's first entry it contributes nothing; after its last it goes on
    contributing that last total, because the buildings are still standing.
    """
    keys = sorted({k for o in series for k in o}, key=float)
    carried = [0.0] * len(series)
    out: dict = {}
    for k in keys:
        total = 0.0
        for i, o in enumerate(series):
            v = o.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                carried[i] = float(v)
            total += carried[i]
        out[k] = round(total, 6)
    return out


#: Areas named after the class they measure rather than with a `_km2` suffix: the
#: provenance classes of a year layer, which `derive.provenance_summary` writes
#: under the labels of `encoding.PROVENANCE`. Mirrored in `viewer/count.js` as
#: CLASS_AREA_KEYS, checked against this by `tests/test_publish.py`.
CLASS_AREA_KEYS = {label for code, label in enc.PROVENANCE.items() if code != enc.P_NOT_BUILT}

_KM2 = re.compile(r"_km2(_|$)")
_YEAR_KEY = re.compile(r"(^|_)year$")


def is_extensive(key: str) -> bool:
    """Is this statistic an AMOUNT, so that the archipelago holds the islands' sum?

    Areas are — every key carrying `_km2`, plus the class areas above — and so are
    the cumulative series. Nothing else is: a survey year, a count of epochs, a
    number of municipalities describe an island, and adding them produced
    "surveyed 16187" and "municipalities 90" (issue #29).
    """
    return key in CUMULATIVE_SERIES or bool(_KM2.search(key)) or key in CLASS_AREA_KEYS


def _is_share(key: str) -> bool:
    return key.endswith("_pct") or "share" in key


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


#: What `_combine_labels` returns when no single value describes the islands.
_OMIT = object()


def _combine_labels(key: str, values: list):
    """One value for a label the islands each carry.

    The same on every island: passed through. Different calendar years: the span
    they cover, "2021–2025". Anything else that differs — eight municipality counts,
    which overlap because a municipality spanning two islands is counted on both —
    has no single value for the islands together and is left out, rather than one
    island's value being published as everyone's.
    """
    first = values[0]
    if all(v == first for v in values):
        return first
    if _YEAR_KEY.search(key) and all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        return f"{min(values)}–{max(values)}"
    return _OMIT


def _sum_extensive(key: str, values: list):
    """Add amounts island by island, as deep as they are nested.

    `change_km2` is `{period: {new_cover_km2, loss_of_cover_km2}}`. This once summed
    one level only and `setdefault` kept the FIRST island's period dicts, so
    index.json published El Hierro's gain and loss as the archipelago's: +0.05 km²
    new in 2018-2021 where the eight islands add to +1.95 (issue #29). A period an
    island does not report adds nothing, which is right for amounts per period.
    """
    if all(_is_number(v) for v in values):
        return round(sum(values), 6)
    if all(isinstance(v, dict) for v in values):
        out = {}
        for k in sorted({k for v in values for k in v}):
            summed = _sum_extensive(k, [v[k] for v in values if k in v])
            if summed is not _OMIT:
                out[k] = summed
        return out
    return _combine_labels(key, values)         # mixed shapes: not an amount after all


def archipelago_stats(per_island: dict) -> dict:
    """Totals for all eight islands, summed from the published per-island figures.

    The Python twin of `sumStats` in `viewer/count.js`, with the same rules, and
    `tests/test_publish.py` runs both over the real statistics of every layer.

    **Only extensive quantities are summed** (`is_extensive`): areas, and the
    cumulative series with their carry-forward. **Percentages are deliberately left
    out rather than averaged.** A share of one island is not a share of the
    archipelago, and a footprint-weighted mean of eight shares lands 0.01 off the
    figure `facts.py` publishes — which is precisely the kind of quiet disagreement
    the M4c gate exists to prevent. The viewport-scoped panel computes those properly
    from `stats.zonal()` zones; until then the page says nothing rather than
    something nearly right. **Everything else is a label** (`_combine_labels`):
    passed through when every island agrees, never added.
    """
    out: dict = {}
    keys = {k for v in per_island.values() for k in v.get("stats", {})}
    for key in sorted(keys):
        if _is_share(key):
            continue
        values = [v["stats"][key] for v in per_island.values() if key in v.get("stats", {})]
        if key in CUMULATIVE_SERIES and all(isinstance(v, dict) for v in values):
            value = _sum_cumulative(values)
        elif is_extensive(key):
            value = _sum_extensive(key, values)
        else:
            value = _combine_labels(key, values)
        if value is not _OMIT:
            out[key] = value
    return out


def pixel_area_table(step_deg: float = 0.1) -> dict:
    """Ground area of one pixel at each latitude, as data the viewer looks up.

    A "10 m" pixel is 8.983e-05 degrees on both axes, which at 28 degN is 9.98 m
    north-south but only 8.83 m east-west — about 88 m2, not 100. Counting pixels
    and multiplying by a nominal size overstates area by ~12 % (CLAUDE.md #2).

    The viewer needs that correction to turn a pixel count into square kilometres,
    and the one thing it must NOT do is work the number out for itself: that would
    put a second definition of ground area in the project, in a language where
    nothing checks it, and the wrong answer looks entirely plausible. So the values
    come from `raster.row_areas_m2` — the same function every published figure is
    computed with — and ship in index.json.

    Sampling every 0.1 degrees is enough because the quantity follows cos(latitude)
    and so is smooth: across the archipelago's 27.5–29.6 degN span it moves about
    2 %, and linear interpolation between samples this close is accurate to roughly
    one part in three million. Twenty-two numbers.

    The areas are those of a shared 10 m pixel, and `pixel_deg` says so. The building
    layer's pixels are half as wide, and the viewer scales by the size it reads from each
    file (`rowAreas` in viewer/count.js).
    """
    import math

    from rasterio.transform import Affine

    from sensisat.config import CANARIES_BBOX
    from sensisat.grid import PIXEL_DEG
    from sensisat.raster import row_areas_m2

    west, south, _, north = CANARIES_BBOX
    lat0 = math.floor(south / step_deg) * step_deg
    lat1 = math.ceil(north / step_deg) * step_deg

    # One row per real pixel across the whole span, so the values are the ones the
    # build itself would use, then sampled. The array is ~23,000 floats.
    top = lat1 + PIXEL_DEG          # so the first row CENTRE sits above lat1
    height = int(math.ceil((top - lat0) / PIXEL_DEG)) + 1
    transform = Affine(PIXEL_DEG, 0.0, west, 0.0, -PIXEL_DEG, top)
    native = row_areas_m2((height, 1), transform)[:, 0]
    centres = top - PIXEL_DEG * (np.arange(height) + 0.5)

    n = int(round((lat1 - lat0) / step_deg)) + 1
    values = []
    for i in range(n):
        lat = lat0 + i * step_deg
        # The nearest row centre is at most half a pixel (4.5e-05 deg) away, which
        # moves the area by about one part in ten million.
        values.append(round(float(native[int(np.abs(centres - lat).argmin())]), 6))
    return {"lat0": round(lat0, 6), "step": step_deg, "pixel_deg": PIXEL_DEG, "values": values}


def runtime_index(built: bool = True) -> dict:
    """One file describing every published layer (guardrail G2). Without the sizes of the map
    files if they are not `built` here.

    **One asset per layer, not one per island.** The viewer draws the whole
    archipelago from a single COG, because OpenLayers cannot composite several
    GeoTIFF sources into one layer — multiple `sources` become BANDS of one image.
    Per-island entries stay, carrying each island's bbox and published statistics:
    they are what a zone panel sums, and what the STAC items describe.

    Deliberately small and flat. Everything richer — provenance, lineage, licences,
    band descriptions — stays in the STAC items, which ship alongside.
    """
    from sensisat.catalog import mosaic_file, mosaic_path
    from sensisat.config import ISLAND_BBOX

    stats_path = PROCESSED / "statistics" / "layers.json"
    stats = json.loads(stats_path.read_text()) if stats_path.exists() else {}

    layers: dict[str, dict] = {}
    for name, spec in LAYERS.items():
        asset = mosaic_path(PROCESSED, name)
        if built and not asset.exists():
            continue
        islands = {}
        for island, entry in sorted(stats.get(name, {}).items()):
            if island not in ISLAND_BBOX:
                continue
            island_entry = {
                "bbox": list(ISLAND_BBOX[island]),
                "stats": entry.get("properties", {}),
                "headline_km2": entry.get("headline_km2"),
            }
            # CONTRACTED 2026-10-06. Each island used to carry its own `asset`
            # here, because the then-deployed viewer read `islands[island].asset`
            # while the archipelago viewer reads `layers[id].asset`, and index.json
            # sits at ONE well-known URL that both fetch — so changing the shape
            # would have broken whichever side was deployed second, SILENTLY, with
            # the page still answering 200 and the layers simply never drawing.
            # That happened on 2026-09-24. Emitting both let the data and the
            # bundle be deployed in either order; that was the EXPAND.
            #
            # Production has served the archipelago viewer since 2026-09-25 and was
            # re-verified live on 2026-10-06, so the per-island asset has no reader
            # left. What stays is bbox and stats: the far regime sums the published
            # figures of the islands a view touches, so those are load-bearing and
            # always were.
            islands[island] = island_entry
        headline = [v["headline_km2"] for v in islands.values() if v["headline_km2"] is not None]
        layers[name] = {
            "title": spec.title, "measure": spec.measure, "encoding": spec.encoding,
            "resolution_m": spec.resolution_m, "sources": spec.sources,
            # The same end the STAC collection states (layers.temporal_end): for the
            # cadastre, read from its statistics rather than declared.
            "start": spec.start,
            "end": temporal_end(spec, {i: e.get("properties", {})
                                       for i, e in stats.get(name, {}).items()}),
            # Relative to index.json itself, not to the site root: the viewer sits at
            # a different depth in the repo than in the deployed site, so a
            # root-relative path would resolve correctly in only one of them.
            "asset": f"{name}/{mosaic_file(name)}",
            **({"bytes": asset.stat().st_size} if built else {}),
            "stats": archipelago_stats(islands),
            "headline_km2": round(sum(headline), 4) if headline else None,
            "islands": islands,
        }
    return {"generated": "sensisat",
            # The name a paper cites (sensisat/data_version.py). The map shows this one, and
            # not one written in the page: it is the name of the numbers it is showing.
            "version": data_version.name(PROCESSED),
            # Names what a consumer should expect to find. "archipelago" means one
            # asset per LAYER, covering all eight islands; the per-island entries
            # carry bbox and statistics but no asset of their own. It read "both"
            # between 2026-09-25 and 2026-10-06, while two viewer vintages shared
            # this file; a reader that still expects "both" is reading a file
            # written before the contract.
            "shape": "archipelago",
            "stac": "catalog.json",
            # Renamed from `pixel_area_m2` when the building layer went to 5 m, on
            # purpose. A viewer from before that takes every pixel for a 10 m one. Reading
            # this index it finds the 5 m file but no table it knows, and falls back to the
            # published island totals, which are right. That alone is not enough: with an
            # OLD index.json from its cache it has the old table, and would report four
            # times the buildings if the 5 m raster had taken the old one's name. So the
            # raster has a name of its own (`LayerSpec.mosaic_name`) and the old file stays
            # on the server. With both, every mix of old and new viewer, index and raster
            # shows a right number (docs/viewer.md §7).
            "ground_area": pixel_area_table(), "layers": layers}


def index_json(index: dict) -> str:
    """index.json as written: compact. Not cosmetic: the published size counts these
    bytes (`catalog.published_sizes`), so the separators move a published figure
    (docs/pipeline.md). `build.py` measures the total with this, before the file exists."""
    return json.dumps(index, separators=(",", ":"))


def _not_published(directory: str, names: list[str]) -> set[str]:
    """What `copy_tree` leaves out of dist/data/ (a `shutil.copytree` ignore callable).

    The per-island COGs, which are no longer published. They are still built, still
    gated and still the thing statistics are computed from — but every STAC item now
    names the archipelago mosaic, and the viewer reads that one file. Shipping both
    would put dist/ at roughly 101 MiB against the 100 MiB budget (G6), to publish
    the same pixels twice.

    And anything a machine left behind (`.DS_Store`, editor backups): the same rule
    keeps them out of the published total (`catalog.published_sizes`), so what is
    copied here and what the documents say is published cannot drift apart.
    """
    from sensisat.catalog import is_build_intermediate, is_local_clutter
    layer = Path(directory).name
    return {n for n in names if is_build_intermediate(n, layer) or is_local_clutter(n)}


#: The licence notices of the JavaScript bundled into app.bundle.js, shipped beside the
#: page and linked from its licence section. OpenLayers is BSD-2-Clause and geotiff.js
#: MIT, and both licences ask for their notice to travel with every copy of the code —
#: a minified bundle included. The build drops comments (`--legal-comments=none`,
#: which keeps the bundle small), and OpenLayers keeps its notice in LICENSE.md rather
#: than in a source comment anyway, so `linked` legal comments would miss it. Hence a
#: file gathered from each package's own licence file.
NOTICES = "THIRD-PARTY-NOTICES.txt"
_LICENCE_FILE = re.compile(r"(?i)^(licen[cs]e|copying|notice)(\.(md|txt))?$")
#: The full text of a licence, by its SPDX name (the short standard name in package.json),
#: for a package that declares it and ships no copy. Apache-2.0 asks whoever passes the
#: code on to include the licence, and lerc's package has none (issue #41). Only for a
#: licence whose text is the same for everybody: MIT and BSD name the author in it. A list,
#: and not a file name made from what the package says: a package is somebody else's text.
LICENCE_TEXTS = {"Apache-2.0": ROOT / "scripts" / "licences" / "Apache-2.0.txt"}


def runtime_packages(lock: Path = VIEWER / "package-lock.json") -> list[str]:
    """Every package the bundle can contain: the lockfile's packages not marked dev.

    A superset of what esbuild keeps after tree-shaking — the safe direction for a
    notices file, where a missing notice is the breach and a spare one costs nothing.

    Each is given by where it is installed, relative to node_modules/: `ol`, or
    `geotiff/node_modules/pako` for a copy npm nested because two dependants need
    different versions. Reduced to the bare name, a nested copy would be read from
    the top-level directory instead, which is missing or holds another version.
    """
    packages = json.loads(Path(lock).read_text())["packages"]
    prefix = "node_modules/"
    return sorted(p[len(prefix):] for p, meta in packages.items()
                  if p.startswith(prefix) and not meta.get("dev"))


def third_party_notices(modules: Path = VIEWER / "node_modules",
                        lock: Path = VIEWER / "package-lock.json") -> str:
    """The text of THIRD-PARTY-NOTICES.txt: per package, its name, version, declared
    licence and the full text of its licence file. A package that ships no licence
    file (lerc, today) gets the text of the licence it declares, from LICENCE_TEXTS.
    One whose licence is not there stops the publication: its text has to be found."""
    modules = Path(modules)
    if not modules.exists():
        # Refuse rather than ship the site without the notices its code requires.
        raise SystemExit(f"  refusing to assemble dist/: {modules} is missing, so the "
                         f"third-party notices cannot be written — run `npm install` in viewer/")
    out = ["Third-party software in the SensiSat map (app.bundle.js)",
           "=" * 56, "",
           "The map's JavaScript bundles the open-source packages below. Each is listed",
           "with its version, its declared licence and that licence's full text, as",
           "shipped in the package or, where it ships none, as published by the licence's",
           "author. Written by scripts/publish.py.", ""]
    for path in runtime_packages(lock):
        root = modules / path
        name = path.split("node_modules/")[-1]
        meta = json.loads((root / "package.json").read_text())
        files = sorted(p for p in root.iterdir() if p.is_file() and _LICENCE_FILE.match(p.name))
        out += ["-" * 78, f"{name} {meta.get('version', '')} — {meta.get('license', 'licence not declared')}"]
        if path != name:
            out += [f"(a second copy, installed at node_modules/{path})"]
        if not files:
            repo = meta.get("repository")
            repo = repo.get("url") if isinstance(repo, dict) else repo
            declared = meta.get("license")
            text = LICENCE_TEXTS.get(declared) if isinstance(declared, str) else None
            if text is None:
                raise SystemExit(f"  refusing to assemble dist/: the package {path} ships no licence file, and we "
                                 f"have no text for the licence it declares, {declared!r}. Find the text that "
                                 f"licence asks us to include, and add it to LICENCE_TEXTS in scripts/publish.py.")
            out += ["(the package ships no licence file; the text of its declared licence follows"
                    + (f"; source: {repo}" if repo else "") + ")", "", text.read_text().strip("\n")]
        for f in files:
            out += ["", f.read_text(errors="replace").strip()]
        out.append("")
    return "\n".join(out) + "\n"


def copy_site() -> None:
    """dist/ with the pages alone. `copy_tree` adds the data."""
    # Written before dist/ is wiped: it refuses when node_modules is missing, and a
    # refusal must leave the previous dist/ whole rather than half-assembled.
    notices = third_party_notices()
    if DIST.exists():
        shutil.rmtree(DIST)
    SITE.mkdir(parents=True)

    for name in viewer_files():
        src = VIEWER / name
        if not src.exists():
            raise FileNotFoundError(f"{src} is missing — run `npm run build` in viewer/")
        (SITE / name).parent.mkdir(exist_ok=True)       # es/
        shutil.copy2(src, SITE / name)
    (SITE / NOTICES).write_text(notices)


def copy_tree() -> None:
    copy_site()
    shutil.copytree(PROCESSED, DATA, ignore=_not_published)


def keep_version(data_dir: Path) -> Path:
    """Put a copy of the small files in `versions/<name>/`, where the next release leaves them.

    A citation has to lead to the numbers it was made from. The map files stay online by
    themselves, because one that changes gets a new name. The index, the catalogue and the
    statistics do not: each release replaces them. So the copy holds those, and its links lead
    to the map files where they are. Once online it never changes (`upload_r2.py`).
    """
    data_dir = Path(data_dir)
    kept = data_dir / "versions" / json.loads((data_dir / "index.json").read_text())["version"]
    for file in sorted(data_dir.rglob("*.json")):
        where = file.relative_to(data_dir)
        if where.parts[0] not in {"catalog.json", "index.json", "statistics", *LAYERS}:
            continue                                    # the judged squares of M3: no version of the data
        copy = kept / where
        copy.parent.mkdir(parents=True, exist_ok=True)
        if where.parts[0] == "statistics":
            shutil.copy2(file, copy)                    # byte for byte: version.json has their digests
            continue
        content = json.loads(file.read_text())

        def from_the_copy(href: str, old=file.parent, new=copy.parent) -> str:
            return posixpath.relpath((old / href).resolve().as_posix(), new.resolve().as_posix())

        if where.name == "index.json":
            for layer in content["layers"].values():
                layer["asset"] = from_the_copy(layer["asset"])
            copy.write_text(index_json(content))
        else:                                           # links between the copied files stay right
            for asset in content.get("assets", {}).values():
                asset["href"] = from_the_copy(asset["href"])
            copy.write_text(json.dumps(content, indent=2))
    return kept


def not_online() -> str | None:
    """Why the pages of this checkout cannot go online by themselves, or None if they can.

    A page reads the copy of its own version of the data (`DATA_VERSION` in viewer/app.js), so
    that copy has to be there first. Its `version.json` holds the digests of the maps and the
    statistics, and `upload_r2.py` sends it after the rest of the folder: if the one online is
    ours, everything that these pages show is online, and is what they were written about.

    Then the index: this code can put something in it that the copy online does not have, and
    the map would look for it there in vain.
    """
    from upload_r2 import numbers_of, online_text
    folder = f"versions/{data_version.name(PROCESSED)}"
    key = f"{folder}/{data_version.RECORD}"
    try:
        online, index = online_text(key), online_text(f"{folder}/index.json")
    except OSError as why:                              # refused, or no connection
        return f"the data server did not say whether it has {key} ({why})"
    if online is None:
        return (f"the data version {data_version.name(PROCESSED)} is not online, and the pages read it there. "
                "Upload it first, from the computer that built it: docs/viewer.md, section 7")
    if json.loads(online) != data_version.read(PROCESSED):
        return f"{key} is online with other data than this checkout has under that name"
    here, there = (numbers_of(text) for text in (index_json(runtime_index(built=False)), index or '{"layers": {}}'))
    for layer in there["layers"].values():
        layer.pop("bytes", None)                        # not known here
        layer["asset"] = layer["asset"].removeprefix("../../")      # the copy is two folders down
    if here != there:
        return (f"{folder}/index.json, which the map reads, is not the one that this code makes. It stays as it is, so "
                "the data needs a new version name and an upload: docs/viewer.md, section 7")
    return None


def report() -> float:
    files = [f for f in DIST.rglob("*") if f.is_file()]
    total = sum(f.stat().st_size for f in files) / 1048576
    by_kind: dict[str, list] = {}
    for f in files:
        kind = f.suffix.lstrip(".") or "other"
        row = by_kind.setdefault(kind, [0, 0])
        row[0] += 1
        row[1] += f.stat().st_size
    print(f"\n  {len(files)} files, {total:.1f} MiB")
    for kind, (n, b) in sorted(by_kind.items(), key=lambda kv: -kv[1][1]):
        print(f"    {kind:6s} {n:4d} files  {b / 1048576:7.2f} MiB")
    largest = max(files, key=lambda f: f.stat().st_size)
    print(f"    largest: {largest.relative_to(DIST)} "
          f"({largest.stat().st_size / 1048576:.2f} MiB)")
    return total


def broken_published_links(data_dir: Path, start: str = ".") -> list[str]:
    """Every link in the PUBLISHED tree that a reader would find broken.

    Checks what a reader gets, not what was built. `assets-resolve` (in build.py)
    resolves hrefs against data/processed/, where every build intermediate exists by
    construction — so between 2026-09-24 and 2026-10-07 it passed while all 56 STAC
    items linked to per-island COGs that this script never ships. They resolved on
    the live bucket only because objects from before the migration had never been
    deleted. This runs on dist/data/ after it is assembled, and a link must not only
    resolve but stay INSIDE the published tree: `../../data/processed/x.tif` exists
    on the machine that built it and nowhere a reader can reach.

    Covers both things that link to rasters: STAC asset hrefs, and the per-layer
    asset in index.json, which is what the viewer actually fetches. `start` is the folder
    whose catalogue and index are followed: the kept copy of a version is another one.
    """
    import pystac

    data_dir = Path(data_dir).resolve()
    broken = []

    def check(where: str, target: Path) -> None:
        target = target.resolve()
        if not target.is_relative_to(data_dir):
            broken.append(f"  {where} -> {target} (outside the published tree)")
        elif not target.exists():
            broken.append(f"  {where} -> {target.relative_to(data_dir)} (not published)")

    root = data_dir / start / "catalog.json"
    if root.exists():
        for child in pystac.Catalog.from_file(str(root)).get_children():
            for item in child.get_items():
                item_dir = Path(item.get_self_href()).parent
                for key, asset in item.assets.items():
                    check(f"{item.id}.{key}", item_dir / asset.href)

    index = data_dir / start / "index.json"
    if index.exists():
        for name, layer in json.loads(index.read_text())["layers"].items():
            if layer.get("asset"):
                check(f"index.json:{name}", index.parent / layer["asset"])
    return broken


class _Page(HTMLParser):
    """The addresses in a page's href, src and poster attributes, and its ids. Comments are not
    read: on a Spanish page they hold the English, whose addresses are one folder out."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.links: set[str] = set()
        self.ids: set[str] = set()
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.links |= {value for name, value in attrs if name in ("href", "src", "poster") and value}
        self.ids |= {value for name, value in attrs if name == "id" and value}


def broken_page_links(site_dir: Path) -> list[str]:
    """Every link from one published page to another file of the site, or to a place in a page,
    that is not there.

    Read from dist/site/ once it is assembled, because one target exists nowhere else:
    THIRD-PARTY-NOTICES.txt is written by `copy_tree`, and a new name for it would leave
    the pages with a link that answers 404 (issue #41). The map's own sentences have
    links too, in the bundle, and a browser reads those from the page the map is on.

    Names are compared letter by letter with the list of files. The disk of a Mac would say
    that `Pictures/a.png` is there when `pictures/a.png` is; the site's host does not.

    Links to other sites are checked by scripts/verify_m4b.py, which needs the network.
    """
    site_dir = Path(site_dir)
    files = {f.relative_to(site_dir).as_posix() for f in site_dir.rglob("*") if f.is_file()}
    pages = {name: _Page((site_dir / name).read_text()) for name in sorted(files) if name.endswith(".html")}
    in_the_map = set(re.findall(r"""href=\\?["']([^"'\\]+)""", (site_dir / "app.bundle.js").read_text()))
    broken = []
    for name, page in pages.items():
        with_the_map = any(posixpath.basename(urlsplit(link).path) == "app.bundle.js" for link in page.links)
        for link in sorted(page.links | (in_the_map if with_the_map else set())):
            url = urlsplit(link)
            # The name alone, which `hostname` gives in small letters and without a port: written
            # as //sensisat.org/ or http://SensiSat.org:80/, it is still this site.
            if url.scheme not in ("", "http", "https") or (url.netloc and url.hostname != "sensisat.org"):
                continue                                    # another site, or mailto:, data:
            path = unquote(url.path)
            target = name
            if path or url.netloc:
                # From the folder of the page, as a browser does, unless it starts at the root.
                folder = "" if url.netloc or path.startswith("/") else posixpath.dirname(name)
                wanted = posixpath.normpath(posixpath.join(folder, path.lstrip("/")))
                # The host serves es/ from es/index.html, and /how-it-works from how-it-works.html.
                served = [posixpath.normpath(posixpath.join(wanted, "index.html"))]
                if path and not path.endswith("/"):
                    served = [wanted, f"{wanted}.html", *served]
                target = next((f for f in served if f in files), None)
            place = unquote(url.fragment)
            if target is None or (place and target in pages and place not in pages[target].ids):
                broken.append(f"  {name} -> {link}")
    return broken


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget-mib", type=float, default=SIZE_BUDGET_MIB)
    ap.add_argument("--pages", action="store_true",
                    help="the pages alone, for a data version that is already online; needs no map files")
    args = ap.parse_args()
    from sensisat import staging
    try:
        with staging.alone(PROCESSED):          # no build changes the folder while it is copied
            if staging.complete(PROCESSED):
                print("  the last build was interrupted while its files moved into place: moved the rest")
            return assemble(args.budget_mib, pages=args.pages)
    except BlockingIOError:
        print("  a build is running: prepare the release when it has ended")
        return 1
    except staging.Edited as why:
        print(f"  refusing to assemble dist/: {why}")
        return 3


def maps_are_right() -> bool:
    """Does each map hold what the statistics say of it?"""
    from sensisat import qa
    from sensisat.catalog import mosaic_path
    stats = json.loads((PROCESSED / "statistics" / "layers.json").read_text())
    print("Each map against its statistics:")
    gates = [qa.mosaic_statistics(mosaic_path(PROCESSED, name), name, spec.encoding, stats.get(name, {}))
             for name, spec in sorted(LAYERS.items())]
    gates.append(qa.same_places(*(mosaic_path(PROCESSED, name)
                                  for name in ("settlement-era-a", "settlement-era-b"))))
    passed, measured, _ = qa.summarise(gates)
    if passed != measured:
        # The layers by name, not --all: the others have nothing wrong.
        wrong = " ".join(f"--layer {g.layer}" for g in gates if not g.passed)
        print("\n  refusing to assemble dist/ while a map disagrees with its statistics — "
              f"rebuild it first: python scripts/build.py {wrong} --no-seam, or --all if that says that "
              "other layers are old too")
        return False
    return True


def sources_are_listed() -> bool:
    """Are the source files here the ones that the list in git names? The maps are made from what is on
    this computer, and the list tells everybody else what that was (issue #75)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import list_downloads
    print("The source files against docs/figures/data/downloads.csv:")
    rows = list_downloads.listed()
    if list_downloads.compare(rows, list_downloads.here(rows)):
        return True
    print("\n  refusing to assemble dist/ while the list names other source files than the ones here")
    return False


def assemble(budget_mib: float, pages: bool = False) -> int:
    """`pages`: dist/site/ alone. The checks that read the map files cannot run without them,
    and need not: `not_online` asks for the very files that passed them in the release of the data."""
    if not pages and not (PROCESSED / "catalog.json").exists():
        print("data/processed/ has no catalogue — build the layers first, see scripts/build.py")
        return 1

    # All the maps or none: with some of them the tests know neither whether to run nor whether to skip.
    from sensisat.catalog import mosaic_path
    maps = [name for name in LAYERS if mosaic_path(PROCESSED, name).exists()]
    if pages and 0 < len(maps) < len(LAYERS):
        print(f"  refusing to assemble dist/: data/processed/ has the maps of {len(maps)} of the {len(LAYERS)} layers "
              f"({', '.join(maps)}). --pages needs them all, or none: use a fresh clone, which has none")
        return 3

    # A stale figure only does harm once it is public, and this is the last moment
    # to stop it. Checked before anything is copied, so a failure costs nothing.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from sync_docs import run as sync_documents
    if sync_documents(check=True) != 0:
        print("\n  refusing to assemble dist/ — run `python scripts/sync_docs.py` first")
        return 3
    # Then the Spanish says what the English says. The gate below holds this check too, as
    # one failure among many; here it is first, with its own message, and says so when
    # there is no Spanish.
    from translation import check as check_translation
    if check_translation() != 0:
        print("\n  refusing to assemble dist/ while a Spanish text is not current "
              "(docs/viewer.md says how to update one)")
        return 3
    # The maps must hold what the statistics say. The rasters are not in git: a
    # merge brings new statistics and leaves the rasters as the last local build
    # made them, so a checkout that was not rebuilt would ship old maps under new
    # numbers with every check above green (issue #32: a loss map painting 92.9 km2
    # of new cover under a readout saying 1.95). Measured on the files dist/ copies.
    if not pages and not maps_are_right():
        return 3
    if not pages and not sources_are_listed():
        return 3

    if changed := data_version.problems(PROCESSED):
        print("\n  refusing to assemble dist/: the data is not the version it is named after "
              f"({data_version.name(PROCESSED)}):\n    " + "\n    ".join(changed))
        if pages:
            # Naming it here would give the name of the pages to older maps, or the pages another version.
            print("  Pages come from a checkout whose data is the version online. New data is named, "
                  "built and uploaded first, without --pages. If only the map files here are old, use a fresh clone, "
                  "which has none")
        else:
            print("  To name it: python scripts/build.py --catalog-only")
        return 3

    if pages and (why := not_online()):
        print(f"\n  refusing to assemble dist/: {why}")
        return 3

    require_node()
    if pages and not maps:
        return test_and_assemble(None, budget_mib, pages)
    # Beside the data, where a map on this computer looks for it. Before the
    # tests, because some of them read it and a rebuild deletes it. If the release is
    # refused, or stopped, what was there before comes back, and if nothing was, nothing
    # stays: the map would show the refused version as if it were the good one (issue #103).
    beside, index = PROCESSED / "index.json", runtime_index()
    before, code = beside.read_bytes() if beside.exists() else None, None
    try:
        beside.write_text(index_json(index))
        code = test_and_assemble(index, budget_mib, pages)
        return code
    finally:
        if code != 0:
            if before is None:
                beside.unlink(missing_ok=True)
            else:
                beside.write_bytes(before)


def test_and_assemble(index: dict | None, budget_mib: float, pages: bool) -> int:
    """The second half of `assemble`. `index` is None without the map files."""
    # Then every test. The figure gate is one half: every figure accounted for, no live
    # value typed by hand, every quantity word carrying its digits. The other half is the
    # arithmetic behind the figures, the map and the files it reads. GitHub runs them on
    # every pull request, but without the rasters, and never on what was not pushed.
    print("Every test, with what this machine built (about 20 seconds):")
    from sync_docs import whole_suite
    if (whole_suite() if index else whole_suite(without_maps=True)) != 0:
        print("\n  refusing to assemble dist/ while a test fails or cannot run")
        return 3
    # And the judgement the gate cannot make: a named reviewer has read the generated
    # figures against their facts, the registry against the layers, the declarations
    # against their sources — for THIS set of figures (scripts/review_figures.py).
    review = subprocess.run([sys.executable, str(ROOT / "scripts" / "review_figures.py"), "--check"])
    if review.returncode != 0:
        print("\n  refusing to assemble dist/ until the figure review is current (/verify-figures)")
        return 3
    print(f"Assembling {DIST}")
    build_bundle()
    if pages:
        copy_site()
        return finish(broken_page_links(SITE), budget_mib, pages)
    copy_tree()

    (DATA / "index.json").write_text(index_json(index))
    n_islands = sum(len(v["islands"]) for v in index["layers"].values())
    print(f"  index.json: {len(index['layers'])} layers, {n_islands} island entries, "
          f"{(DATA / 'index.json').stat().st_size / 1024:.1f} KiB "
          f"(replaces a 64-request STAC walk)")

    kept = keep_version(DATA).relative_to(DATA)
    print(f"  data version {kept.name}, with a copy of its small files in {kept}/")

    return finish(broken_published_links(DATA) + broken_published_links(DATA, str(kept)) + broken_page_links(SITE),
                  budget_mib, pages)


def finish(broken: list[str], budget_mib: float, pages: bool) -> int:
    """The last checks, on what was assembled, and what to do with it."""
    if broken:
        print(f"\n  FAIL: {len(broken)} published links point at nothing a reader can fetch:")
        print("\n".join(broken[:12]))
        print("  dist/ is assembled but must not be uploaded — fix the links first.")
        return 4

    total = report()
    if total > budget_mib:
        print(f"\n  FAIL: {total:.1f} MiB exceeds the {budget_mib:.0f} MiB budget (G6)")
        return 2
    print(f"\n  within the {budget_mib:.0f} MiB budget (G6)")
    if pages:
        print("\nThe pages alone: the data they read is online already, and is not in dist/.")
        print("GitHub puts them live after each merge into main. By hand, only if it cannot:")
        print("  npx wrangler deploy")
    else:
        print("\nUpload the data, then merge its pull request: GitHub puts the pages live (docs/viewer.md, section 7).")
        print("This sends only the files that changed. Do not skip it because no map did: the catalogue")
        print("(collection.json, the items) and the statistics are published there too.")
        print("  python scripts/upload_r2.py --allow-index")
        print("Delete nothing from R2 for a release: pages already open, and copies of index.json")
        print("in browsers, still ask for the old files (scripts/prune_r2.py, KEPT).")
    print("After the release, try the site in a browser: cd viewer && npm run check:site -- https://sensisat.org --files ../dist/site")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
