"""The STAC catalogue: a machine-readable table of contents for the published layers.

STAC — SpatioTemporal Asset Catalog — is a convention for describing geospatial
files with JSON, so that a program can ask "what do you have for Tenerife in 1995,
and where is the file?" without a database or a server. For SensiSat it does three
jobs:

1. It is what the viewer reads on startup to know which layers and years exist,
   instead of having the answer hard-coded in the frontend.
2. It carries the caveats *with* the data. Every number M0 produced came with a
   condition attached — this epoch is interpolated, this product cannot show loss,
   this mask came from a survey in a different year — and a catalogue entry is the
   only place those survive being handed to someone else.
3. It makes the layers usable by other people's tools (QGIS, stackstac, pystac-client)
   without them reading our code.

**Extensions used.** `projection` (which grid the file is on), `raster` (what each
band's values mean and in what units), `classification` (what the class codes are,
for provenance and change), `version` (the name of the data, `data_version.py`), and the
`processing` fields for lineage.
The last is a community extension that pystac does not implement, so its fields
are written directly with its schema declared in `stac_extensions`.

Catalogue shape: one root catalogue, one collection per layer, one item per island
within it — and, since 2026-09-24, ONE archipelago-wide COG that every island's item
points at.

The items stay per-island because that is the useful unit for a catalogue: an
island's item carries its own bbox, its own statistics and its own description
(Gran Canaria's undated share is not the archipelago's). What changed is the asset
they name. The earlier split into one file per island was justified here partly as
"per-island files make the viewer fetch only what is on screen", and that reasoning
was wrong: a COG is read in slices whatever its extent, which is what a COG IS.
Measured, the same view costs the same bytes either way. The real cost of a wide
grid is the tile-offset table, which block size controls (sensisat/mosaic.py).
"""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pystac
import rasterio
from pystac.extensions.classification import Classification, ClassificationExtension
from pystac.extensions.projection import ProjectionExtension
from pystac.extensions.raster import DataType, RasterBand, RasterExtension
from pystac.extensions.version import VersionExtension
from shapely.geometry import box, mapping

from . import data_version
from . import encoding as enc
from .datasets import wsf_tracker
from .grid import NOMINAL_M
from .layers import LAYERS, crash_pct, series_last_year, temporal_end

PROCESSING_EXT = "https://stac-extensions.github.io/processing/v1.1.0/schema.json"

CATALOG_ID = "sensisat"
CATALOG_TITLE = "SensiSat — urban expansion in the Canary Islands"
CATALOG_DESCRIPTION = (
    "Built-up land in the Canary Islands from 1900 to 2026, assembled from open "
    "cadastral and satellite sources. Each layer states what it means by 'built', "
    "because the sources do not agree and none of them is wrong: measured across "
    "the archipelago, CORINE's artificial surfaces come to 469.5 km2, WSF "
    "Evolution's settlement extent 376.9, Copernicus sealed surface 341.5, "
    "GHSL's built surface 152.9 and the cadastre's building footprints, as "
    "summarised by HISDAC-ES (Uhl et al. 2023, CC BY 4.0), 100.3."
)

#: The licence of what WE publish. Every source but one is attribution-only (none is
#: non-commercial), so a derivative may carry CC BY 4.0 and may not drop attribution
#: (no CC0). The exception is OpenStreetMap: every layer is clipped to its island
#: outlines, and its ODbL asks for credit AND has a share-alike clause for derived
#: databases. A raster cut to an OSM coastline is judged not to be one (decided
#: 2026-12-22, LICENSE-DATA.md); every collection carries OSM's terms all the same.
#: Decided 2026-09-21, the OSM exception added 2026-12-01; the reasoning and the full
#: attribution block are in LICENSE-DATA.md at the repository root.
LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"

#: The island outlines every layer is clipped to (`derive.island_mask`). No LayerSpec
#: lists them as a source, because no layer's VALUES come from them — but every
#: layer's edge does, so their terms are published on every collection.
ISLAND_BOUNDARIES = "OpenStreetMap island boundaries"

#: The sources' own terms, as read at source on 2026-09-21, and the
#: citations they ask for on 2026-12-26 — published beside our
#: licence so a reuser sees what attribution they inherit. Not SPDX identifiers where
#: the source has none. A `{placeholder}` is filled from the download manifest when
#: the catalogue is written (see `access_dates`).
SOURCE_TERMS = {
    "Catastro INSPIRE Buildings": "Catastro INSPIRE licence v1.0 (2016): transformed reuse incl. commercial; "
                                  "source: Dirección General del Catastro, accessed {catastro_accessed}; "
                                  "derived from the cadastre, never presented as cadastral cartography or "
                                  "cadastral information",
    "WSF Evolution": "CC-BY-4.0 (DLR; cite Marconcini et al. 2021, doi:10.1553/giscience2021_01_s33)",
    "WSF Tracker": "CC-BY-4.0 (DLR + MindEarth; cite the WSF Tracker, doi:10.5281/zenodo.20424536, "
                   "and acknowledge MindEarth)",
    "Mapa de Cultivos": "CC-BY-4.0 (Gobierno de Canarias)",
    "Copernicus Imperviousness Density 2024": "Regulation (EU) 1159/2013: attribution, state modifications, no implied endorsement",
    "Copernicus Impervious Built-Up Change": "Regulation (EU) 1159/2013: attribution, state modifications, no implied endorsement",
    "GHS-BUILT-S R2023A": "CC-BY-4.0 (European Commission reuse notice; cite Pesaresi & Politis 2023, "
                         "doi:10.2905/9F06F36F-4B11-47EC-ABB0-4F8B7B1D72EA)",
    ISLAND_BOUNDARIES: "ODbL (© OpenStreetMap contributors): attribution required; share-alike for "
                       "derived databases. Every layer is clipped to these coastlines.",
}

#: Which downloads date each placeholder above: the folder under the repository root
#: whose files the manifest records.
ACCESS_DATE_SOURCES = {"catastro_accessed": "data/raw/catastro/"}


def access_dates(manifest: Path | None = None) -> dict[str, str]:
    """{placeholder: YYYY-MM-DD} — the day each source's files were downloaded.

    The Catastro's licence requires anything made from its data to name it as the
    source AND state the date the data was accessed. That date was recorded in
    LICENSE-DATA.md but published nowhere a reuser of the catalogue would see it.
    Read from the download manifest (`sensisat.download`), so a re-fetch moves the
    date with the data instead of leaving a typed one behind. The LATEST day when
    the files span several: the data is as recent as its newest file. Without a
    manifest (a clone that never downloaded anything) the text says where to look,
    rather than inventing a date.
    """
    import json

    from .download import MANIFEST
    path = Path(manifest) if manifest else MANIFEST
    records = list(json.loads(path.read_text()).values()) if path.exists() else []
    out = {}
    for key, prefix in ACCESS_DATE_SOURCES.items():
        days = sorted(r["downloaded_at"][:10] for r in records
                      if str(r.get("path", "")).startswith(prefix) and r.get("downloaded_at"))
        out[key] = days[-1] if days else "on the date recorded in LICENSE-DATA.md"
    return out


def source_terms(sources: list[str], manifest: Path | None = None) -> dict[str, str]:
    """The terms a collection publishes: those of the sources its values come from,
    plus the island outlines that every layer is clipped to."""
    dates = access_dates(manifest)
    out = {s: SOURCE_TERMS.get(s, "see the producer").format(**dates) for s in sources}
    out[ISLAND_BOUNDARIES] = SOURCE_TERMS[ISLAND_BOUNDARIES]
    return out

# What the class codes in each band mean, published so a reader never has to guess.
def _class_name(label: str) -> str:
    """A schema-safe identifier for a class.

    The classification extension constrains `name` to an identifier, so the
    human-readable label cannot be reused verbatim: "pre-2016, undated" contains a
    comma and fails validation. The label survives in `description`, which is where
    a reader should be looking anyway.
    """
    safe = re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").lower()
    return safe or "unnamed"


PROVENANCE_CLASSES = [
    Classification.create(value=code, description=label, name=_class_name(label))
    for code, label in enc.PROVENANCE.items()
]

#: The codes that are not years in a year layer of ONE band. The building layer has no
#: provenance band (`layers._buildings_dated`), so listing that band's classes for it would
#: tell a reader that 1, which is the year 1900, means "dated by the source".
YEAR_BAND_CLASSES = [
    Classification.create(value=code, description=label, name=_class_name(label))
    for code, label in ((enc.NOT_BUILT, "no building drawn"),
                        (enc.UNDATED, "a registered outline without a year"))
]

UNITS = {
    "year first built": "year (uint8, year-1899; 255 = built, year unknown)",
    "epoch first built": f"epoch index (1 = 2016-07, {wsf_tracker.N_EPOCHS} = {wsf_tracker.LAST_LABEL})",
    "binary": "1 = present",
    "percent": "%",
    "amount": "m2 per cell",
    "classes": "class code",
}


#: The one file per layer that every island's item points at. Items keep their own
#: bbox, geometry and description — what changes is that they name a slice of a
#: shared raster rather than a file of their own. A reader asking "what covers Gran
#: Canaria" still gets Gran Canaria's item, its extent and its statistics; fetching
#: the asset gets the archipelago, and the item's bbox says which part is that
#: island's. The viewer needs one file because OpenLayers cannot composite several
#: GeoTIFF sources into one layer, and nothing is lost: a COG is read in slices
#: whatever its extent. `LayerSpec.mosaic_name` says what the file is called.
def mosaic_file(layer: str) -> str:
    """The file name of a layer's published raster, `archipelago-2026-12.tif` for one that last changed then."""
    return f"{LAYERS[layer].mosaic_name}.tif"


def is_build_intermediate(name: str, layer: str) -> bool:
    """Is this file, in the folder of this layer, built but not published?

    The per-island COGs are still produced, still gated and still what the
    statistics are computed from — but every STAC item names the archipelago mosaic
    and the viewer reads that one file, so shipping them too would publish the same
    pixels twice and put `dist/` over its size budget.

    One definition, because two would drift: `publish.py` uses it to decide what to
    copy and `published_sizes()` uses it to decide what to count, and a figure
    describing "what a host would serve" must be measured over exactly what is
    served. A raster left from before a layer's file was renamed is an intermediate
    too: whatever is in the folder, one raster per layer ships.
    """
    published = layer in LAYERS and name == mosaic_file(layer)
    return name.endswith(".tif") and not published


#: Names a machine leaves behind in a folder, which no build writes. A list rather than
#: "every hidden name", see `is_local_clutter`.
LOCAL_CLUTTER = (
    ".DS_Store",            # macOS Finder's folder settings
    "._*",                  # macOS's companion files, on disks that are not APFS or HFS+
    "Thumbs.db",            # Windows Explorer's thumbnail cache
    "*.swp", "*.swo",       # vim's swap files, kept while a file is open
    "*~",                   # editor backups: layers.json~
    "#*#",                  # Emacs autosaves: #layers.json#
    ".ipynb_checkpoints",   # Jupyter's checkpoint folder (Jupyter is in the dev extra)
)


def is_local_clutter(name: str) -> bool:
    """Is this a file or folder a machine leaves behind, which no build wrote?

    Never published and never counted: `publish.py` leaves these out of dist/ and
    `published_sizes()` out of the published total, through this one rule, so a
    stray `.DS_Store` can neither ship nor move a committed figure.

    An explicit list, not "every name starting with a dot": a Zarr v2 store keeps its
    metadata in `.zarray`, `.zattrs` and `.zgroup`, and a dot rule would publish such
    a store without them, and count it without them, consistently and in silence.
    """
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in LOCAL_CLUTTER)


#: The tracked record of what the published files weigh, in data/processed/statistics/
#: beside layers.json. `build.py` writes it; `facts.size_*` read it.
SIZES = "sizes.json"
#: The viewer's runtime index, which `publish.py` writes into data/processed/.
RUNTIME_INDEX = "index.json"


def published_sizes(processed: Path, index_bytes: int) -> dict:
    """What the published files weigh, in bytes: the content of statistics/sizes.json.

    The rasters are not in git, so the documents' size figures cannot be measured
    where only the tracked files exist (a fresh clone, CI). The build measures them
    here, once, and records them beside the statistics, which are tracked.

    - `mosaic_bytes`: per layer, its archipelago COG, the one file the viewer reads.
    - `published_bytes`: every file `publish.py` copies into dist/data/, which is
      every file under `processed` that is neither a build intermediate nor local
      clutter (`is_local_clutter`), measured as it will be served. Two files are
      counted differently from what is on disk:
      - `index.json` counts as `index_bytes`, the size `publish.py` will write. The
        copy on disk is stale or gone, because `build.py` deletes it as soon as the
        statistics change (CLAUDE.md #20), and measuring the disk once published a
        total short by the whole index (docs/pipeline.md, "Two ways a partial build
        leaves the published folder inconsistent").
      - this record itself is left out, although it ships: its size depends on the
        numbers it holds, and it is under a kilobyte. Counting it would move the
        attested published size in its third decimal (see `facts.size_published`).

    The copy that `publish.keep_version` makes for old citations is not counted: this is
    what one version of the data weighs.
    """
    processed = Path(processed)

    def wanted(path: Path) -> bool:
        return not any(is_local_clutter(part) for part in path.relative_to(processed).parts)

    mosaics = {name: p.stat().st_size for name in sorted(LAYERS) if (p := mosaic_path(processed, name)).exists()}
    counted_apart = {processed / RUNTIME_INDEX, processed / "statistics" / SIZES}
    on_disk = sum(f.stat().st_size for f in processed.rglob("*")
                  if f.is_file() and wanted(f) and f not in counted_apart and not is_build_intermediate(f.name, f.parent.name))
    return {"mosaic_bytes": mosaics, "published_bytes": on_disk + index_bytes}


def mosaic_path(base_dir: Path, layer: str) -> Path:
    """The published raster for a layer: ONE file covering all eight islands.

    Every item's data asset names this, never the per-island COG the item's
    statistics were computed from. Those are build intermediates
    (`is_build_intermediate`), `publish.py` does not ship them, and an item linking
    to one publishes a href that resolves in the source tree and 404s in the
    published one — which is what happened between 2026-09-24 and 2026-10-07, and
    survived only because the pre-migration objects were never deleted from R2.
    """
    return Path(base_dir) / layer / mosaic_file(layer)


def _slug(island: str) -> str:
    return island.lower().replace(" ", "-")


def _fill(template: str, **values) -> str:
    """Fill a layer description's {placeholders} — and refuse to publish one unfilled.

    Why descriptions are templates. `LayerSpec.description` is read from the module
    already imported when the build started, so any figure written INTO layers.py
    lags the build that produced it by one run, forever. That is exactly the drift
    M4c exists to remove. So the description holds a placeholder, and the number is
    put in here, at write time, from the very statistics this run just computed.

    A `{name}` that nothing fills is a bug, and publishing it literally is worse than
    failing: 56 STAC items would each carry the text "{undated_pct}" to a reader.
    """
    try:
        return template.format(**values)
    except (KeyError, IndexError) as exc:
        raise ValueError(f"description for {template[:40]!r}… has an unfilled placeholder: {exc}") from exc


def _share(props: dict, part: str, whole: str = "footprint_km2") -> float | None:
    """100 * props[part] / props[whole], or None when either is absent."""
    if props.get(part) is None or not props.get(whole):
        return None
    return 100 * props[part] / props[whole]


def _layer_islands(spec, fallback: dict[str, dict], stats: dict | None) -> dict[str, dict]:
    """{island: properties} for the WHOLE layer when this run's statistics are at hand.

    An item states its layer's time span, not its island's: La Graciosa's series
    stops at 2023 because nothing newer was registered there, while the register
    itself was read in 2026. `fallback` serves a caller with no statistics dict.
    """
    if stats and spec.name in stats:
        return {island: entry.get("properties", {}) for island, entry in stats[spec.name].items()}
    return fallback


def _description_values(spec, props: dict, stats: dict | None,
                        per_island: dict[str, dict] | None = None) -> dict:
    """Every value a layer description may reference, computed from this run.

    `per_island` is what the caller knows of the layer's islands when there is no
    statistics dict — a collection passes its items' own statistics.
    """
    out = {}
    und = _share(props, "pre-2016, undated")
    if und is not None:
        out["undated_pct"] = f"{und:.0f}"
    # From the dict passed in, which IS this run's output, not through `facts`, whose
    # cached statistics can be the previous build's.
    crash = crash_pct(stats)
    if crash is not None:
        out["crash_pct"] = f"{crash:.0f}"
    last = series_last_year(_layer_islands(spec, per_island or {"": props}, stats))
    if last is not None:
        out["last_year"] = str(last)
    return out


def _describe_grid(asset: pystac.Asset, source: Path) -> None:
    """State the asset's own shape and transform, read from the file it points at.

    On the asset and not on the item, because they are about different ground: the item
    is one island, and its file holds all eight.
    """
    with rasterio.open(source) as src:
        asset_proj = ProjectionExtension.ext(asset)
        asset_proj.shape = [src.height, src.width]
        asset_proj.transform = list(src.transform)[:6]


def item_for(spec, island: str, properties: dict, path: Path, *, base_dir: Path,
             stats: dict | None = None) -> pystac.Item:
    """One STAC item: a single layer for a single island, plus everything about it.

    Asset hrefs are set ABSOLUTE here and made relative by `save()` once every item
    knows its final location. Writing them relative to the catalogue root instead
    looks right and validates clean, but resolves to nothing: an item that lands in
    `buildings-dated/buildings-dated-tenerife/` and carries the href
    `buildings-dated/tenerife.tif` points at
    `buildings-dated/buildings-dated-tenerife/buildings-dated/tenerife.tif`. STAC
    schemas do not check that an href resolves, so validation passed for it.
    """
    # Everything geometric is read from the written file rather than from the
    # in-memory arrays, so an item can be rebuilt from disk alone. That is what
    # lets a partial build re-catalogue the layers it did NOT rebuild instead of
    # dropping them from the catalogue entirely.
    with rasterio.open(path) as src:
        # The island's own extent. This is the ITEM's bbox: a reader asking what
        # covers Gran Canaria gets Gran Canaria's bounds and Gran Canaria's
        # statistics, while the asset it fetches is the whole archipelago.
        bounds = tuple(src.bounds)
        dtypes = src.dtypes
        nodata = src.nodata
        descriptions = src.descriptions
    # proj:* describes the ASSET, so it is read from the mosaic the asset names,
    # not from the intermediate the statistics came from. If the mosaic is not
    # written yet the href still names it — `assets-resolve` is what reports that,
    # loudly, rather than this quietly cataloguing a different file.
    mosaic = mosaic_path(base_dir, spec.name)
    with rasterio.open(mosaic if mosaic.exists() else path) as src:
        epsg = src.crs.to_epsg() if src.crs else None
    item = pystac.Item(
        id=f"{spec.name}-{_slug(island)}",
        geometry=mapping(box(*bounds)),
        bbox=list(bounds),
        datetime=None,
        start_datetime=_dt(spec.start),
        end_datetime=_dt(temporal_end(spec, _layer_islands(spec, {island: properties}, stats))),
        properties={
            "title": f"{spec.title} — {island}",
            # Filled from THIS island's numbers, so Gran Canaria's item states Gran
            # Canaria's undated share rather than an archipelago figure — and from
            # this run's numbers, never a stale literal.
            "description": _fill(spec.description, **_description_values(spec, properties, stats)),
            "island": island,
            # Our own vocabulary, kept under one prefix so it is obviously not STAC.
            "sensisat:layer": spec.name,
            "sensisat:measure": spec.measure,
            "sensisat:encoding": spec.encoding,
            "sensisat:sources": spec.sources,
            "sensisat:statistics": _jsonable(properties),
            # processing extension (community): how this file came to exist.
            "processing:level": "L4",
            "processing:lineage": _lineage(spec, properties),
            "processing:software": {"sensisat": _version()},
        },
    )
    item.stac_extensions.append(PROCESSING_EXT)

    # The projection extension says an ITEM-level value applies to every asset that
    # does not override it. So only what is true of the item lives there: the CRS, and
    # the bbox, which is this island's extent and the thing the item is about. Shape and
    # transform are the archipelago file's, and are stated on the asset.
    proj = ProjectionExtension.ext(item, add_if_missing=True)
    proj.code = f"EPSG:{epsg}" if epsg else None
    proj.bbox = list(bounds)

    asset = pystac.Asset(
        href=str(mosaic.resolve()),
        media_type=pystac.MediaType.COG,
        roles=["data"],
        title=spec.title,
    )
    item.add_asset("data", asset)
    _describe_grid(asset, mosaic if mosaic.exists() else path)

    unit = UNITS.get(spec.encoding, "")
    bands = []
    for i in range(len(dtypes)):
        band = RasterBand.create(
            data_type=DataType(dtypes[i]),
            nodata=nodata,
            spatial_resolution=spec.resolution_m,
            unit=unit,
        )
        # `description` is not a constructor argument in pystac's RasterBand, but it
        # is a valid field of the raster extension, so it is set on the underlying
        # properties. It is what tells a reader that band 2 holds provenance codes
        # rather than a second set of years.
        band.properties["description"] = descriptions[i] or spec.title
        bands.append(band)
    RasterExtension.ext(asset, add_if_missing=True).bands = bands

    classes = _classes_for(spec, properties, len(bands))
    if classes:
        ClassificationExtension.ext(asset, add_if_missing=True).classes = classes
    return item


def _classes_for(spec, properties: dict, bands: int) -> list[Classification] | None:
    """Class tables for the layers whose values are codes rather than quantities."""
    if spec.encoding == "year first built":
        return PROVENANCE_CLASSES if bands > 1 else YEAR_BAND_CLASSES
    if spec.encoding == "classes":
        table = properties.get("classes", {})
        return [Classification.create(value=int(v), description=str(d), name=_class_name(str(d)))
                for v, d in table.items()]
    return None


def _lineage(spec, properties: dict) -> str:
    """A sentence a human can read saying how the file was made, with its caveats."""
    split = spec.parts or 1
    grid = (f"{spec.resolution_m} m grid" if split == 1 else
            f"{NOMINAL_M} m grid, each square cut into {split} x {split} ({spec.resolution_m} m)")
    parts = [f"Built from {', '.join(spec.sources)} on SensiSat's shared {grid}, "
             f"clipped to the island boundary."]
    for key in ("caveat", "note", "why_native", "never_do", "why_this_layer_exists"):
        if key in properties:
            parts.append(str(properties[key]))
    if properties.get("greenhouse_masked"):
        parts.append(
            f"Covered agriculture removed (crop survey "
            f"{properties.get('greenhouse_survey_year', 'n/a')}); it is published "
            f"separately as covered-agriculture, so the removal is reversible."
        )
    return " ".join(parts)


def collection_for(spec, items: list[pystac.Item],
                   stats: dict | None = None) -> pystac.Collection:
    """One collection per layer, spanning every island built for it.

    Its description is filled with the ARCHIPELAGO figure, summed from the items'
    own statistics, so collection and items are consistent by construction.
    """
    bboxes = [item.bbox for item in items]
    totals: dict[str, float] = {}
    for item in items:
        for k, v in (item.properties.get("sensisat:statistics") or {}).items():
            if isinstance(v, (int, float)):
                totals[k] = totals.get(k, 0.0) + v
    spatial = pystac.SpatialExtent([[
        min(b[0] for b in bboxes), min(b[1] for b in bboxes),
        max(b[2] for b in bboxes), max(b[3] for b in bboxes),
    ]])
    # The islands' own statistics, for a layer whose time span ends where its data
    # does (layers.temporal_end) when no statistics dict was passed in.
    own = {item.properties.get("island", item.id): item.properties.get("sensisat:statistics") or {}
           for item in items}
    temporal = pystac.TemporalExtent([[_dt(spec.start),
                                       _dt(temporal_end(spec, _layer_islands(spec, own, stats)))]])
    collection = pystac.Collection(
        id=spec.name,
        title=spec.title,
        description=_fill(spec.description, **_description_values(spec, totals, stats, own)),
        extent=pystac.Extent(spatial, temporal),
        license=LICENSE,
        extra_fields={
            "sensisat:measure": spec.measure,
            "sensisat:encoding": spec.encoding,
            "sensisat:resolution_m": spec.resolution_m,
            "sensisat:sources": spec.sources,
            "sensisat:source_terms": source_terms(spec.sources),
        },
    )
    collection.add_link(pystac.Link("license", LICENSE_URL, media_type="text/html",
                                    title="CC BY 4.0 — the licence of this collection"))
    _name_version(collection)
    for item in items:
        collection.add_item(item)
    return collection


def build_catalog(collections: list[pystac.Collection]) -> pystac.Catalog:
    catalog = pystac.Catalog(id=CATALOG_ID, title=CATALOG_TITLE, description=CATALOG_DESCRIPTION)
    _name_version(catalog)
    for collection in collections:
        catalog.add_child(collection)
    return catalog


def _name_version(described: pystac.Catalog) -> None:
    """Say which version of the data this is, for whoever cites it from the catalogue."""
    if version := data_version.name():
        VersionExtension.ext(described, add_if_missing=True).version = version


def save(catalog: pystac.Catalog, dest: Path) -> Path:
    """Write the catalogue next to the data, with relative links.

    Self-contained and relative so the whole `data/processed/` tree can be copied
    to any static host and keep working — which is the M4 deployment, in advance.

    A file that says what it already said keeps its bytes. The layer a run builds arrives
    with its properties in the order the code lists them, and a layer read back from
    layers.json has them in alphabetical order, so building one layer used to rewrite, and
    upload again, the items of whichever layer had been built the time before.
    """
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    before = {path: path.read_bytes() for path in dest.rglob("*.json")}
    catalog.normalize_hrefs(str(dest))
    catalog.make_all_asset_hrefs_relative()
    catalog.save(catalog_type=pystac.CatalogType.SELF_CONTAINED)
    for path, old in before.items():
        new = path.read_bytes()
        try:
            same = new != old and json.loads(new) == json.loads(old)
        except ValueError:                  # the old one was cut short: the new one stands
            continue
        if same:
            path.write_bytes(old)
    return dest / "catalog.json"


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("sensisat")
    except Exception:
        return "0.1.0"


def _jsonable(obj):
    """Numpy scalars and dict keys that json.dump would refuse."""
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, "item") and getattr(obj, "shape", None) == ():
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    return obj


def load(dest: Path) -> pystac.Catalog:
    return pystac.Catalog.from_file(str(Path(dest) / "catalog.json"))


def summary(dest: Path) -> str:
    """What the catalogue contains, for the build log."""
    catalog = load(dest)
    lines = []
    for collection in catalog.get_children():
        items = list(collection.get_items())
        lines.append(f"  {collection.id:22s} {len(items):2d} islands  {collection.extra_fields.get('sensisat:measure','')}")
    return "\n".join(lines)
