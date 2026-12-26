"""The seven layers SensiSat publishes, and how each one is made.

One module so the whole output of the project can be read in one sitting. Each
entry declares what it measures, at what resolution, in what encoding, and from
which sources — and then builds itself from the adapters in `datasets/` and the
operations in `derive.py`. `scripts/build.py` is only a command line over this.

    buildings-dated       cadastre            5 m   year built/rebuilt
    settlement-era-a      WSF Evolution      10 m   year first built    + provenance
    settlement-era-b      WSF Tracker        10 m   epoch first built
    covered-agriculture   Mapa de Cultivos   10 m   binary
    density-current       Copernicus IMD     10 m   % sealed
    density-trend         GHSL               ~92 m  m2 built per cell, 10 epochs
    loss-events           Copernicus IBUC    20 m   change classes,     2 periods

The first two rows carry the same `encoding` key but do NOT mean the same thing.
The cadastre's year is the year of a *declaration*, which a reforma integral resets;
WSF Evolution's is the epoch a satellite first saw settlement there, which no
renovation touches. Only the first is "or comprehensively rebuilt".

**Why two settlement layers rather than one merged timeline.** The 2015/2016 join
is a change of instrument, resolution and definition all at once: measured on the
two SOURCE products in September 2026, the masked 10 m Tracker baseline read 26-52 % less than WSF
Evolution's 30 m map, although nothing was demolished. (On the published layers it
does not show as a drop: era-a stands on the same Tracker footprint as era-b's
baseline and takes only its years from Evolution, so the method change appears as
era-a's undated class instead.) Publishing one
seamless raster would bake that artefact into the data and there would be no way
for a reader to tell it from a real event. So the eras stay separate, the viewer
declares the transition, and `derive.seam_record` ships the measured factors
alongside. This is decision 13, and it follows the CEOS land-product validation
practice of describing a discontinuity rather than blending across it.

**Why greenhouses come out of three layers and get one of their own.** Radar reads
plastic as structure, so in M0 WSF Tracker called 72 % of Gran Canaria's greenhouse
parcels built-up and Copernicus Imperviousness reports 43.7 % mean sealing inside
them. Leaving that in would put 17 km2 of tomatoes in the urban total on one
island alone. Taking it out without publishing it would lose real ground cover
that matters to a conservation reader. So it is subtracted and published (M1.2),
and because `covered-agriculture` ships beside the others, anyone who disagrees
with the call can add it back exactly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from rasterio.transform import Affine
from rasterio.warp import Resampling

from . import derive
from . import encoding as enc
from .config import ISLAND_BBOX, PROCESSED
from .datasets import wsf_tracker
from .grid import NOMINAL_M, PIXEL_DEG, for_island, same_grid, snap, split
from .raster import area_km2, row_areas_m2, weighted_km2


@dataclass(frozen=True)
class Built:
    """One finished layer for one island, ready to be written and catalogued.

    `resampling` is how the COG's overviews are built, and it is a display decision
    with a correctness constraint. Nearest-neighbour — the obvious choice for
    categorical data — picks one child pixel arbitrarily, so scattered 10 m
    buildings simply disappear as you zoom out and an island reads as empty until
    you are almost on top of it. Measured on a synthetic island at 0.5 % built:
    nearest keeps 0.47 % of pixels at 4x zoom-out, MODE keeps 7.67 %.

    So the categorical layers use MODE. Two properties make it the right choice
    rather than merely the visible one: nodata is 0 and GDAL excludes nodata from
    the aggregation, so "not built" cannot outvote a real value and sparse features
    survive; and mode always returns a value that was actually observed in the
    children, so unlike AVERAGE — which scores identically on visibility — it can
    never invent a year nothing was built in. At zoomed-out levels a pixel
    therefore shows a representative year for that cell, never a computed one.

    The percentage and surface layers use AVERAGE, because averaging a quantity is
    what averaging a quantity means. **And they declare no nodata** (`nodata=None`),
    because their 0 is a measurement: 0 % sealed, 0 m2 built. GDAL leaves nodata
    out of the average, so with nodata 0 every empty pixel dropped out, each
    zoomed-out pixel became the mean of only its non-empty children, and the map
    drew Gran Canaria at about twice its real sealing (2.15x: 9.60 % against
    4.46 % measured in the browser, issue #18). Exclusion is right for MODE, where
    it keeps a lone building visible, and wrong for AVERAGE, where it inflates the
    quantity being averaged. Checked before the change, on
    every island's land: GHSL has no gap at all, so its 0 always means 0 m2 built;
    IMD leaves 1,494 of 84.8 million land pixels "not measured" (0.13 km2 of
    coastline slivers, and the 2021 Tajogaite lava delta that Copernicus's
    coastline still calls sea). Those become 0 % sealed, exactly as every published
    statistic already counted them; even at 100 % sealed they could move the
    archipelago total by 0.13 km2 in about 321.
    """

    data: np.ndarray                 # (height, width) or (bands, height, width)
    transform: Affine
    crs: str
    band_descriptions: list[str]
    properties: dict = field(default_factory=dict)
    nodata: float | None = 0
    resampling: Resampling = Resampling.mode


@dataclass(frozen=True)
class LayerSpec:
    name: str
    title: str
    measure: str        # extent | surface | change
    encoding: str
    resolution_m: int
    sources: list[str]
    build: Callable[[str], Built]
    description: str = ""
    # The span of time the layer actually describes, which is what a catalogue
    # search needs — not the day we happened to build the file. `end=None` means
    # "where the layer's own data ends" (see `temporal_end`): the cadastre runs to
    # whatever the register held when it was read, and a typed date went stale —
    # it said 2020-12-31 for a layer holding 2026, so a catalogue search for
    # anything after 2020 did not find it (issue #31).
    start: str = "1975-01-01"
    end: str | None = None
    # The day the source was read, for a layer whose end is its source's own. The
    # newest year's data cannot reach past it: the cadastre copy was read in
    # September 2026, so a span ending 2026-12-31 claimed three months no data could
    # cover (CodeRabbit on #35). Declared here, not read from the download manifest,
    # so the catalogue, the page and CI agree in a clone that never downloaded
    # anything; tests/test_catalog.py pins it to the manifest wherever one exists.
    read: str | None = None
    # Bands in each file, and the width of its pixels in degrees where that is not a share
    # of the 10 m grid's. With `resolution_m` they say what a file of this layer looks like,
    # so one left on disk by an earlier version of the layer is recognised (qa.fits_layer).
    bands: int = 1
    native_pixel_deg: float | None = None
    # Block size for the archipelago mosaic. 1024 keeps the tile-offset table small
    # -- a reader fetches it IN FULL before drawing anything, and at 256 the
    # archipelago grid costs 334 KiB of header against 23 KiB at 1024. The exception
    # is a many-banded layer: tiles are pixel-interleaved, so reading one band still
    # decodes the whole tile, and density-trend's ten uint16 epochs would mean a
    # 20 MB decode to answer a question about one of them. See sensisat/mosaic.py.
    mosaic_blocksize: int = 1024
    # The published file's name, without its folder or ending. A map file that
    # changes in any way gets a NEW name, and the old one stays on the server for a while.
    # Browsers cache index.json and the start of a raster, so under one name an older map
    # can read a newer file: reproduced with the 5 m building layer, it reported four
    # times the buildings, and a map left open while the file was replaced lost them
    # (issue #86). `KEPT` in scripts/prune_r2.py says which old names must stay.
    # The name says when the file last changed. All seven did in December 2026.
    mosaic_name: str = "archipelago-2026-12"
    # The TIFF "predictor" of the mosaic: 2 stores each pixel as its difference from the
    # one before, which helps DEFLATE on smooth values and hurts it on scattered ones.
    # Measured on the building layer at 5 m, one band, 512 blocks: 14.3 MB without it
    # (1), 15.7 MB with it (2). The others keep 2, the value they were published with.
    mosaic_predictor: int = 2
    # Another layer whose island files this one is drawn from, so it must be built after it.
    drawn_from: str | None = None
    # Which way of drawing made the island files, where an older one left files that look the
    # same: same bands, same grid, other values. It is a tag in each island file, checked before
    # they are joined (qa.fits_layer), and it is not copied into the published file, whose name
    # already tells the two apart. Change it whenever the drawing changes and nothing else does.
    drawing: str | None = None
    # Can this layer commit a false positive that a negative control would catch?
    # Only for layers a classifier produced. `covered-agriculture` is a
    # rasterised official crop survey, so there is no classifier to be wrong — and
    # farming is permitted inside most protected areas, so greenhouses found there
    # are real. Testing it against a no-settlement control measured 0.333 % on La
    # Palma and read as a failure when it was the gate being misapplied.
    commission_risk: bool = True

    @property
    def pixel_deg(self) -> float:
        """How wide a pixel of this layer's files is, in degrees."""
        return self.native_pixel_deg or PIXEL_DEG * self.resolution_m / NOMINAL_M

    @property
    def parts(self) -> int | None:
        """Into how many the layer cuts each side of a shared 10 m pixel: 1 for a 10 m
        layer, 2 for a 5 m one, None for a layer that is not on that grid or is coarser."""
        return NOMINAL_M // self.resolution_m if NOMINAL_M % self.resolution_m == 0 else None

    @property
    def says_built_or_not(self) -> bool:
        """Each pixel claims "something stands here" or not, so a pixel on ground where
        nothing may stand is a mistake. Asked by the encoding and not by `measure`: the
        building layer claims it too, and what it measures is surface (#71)."""
        return self.encoding in {"year first built", "epoch first built", "binary"}


def series_last_year(per_island: dict[str, dict] | None) -> int | None:
    """The newest year in any island's `extent_by_year`, or None if there is none.

    `per_island` is {island: properties}, the shape `layers.json` stores under each
    layer. The LAYER's last year, not one island's: La Graciosa's series stops at
    2023 because nothing newer was registered there, not because the register was
    read earlier.
    """
    years = [int(y) for props in (per_island or {}).values()
             for y in (props or {}).get("extent_by_year", {})]
    return max(years) if years else None


def built_by(series: dict[str, float], year: int) -> float:
    """One island's cumulative km² at `year`, from its `extent_by_year` series.

    The series is a running total that stops at the island's last recorded
    construction: Fuerteventura's ends in 2025, La Graciosa's in 2023. After that
    year the total stays what it was, because the buildings are still standing.
    Before the first year it is 0. The same rule as `_sum_cumulative` in
    scripts/publish.py, which makes the archipelago series the viewer reads.

    One series cannot tell whether its layer covers `year` at all. The callers check
    that first, against `series_last_year`.
    """
    reached = [y for y in map(int, series) if y <= year]
    return series[str(max(reached))] if reached else 0.0


def crash_pct(stats: dict | None, layer: str = "buildings-dated") -> float | None:
    """Footprint added per year in 2012-2019 as a % of the 2000-2007 rate.

    `stats` has the shape of `layers.json`. The one implementation: `facts.crash_pct`
    calls it for the documents and `catalog` for a STAC description. They were two
    copies, and a fix to one left the other wrong. None when the layer is not there,
    its series ends before 2019, or nothing was added in 2000-2007.
    """
    islands = {name: entry["properties"] for name, entry in (stats or {}).get(layer, {}).items()}
    if (series_last_year(islands) or 0) < 2019:
        return None
    series = [props.get("extent_by_year", {}) for props in islands.values()]

    def added(y: int) -> float:
        return sum(built_by(s, y) - built_by(s, y - 1) for s in series)
    pre = sum(added(y) for y in range(2000, 2008)) / 8
    post = sum(added(y) for y in range(2012, 2020)) / 8
    return 100 * post / pre if pre else None


def temporal_end(spec: LayerSpec, per_island: dict[str, dict] | None) -> str:
    """Where the layer's time span ends, as an ISO date.

    `spec.end` when the layer declares one. Otherwise 31 December of the newest
    year its own statistics hold — the cadastre's case, whose end is the register's
    and so is only known once the build has read it — or the day the source was
    read (`spec.read`), if that came first. Refuses rather than guessing when there
    are no statistics to read it from.
    """
    if spec.end is not None:
        return spec.end
    last = series_last_year(per_island)
    if last is None:
        raise ValueError(f"{spec.name}: its time span ends where its data does, "
                         "and no statistics were given to read that from")
    year_end = f"{last}-12-31"
    return min(year_end, spec.read) if spec.read else year_end   # ISO dates sort as text


# ---------------------------------------------------------------------------
# 1. buildings-dated — the primary pre-2016 timeline for Spain (M1.1)
# ---------------------------------------------------------------------------
def _buildings_dated(island: str) -> Built:
    """One band: the year alone says everything a provenance band would.

    `settlement-era-a` carries a second band because its two facts come from two
    products. Here both come from one row of the register: a pixel with a year is dated
    and a pixel with 255 is not. The band was checked before it went: on every file of
    the 10 m layer it equalled that rule at every pixel (issue #86). At 5 m the file is
    23.9 MB with it and 14.0 MB as published, without it and without the predictor.
    """
    from .datasets import cadastre

    # The register gives outlines, not pixels, so this layer can be finer than the
    # satellite ones, and at 10 m it lost one building in seven (15.1 %).
    transform, shape = split(*for_island(island), LAYERS["buildings-dated"].parts)
    years, _, crs = cadastre.year_first_built(island, transform=transform, shape=shape)
    land = derive.island_mask(island, transform, shape, crs)
    years = np.where(land, years, enc.NOT_BUILT).astype(enc.DTYPE)

    provenance = np.zeros(shape, "uint8")
    provenance[(years > 0) & (years != enc.UNDATED)] = enc.P_DATED
    provenance[years == enc.UNDATED] = enc.P_UNDATED

    codes = cadastre.codes_for(island)
    return Built(
        data=years,
        transform=transform, crs=crs,
        band_descriptions=["year built or comprehensively rebuilt "
                           "(uint8, year-1899; 255 = undated)"],
        properties={
            "municipalities": len(codes),
            "footprint_km2": round(area_km2(years > 0, transform), 3),
            "undated_km2": round(area_km2(years == enc.UNDATED, transform), 4),
            "extent_by_year": extent_by_year(years, transform),
            **derive.provenance_summary(provenance, transform),
        },
    )



def extent_by_year(years: np.ndarray, transform) -> dict[int, float]:
    """Cumulative built extent at each year the layer can express, in km2.

    The viewer's slider is a GPU threshold over a year-first-built raster, so the
    MAP already answers "what was built by year Y". The readout did not: it showed
    the layer's whole-island total whatever the slider said, which reads as a bug
    next to a map that visibly changes. This is the number the readout needs.

    Undated pixels are excluded. They are built, but no year can place them, and
    folding them into every year would overstate the early ones. The undated area
    is reported separately, and the viewer already hides that class in the change
    view for the same reason.
    """
    dated = (years > 0) & (years != enc.UNDATED)
    if not dated.any():
        return {}
    # Count each value row by row, because every pixel of a row has the same area. One
    # pass, and no array the size of the island in floating point: Tenerife at 5 m is
    # 312 million pixels, which one pass per year would turn into 2.5 GB each time.
    counts = np.stack([np.bincount(row, minlength=256) for row in years])
    added = (counts * row_areas_m2(years.shape, transform)).sum(axis=0) / 1e6
    lo, hi = int(years[dated].min()), int(years[dated].max())
    out, total = {}, 0.0
    for value in range(lo, hi + 1):
        total += float(added[value])
        out[value + enc.YEAR_OFFSET] = round(total, 3)
    return out


def extent_by_epoch(epochs: np.ndarray, transform, n: int) -> dict[int, float]:
    """The same thing for the epoch-coded era-b layer."""
    built = epochs > 0
    if not built.any():
        return {}
    cell = row_areas_m2(epochs.shape, transform)
    out, total = {}, 0.0
    for e in range(1, n + 1):
        total += float(((epochs == e) * cell).sum() / 1e6)
        out[e] = round(total, 3)
    return out

# ---------------------------------------------------------------------------
# 2. settlement-era-a — the global fallback timeline, draped to 10 m
# ---------------------------------------------------------------------------
def _settlement_era_a(island: str) -> Built:
    from .datasets import wsf

    transform, shape = for_island(island)
    footprint, facts = first_map(island)
    evo = wsf.evolution_on_grid(transform, shape)
    evo = np.where(evo > 2015, 0, evo)          # 2015 is Evolution's last year

    # Both are on the published grid, so the drape moves nothing: it only pairs them.
    years, provenance = derive.drape(evo, transform, "EPSG:4326", footprint, transform, "EPSG:4326")
    return Built(
        data=np.stack([years, provenance]),
        transform=transform, crs="EPSG:4326",
        band_descriptions=["year first built (uint8, year-1899; 255 = undated)", "provenance"],
        properties={
            "footprint_source": "WSF Tracker epoch 1 (built by 2016-07), greenhouse-masked",
            "date_source": "WSF Evolution 1985-2015 (30 m)",
            **facts,                                    # one the file does not give is unknown, and absent
            "footprint_km2": round(area_km2(years > 0, transform), 3),
            "extent_by_year": extent_by_year(years, transform),
            **derive.provenance_summary(provenance, transform),
        },
    )


#: Facts about one island's file that another layer, or a person who opens it, needs from the
#: file itself: the property's name, and what kind of value it is.
FILE_FACTS = {"greenhouse_survey_year": int, "source_release": str}


def file_labels(layer: str, island: str, properties: dict) -> dict[str, str]:
    """The labels written inside one island's file. `mosaic.labels_of` makes the published
    file's from them."""
    from .mosaic import DRAWING_TAG, ISLAND_TAG

    spec = LAYERS[layer]
    return {"sensisat_layer": layer, ISLAND_TAG: island,
            "sensisat_measure": spec.measure, "sensisat_encoding": spec.encoding,
            **{f"sensisat_{key}": str(properties[key]) for key in FILE_FACTS if key in properties},
            **({DRAWING_TAG: spec.drawing} if spec.drawing else {})}


def first_map(island: str) -> tuple[np.ndarray, dict]:
    """The places of `settlement-era-a`: what WSF Tracker's first map (July 2016) calls built,
    without the greenhouses and clipped to the island.

    Read from the island's file of `settlement-era-b`, where they are code 1, and not from
    WSF Tracker, because the two layers must stand on the same places. `qa.same_places` checks
    the two published files against each other.

    With them comes what that file says about itself (`FILE_FACTS`): the release its places come
    from, and the year of the crop map that took the greenhouses out. Asking the crop maps again
    would name the newest survey on disk, which may not be the one that was used.
    """
    import rasterio

    from .catalog import _slug

    path = PROCESSED / "settlement-era-b" / f"{_slug(island)}.tif"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing, and settlement-era-a takes its places from it: "
                                "build settlement-era-b first")
    with rasterio.open(path) as src:
        if not same_grid((src.transform, src.shape), for_island(island)):
            raise ValueError(f"{path} is not on the island's published grid")
        tags = src.tags()
        facts = {key: kind(tags[f"sensisat_{key}"]) for key, kind in FILE_FACTS.items() if f"sensisat_{key}" in tags}
        return src.read(1) == 1, facts


# ---------------------------------------------------------------------------
# 3. settlement-era-b — 2016 to today
# ---------------------------------------------------------------------------
def _settlement_era_b(island: str) -> Built:
    from .datasets import crops

    transform, shape = for_island(island)
    trk, _, _ = wsf_tracker.load(ISLAND_BBOX[island])
    gh, _, _ = crops.greenhouse_mask(island, transform=transform, shape=shape)
    land = derive.island_mask(island, transform, shape, "EPSG:4326")

    last = wsf_tracker.N_EPOCHS
    epochs = np.where(land & ~gh.astype(bool), trk, 0).astype("uint8")
    return Built(
        data=epochs, transform=transform, crs="EPSG:4326",
        band_descriptions=[f"epoch first built (1 = 2016-07 ... {last} = {wsf_tracker.LAST_LABEL}; 0 = not built)"],
        properties={
            "epochs": last,
            "epoch_labels": {i: wsf_tracker.epoch_to_label(i) for i in range(1, last + 1)},
            "source_release": wsf_tracker.RELEASE,
            "greenhouse_masked": True,
            "greenhouse_survey_year": crops.survey_year(island),
            "greenhouse_removed_km2": round(
                area_km2((trk > 0) & gh.astype(bool) & land, transform), 3),
            "footprint_km2": round(area_km2(epochs > 0, transform), 3),
            "baseline_km2": round(area_km2(epochs == 1, transform), 3),
            "extent_by_epoch": extent_by_epoch(epochs, transform, last),
        },
    )


# ---------------------------------------------------------------------------
# 4. covered-agriculture — the greenhouses, as their own subject (M1.2)
# ---------------------------------------------------------------------------
def _covered_agriculture(island: str) -> Built:
    from .datasets import crops

    transform, shape = for_island(island)
    gh, _, _ = crops.greenhouse_mask(island, transform=transform, shape=shape)
    land = derive.island_mask(island, transform, shape, "EPSG:4326")
    gh = (gh.astype(bool) & land).astype("uint8")
    return Built(
        data=gh, transform=transform, crs="EPSG:4326",
        band_descriptions=["covered agriculture (1 = greenhouse parcel)"],
        properties={
            "survey_year": crops.survey_year(island),
            "area_km2": round(area_km2(gh > 0, transform), 3),
            "caveat": "a single-date parcel survey, applied to footprints of other years",
        },
    )


# ---------------------------------------------------------------------------
# 5. density-current — how sealed the ground is now (M1.3)
# ---------------------------------------------------------------------------
def _density_current(island: str) -> Built:
    from .datasets import copernicus as cop
    from .datasets import crops

    transform, shape = for_island(island)
    imd, _, _ = cop.on_grid("imd_2024", island, transform=transform, shape=shape)
    conf, _, _ = cop.on_grid("imdcl_2024", island, transform=transform, shape=shape,
                             resampling=Resampling.nearest)
    land = derive.island_mask(island, transform, shape, "EPSG:4326")
    gh, _, _ = crops.greenhouse_mask(island, transform=transform, shape=shape)

    sealed = np.where(imd > 100, 0, imd)        # 255 means "not measured", not "very sealed"
    # Bilinear resampling (each 10 m pixel takes a distance-weighted blend of the
    # four nearest source pixels) leaves fractional percentages such as 37.9. The
    # layer stores whole percentages, so each is ROUNDED to the nearest one. A bare
    # astype("uint8") truncates instead: 37.9 became 37, every pixel lost half a
    # percent (0.5 %) on average, every 0.x % became 0, and the published sealed surface
    # came out about 1 % low (issue #33).
    sealed_all = np.rint(np.where(land, sealed, 0)).astype("uint8")
    sealed_urban = np.rint(np.where(land & ~gh.astype(bool), sealed, 0)).astype("uint8")
    # Copernicus's own confidence in each value, for the two statistics below only. It was
    # published as a raster per island until 2026-12-25: docs/pipeline.md, "Size", says why
    # not any more and how to make one again. Nearest-neighbour keeps its whole numbers.
    conf = np.where(land & (conf <= 100), conf, 0).astype("uint8")

    return Built(
        data=sealed_urban,
        transform=transform, crs="EPSG:4326",
        band_descriptions=["% of pixel sealed, 2024 (greenhouses removed)"],
        # The sealed areas are measured on the rounded layer, the bytes a reader
        # downloads, and not on the unrounded blend. The two differ by 0.009 km2 in
        # about 321 for the archipelago (rounding, unlike truncation, errs both
        # ways and cancels). Measured on the layer, the island figures, the zone
        # statistics, the viewer's pixel count and a reader's own sum over the file
        # all give one number; measured on the blend, the viewer's readout (the sum
        # of these properties) would print 320.96 beside the page's 320.95.
        properties={
            "sealed_km2": round(weighted_km2(sealed_urban / 100.0, transform), 3),
            "sealed_km2_including_greenhouses": round(weighted_km2(sealed_all / 100.0, transform), 3),
            "mean_confidence_pct": round(float(conf[land & (conf > 0)].mean()), 1) if (land & (conf > 0)).any() else None,
            "low_confidence_share_pct": round(
                100 * float(((conf > 0) & (conf < 80) & land).sum() / max(int(land.sum()), 1)), 2),
            "greenhouse_masked": True,
            "note": "sealing = buildings + roads + paving; ~2.2x GHSL built surface",
        },
        resampling=Resampling.average,          # a percentage may be averaged
        nodata=None,                            # ...including its zeros (issue #18; see Built)
    )


# ---------------------------------------------------------------------------
# 6. density-trend — how density changed since 1975 (M1.3)
# ---------------------------------------------------------------------------
TREND_EPOCHS = [1975, 1980, 1985, 1990, 1995, 2000, 2005, 2010, 2015, 2020]


def _density_trend(island: str) -> Built:
    from .datasets import ghsl

    bbox = ISLAND_BBOX[island]
    bands, transform, crs = [], None, None
    for epoch in TREND_EPOCHS:
        arr, t, c = ghsl.load(epoch, bbox)
        transform, crs = transform or t, crs or c
        bands.append(arr.astype("uint16"))
    stack = np.stack(bands)
    land = derive.island_mask(island, transform, stack.shape[1:], crs)
    stack = np.where(land, stack, 0).astype("uint16")

    return Built(
        data=stack, transform=transform, crs=str(crs),
        band_descriptions=[f"built surface m2 per cell, {e} ({ghsl.is_observed(e)})"
                           for e in TREND_EPOCHS],
        properties={
            "epochs": TREND_EPOCHS,
            "observed": {e: ghsl.is_observed(e) for e in TREND_EPOCHS},
            "surface_km2": {e: round(float(stack[i].sum()) / 1e6, 3) for i, e in enumerate(TREND_EPOCHS)},
            "grid": "GHSL native EPSG:4326 3-arcsecond; NOT resampled to the 10 m grid",
            "why_native": (
                "the values are square metres per cell, so changing the cell size would "
                "require rescaling every value; keeping GHSL's own grid keeps the numbers "
                "exactly as JRC published them"
            ),
            "caveat": "growth-only by construction: JRC's process can never show a decrease",
        },
        resampling=Resampling.average,
        nodata=None,                            # 0 m2 built is a measurement (issue #18; see Built)
    )


# ---------------------------------------------------------------------------
# 7. loss-events — the only layer that can show something disappear
# ---------------------------------------------------------------------------
LOSS_PERIODS = [("ibuc_2018_2021", "2018-2021"), ("ibuc_2021_2024", "2021-2024")]


def _loss_events(island: str) -> Built:
    from .datasets import copernicus as cop

    # 20 m sits on the same lattice as the 10 m grid: the origin is shared and the
    # pixel is exactly double, so every coarse boundary is also a fine boundary.
    transform, shape = snap(ISLAND_BBOX[island], PIXEL_DEG * 2)
    land = derive.island_mask(island, transform, shape, "EPSG:4326")

    bands, stats = [], {}
    for product, label in LOSS_PERIODS:
        arr, _, _ = cop.on_grid(product, island, transform=transform, shape=shape)
        arr = np.where(land & (arr != 255), arr, 0).astype("uint8")
        bands.append(arr)
        stats[label] = {
            "new_cover_km2": round(area_km2(arr == cop.NEW_COVER, transform), 4),
            "loss_of_cover_km2": round(area_km2(arr == cop.LOSS_OF_COVER, transform), 4),
        }

    return Built(
        data=np.stack(bands), transform=transform, crs="EPSG:4326",
        band_descriptions=[f"built-up change {label}" for _, label in LOSS_PERIODS],
        properties={
            "classes": cop.CHANGE_CLASSES,
            "periods": [label for _, label in LOSS_PERIODS],
            "change_km2": stats,
            "why_this_layer_exists": (
                "every other source here is growth-only by construction, so none of them "
                "can show the Tajogaite eruption burying Todoque in 2021"
            ),
            "never_do": "do not subtract two status layers from different releases; use these",
        },
    )


# ---------------------------------------------------------------------------
#: The mark of the layers whose sources were read out of place until 2026-12 (issue #69).
#: The files from before have the same bands and pixels, and other values.
IN_PLACE = "each source square in its own place"

LAYERS: dict[str, LayerSpec] = {
    "buildings-dated": LayerSpec(
        "buildings-dated", "Buildings, dated by the cadastre", "surface", "year first built", 5,
        ["Catastro INSPIRE Buildings"], _buildings_dated,
        "The ground covered by the buildings of the Spanish register, carrying the year each "
        "was built OR COMPREHENSIVELY REBUILT — the Catastro resets the year on a reforma "
        "integral, so a 1970 house rebuilt in 2019 reads as 2019. "
        "1900-{last_year}; the newest years are still filling in, because the register "
        "records a building some time after it is finished. Sees dispersed rural "
        "buildings satellites miss; blind to roads, ports and anything demolished "
        "before today. A pixel is set only where a building covers its centre: the area "
        "comes out right, but a very small building may cover none, and neighbours merge, "
        "so do not count buildings.",
        start="1900-01-01", end=None, read="2026-09-19", mosaic_predictor=1,
    ),
    "settlement-era-a": LayerSpec(
        "settlement-era-a", "Settlement extent to 2015", "extent", "year first built", 10,
        ["WSF Evolution", "WSF Tracker", "Mapa de Cultivos"], _settlement_era_a,
        "Settlement clusters including roads and infrastructure, dated 1985-2015, draped "
        "from 30 m onto the 10 m footprint. The {undated_pct} % that cannot inherit a "
        "year is kept as an explicit undated class rather than given an invented one.",
        start="1985-01-01", end="2016-07-01", bands=2, drawn_from="settlement-era-b",
        drawing=f"each WSF Evolution tile in its own place, on the places of {wsf_tracker.RELEASE}",
    ),
    "settlement-era-b": LayerSpec(
        "settlement-era-b", "Settlement extent 2016 onward", "extent", "epoch first built", 10,
        ["WSF Tracker", "Mapa de Cultivos"], _settlement_era_b,
        f"Twice-yearly settlement extent from 2016-07 to {wsf_tracker.LAST_LABEL}, greenhouse-masked. "
        "Growth-only: a pixel keeps the epoch it was first seen built.",
        start="2016-07-01", end=f"{wsf_tracker.LAST_LABEL}-01", drawing=wsf_tracker.RELEASE,
    ),
    "covered-agriculture": LayerSpec(
        "covered-agriculture", "Covered agriculture (greenhouses)", "extent", "binary", 10,
        ["Mapa de Cultivos"], _covered_agriculture,
        "Greenhouse parcels, removed from the urban layers and published separately so the "
        "ground they cover is neither counted as town nor lost from view.",
        start="2021-01-01", end="2025-12-31", commission_risk=False,
    ),
    "density-current": LayerSpec(
        "density-current", "Sealed surface, 2024", "surface", "percent", 10,
        ["Copernicus Imperviousness Density 2024"], _density_current,
        "Percent of each pixel sealed by any impermeable cover — buildings, roads, car "
        "parks, paving. The broadest and finest measure in the project.",
        start="2024-01-01", end="2024-12-31", drawing=IN_PLACE,
    ),
    "density-trend": LayerSpec(
        "density-trend", "Built surface trend, 1975-2020", "surface", "amount", 92,
        ["GHS-BUILT-S R2023A"], _density_trend,
        "Square metres of built surface per cell at ten five-yearly epochs — the only "
        "source that measures density consistently across the 2015/2016 seam. "
        "Observed epochs are 1975, 1990 and 2000 (Landsat); the rest are interpolated, "
        "and that interpolation smooths real events away: GHSL puts its LARGEST "
        "increment in 2015-2020, when the cadastre records construction at {crash_pct} % "
        "of its pre-2008 rate. Sound for the long trend and for density; never use it to "
        "date recent growth (data-evaluation.md §12).",
        start="1975-01-01", end="2020-12-31",
        # Ten pixel-interleaved uint16 epochs: a 1024 tile would decode 20 MB to
        # answer a question about one epoch. The archipelago image is coarse enough
        # (~92 m) that 256 costs little header anyway.
        mosaic_blocksize=256, bands=len(TREND_EPOCHS), native_pixel_deg=1 / 1200, drawing=IN_PLACE,
    ),
    "loss-events": LayerSpec(
        "loss-events", "Built-up gained and lost", "change", "classes", 20,
        ["Copernicus Impervious Built-Up Change"], _loss_events,
        "Purpose-built change layers for 2018-2021 and 2021-2024, the only source here "
        "able to record built-up disappearing.",
        start="2018-01-01", end="2024-12-31", bands=len(LOSS_PERIODS), drawing=IN_PLACE,
    ),
}

TEN_METRE_LAYERS = [n for n, spec in LAYERS.items() if spec.resolution_m == 10]


def build_order(names) -> list[str]:
    """The layers in name order, but one drawn from another layer comes after it."""
    return sorted(names, key=lambda name: (LAYERS[name].drawn_from is not None, name))


def build(layer: str, island: str) -> Built:
    if layer not in LAYERS:
        raise ValueError(f"unknown layer {layer!r}; expected one of {sorted(LAYERS)}")
    return LAYERS[layer].build(island)
