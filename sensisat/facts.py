"""The published figures, as functions — the single source for every number in prose.

Numbers about this project live in three kinds of place: `docs/*.md`, the public
`viewer/about-the-data.html`, and layer descriptions in code. All of them are copies
of something the pipeline computed, and a rebuild makes every copy stale in silence:
nothing on disk is wrong, no QA gate applies, and the only symptom is a document
asserting last week's measurement. It has happened twice — `pipeline.md` carried
54.1 MiB for a day after the output became 60.2, and CLAUDE.md held M3's superseded
accuracy figures.

So the documents do not hold numbers. They hold a one-line call to this module,
inside an HTML comment, and `cog` writes the answer next to it (see
`scripts/sync_docs.py`). The number a reader sees is plain text; it simply was not
typed by a human.

**What belongs here.** Only LIVE figures — things derived from the current build.
Most of the ~1,300 numbers in `docs/` are historical findings ("Dynamic World
reported 308 km² on Gran Canaria", "WSF Evolution misses ~50 % of cells") that
record why a decision was taken. Those must never track the pipeline; rewriting them
would falsify the reasoning they exist to preserve.

Source of truth: `data/processed/statistics/layers.json`, committed for exactly this
reason — 83 KB, versioned, so a reader of the repo can check any figure we publish
without rebuilding 13 GB of rasters.
"""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path

from .config import PROCESSED

#: `SENSISAT_STATS` points every consumer at a different statistics file. It exists
#: for one reason: `scripts/verify_m4c.py` perturbs a COPY of layers.json and shows
#: that the page, the viewer module and the STAC template all move together — the
#: single most important property of the design, testable without a rebuild.
STATS = Path(os.environ.get("SENSISAT_STATS", PROCESSED / "statistics" / "layers.json"))
SEAM = PROCESSED / "statistics" / "seam.json"
#: What the published files weigh (`catalog.SIZES`, written by `scripts/build.py`).
SIZES = PROCESSED / "statistics" / "sizes.json"

ISLANDS = 8
#: Every layer except the sealing map, which is an order of magnitude larger and is
#: always reported on its own line.
SIX = ("buildings-dated", "settlement-era-a", "settlement-era-b",
       "covered-agriculture", "density-trend", "loss-events")


@cache
def stats() -> dict:
    if not STATS.exists():
        raise FileNotFoundError(
            f"{STATS} missing — it is in git: restore it, or build the layers (scripts/build.py)")
    return json.loads(STATS.read_text())


@cache
def seam() -> list[dict]:
    return json.loads(SEAM.read_text())


# --- areas -----------------------------------------------------------------

def area(layer: str, island: str | None = None) -> float:
    """km² of the layer's headline measure: footprint for the built layers, sealed
    surface for density-current, and so on. Archipelago total unless an island is
    named."""
    d = stats()[layer]
    return d[island]["headline_km2"] if island else sum(v["headline_km2"] for v in d.values())


def area_by(layer: str, year: int, island: str | None = None) -> float:
    """Cumulative km² built by `year` — the series the viewer's slider reads.

    A year past the end of an island's series used to count that island as 0, so
    the archipelago read 93.87 km² built by 2026 instead of 103.12 (issue #44).

    Only an island that stops before its LAYER does is carried forward: the register
    was read later and holds nothing newer there. After the layer's own last year
    nobody looked, so there is no answer, and a year there is an error. The years of
    `settlement-era-a` end in 2015 because the satellite product does, not because
    building stopped. A layer with no yearly series is an error too, not 0 km².
    """
    from .layers import built_by
    d = stats()[layer]
    last = last_year(layer)
    if last is None:
        raise ValueError(f"{layer} has no yearly series (extent_by_year)")
    if year > last:
        raise ValueError(f"{layer} ends in {last}: it cannot say what was built by {year}")
    rows = [d[island]] if island else list(d.values())
    return sum(built_by(v["properties"]["extent_by_year"], year) for v in rows)


def evidence_files() -> int:
    """How many measurements docs/figures/data/ keeps, without its own list of them."""
    from .config import FIGURES
    return sum(1 for p in (FIGURES / "data").iterdir() if p.suffix in {".csv", ".json"}) - 1


def land_share(layer: str) -> float:
    """% of the archipelago's land that the layer really covers: what a zoomed-out map,
    where a coarse pixel is coloured if anything in it is, makes look many times larger."""
    from .config import CANARIES_LAND_KM2
    return 100 * area(layer) / CANARIES_LAND_KM2


def prop_sum(layer: str, key: str, island: str | None = None) -> float:
    """Sum of one numeric per-island property — `sealed_km2_including_greenhouses`,
    `greenhouse_removed_km2` — for the figures that compare masked with unmasked."""
    d = stats()[layer]
    rows = [d[island]] if island else list(d.values())
    return sum(v["properties"].get(key, 0.0) for v in rows)


# --- sizes, which is what went stale the first time ------------------------
#
# Read from statistics/sizes.json, which the build writes (`catalog.published_sizes`)
# and git tracks. They used to be measured from the rasters here, which only a local
# build has, so a fresh clone or CI could not check any document that quotes them.

@cache
def sizes() -> dict:
    if not SIZES.exists():
        raise FileNotFoundError(
            f"{SIZES} missing: run `python scripts/build.py --catalog-only`, which writes it")
    return json.loads(SIZES.read_text())


def size_mib(layer: str) -> float:
    """What a layer costs to publish: its one archipelago COG.

    Not the sum of the per-island files it is built from. Those are still written
    and still what the statistics are measured on, but they are not served any more,
    and a size table that mixed the two would not add up — which is how this was
    noticed.
    """
    return sizes()["mosaic_bytes"][layer] / 2**20


def size_six_layers() -> float:
    return sum(size_mib(x) for x in SIX)


def size_layers() -> float:
    """The files of all the layers, without what is published beside them."""
    return sum(size_mib(x) for x in stats())


def size_published() -> float:
    """What a host would actually serve.

    Not simply everything under data/processed: since the archipelago mosaics
    arrived, that folder also holds the per-island COGs they are built from, which
    are no longer published. Counting them would overstate the published total by
    roughly the size of the whole site. `index.json` counts at the size `publish.py`
    writes, whether or not a copy is on disk; files a machine leaves behind
    (`.DS_Store`, editor backups) are neither published nor counted; and the size
    record itself ships but is not counted, because its size depends on the numbers
    it holds and counting it would move the attested figure in its third decimal.
    The definition, in code, is `catalog.published_sizes`.
    """
    return sizes()["published_bytes"] / 2**20


# --- shares, which drift faster than totals and are quoted as percentages ---

def dated_share(layer: str = "buildings-dated", island: str | None = None) -> float:
    """% of a layer's footprint carrying a year from its source — the cadastral
    footprint by default. For `settlement-era-a` it is the share of the 2016
    footprint that WSF Evolution can date, which the page's per-island table quotes
    beside the cadastre's bucket shares (the two pre-2016 sources, side by side)."""
    d = stats()[layer]
    rows = [d[island]] if island else list(d.values())
    dated = sum(v["properties"]["dated by the source"] for v in rows)
    return 100 * dated / sum(v["headline_km2"] for v in rows)


def baseline_year_share_range(but: tuple[str, ...] = ("Fuerteventura", "Lanzarote", "La Graciosa")) -> tuple[float, float]:
    """% of the dated land in `settlement-era-a` whose year is the dataset's first, 1985:
    the lowest and highest island, without those in `but`. The page names the first two,
    whose land got its year later, and its table has no row for La Graciosa."""
    shares = [100 * e[min(e)] / e[max(e)] for name, v in stats()["settlement-era-a"].items()
              if name not in but for e in [v["properties"]["extent_by_year"]]]
    return min(shares), max(shares)


def undated_share(layer: str = "settlement-era-a", island: str | None = None) -> float:
    """% of a settlement layer's footprint that no source can date.

    Published as 43 % from M0, which measured the raw WSF Tracker baseline. The
    layer we actually publish reads lower, because era-a is greenhouse-masked and
    clipped to land. Quoting the M0 figure for our own layer was wrong by six points
    — and it was wrong in three places at once (the page, the viewer's note, and
    every STAC item), which is why this function exists rather than three numbers.
    """
    d = stats()[layer]
    rows = [d[island]] if island else list(d.values())
    und = sum(v["properties"].get("pre-2016, undated", 0) for v in rows)
    return 100 * und / sum(v["headline_km2"] for v in rows)


def growth_pct(layer: str, island: str, y0: int, y1: int) -> float:
    """% growth of a layer's extent between two years, from the slider's own series.

    The viewer said "Gran Canaria grew 9 % between 1995 and 2015" — an M0 figure
    from raw 30 m WSF Evolution. Our published era-a layer, the thing the reader is
    actually looking at, gives about 5 %. Same claim, different instrument, stated
    as one number.
    """
    by = stats()[layer][island]["properties"]["extent_by_year"]
    return 100 * (by[str(y1)] / by[str(y0)] - 1)


#: The decade in which GHSL and the cadastre part ways (data-evaluation.md §12): up to
#: 2010 their growth agrees closely enough, after it GHSL grows and the register does not.
GHSL_UNRELIABLE = (2010, 2020)


def recent_growth_ghsl() -> float:
    """km² the published GHSL layer gains over `GHSL_UNRELIABLE`, all islands."""
    first, last = map(str, GHSL_UNRELIABLE)
    return sum(v["properties"]["surface_km2"][last] - v["properties"]["surface_km2"][first]
               for v in stats()["density-trend"].values())


def recent_growth_cadastre() -> float:
    """km² of building footprint the cadastre layer gains over the same years."""
    first, last = GHSL_UNRELIABLE
    return area_by("buildings-dated", last) - area_by("buildings-dated", first)


def greenhouse_flagged_share(island: str | None = None) -> float:
    """% of the greenhouse parcels that WSF Tracker calls built-up — the area the
    urban layers give up to `covered-agriculture`.

    From the published layers, not M0. The page and the viewer's note both said
    72 %, which is Gran Canaria's share in the raw product (analysis 16), and the
    viewer printed it on an archipelago-wide layer, where the share is lower.
    `greenhouse_removed_km2` is Tracker-built land inside a greenhouse parcel at any
    epoch — exactly what the mask takes out — and the parcels are the
    covered-agriculture layer itself, so numerator and denominator are one build.
    """
    return (100 * prop_sum("settlement-era-b", "greenhouse_removed_km2", island)
            / area("covered-agriculture", island))


def tracker_with_greenhouses() -> float:
    """km² of everything WSF Tracker marks on the islands: our layer, and the greenhouses we
    take out of it. Table 2 of the page gives the dataset as its producer made it.

    A sum and not a number of its own, because the text under the table says that greenhouses
    are the whole difference between the two. Typed from September's measurement, the row
    would have stayed behind when the layer moved to another release, and that sentence would
    have been false with every number in it accounted for.
    """
    return area("settlement-era-b") + prop_sum("settlement-era-b", "greenhouse_removed_km2")


def tracker_until(language: str = "en") -> str:
    """The month of WSF Tracker's newest map in the build: "July 2026"."""
    labels = _epoch_labels()
    year, month = labels[max(labels)].split("-")
    names = {"en": {"01": "January", "07": "July"}, "es": {"01": "enero de", "07": "julio de"}}
    return f"{names[language][month]} {year}"


def lost_cover(period: str = "2021-2024") -> float:
    """km² of built-up land lost on all the islands in one period, as the layer shows it."""
    return sum(v["properties"]["change_km2"][period]["loss_of_cover_km2"] for v in stats()["loss-events"].values())


def last_year(layer: str = "buildings-dated") -> int:
    """The newest year any island's series holds — where the layer's range ends.

    Read from the build, never typed. The cadastre has no fixed end: its last year
    is whatever the register held when it was read. The viewer's note said "1900 to
    2020", the STAC collection ended on 2020-12-31 and docs/pipeline.md agreed, for
    a layer whose series runs to 2026 (issue #31). The same function decides the
    STAC collection's end date (`layers.temporal_end`), so the two cannot disagree.
    """
    from .layers import series_last_year
    return series_last_year({island: v["properties"] for island, v in stats()[layer].items()})


#: How many of the cadastre's newest years are still filling in. The register
#: records a building some time after it is finished, so its last years hold fewer
#: buildings than were built. Measured on the copy read in September 2026: ground
#: added was 0.22-0.30 km² a year over 2015-2023 (0.24 on average over 2021-2024),
#: then 0.18 in 2024, 0.11 in 2025 and 0.06 in 2026 (issue #31). Two is a judgement
#: from that tail, not a published fact about the register: 2024 is already a little
#: low. 2026 is also a part year, since the copy was read in September.
CADASTRE_UNSETTLED_YEARS = 2


def cadastre_read_date() -> str:
    """The day the cadastre copy behind the layer was read (YYYY-MM-DD): why its
    newest year is a part year. Declared on the layer (`LayerSpec.read`)."""
    from .layers import LAYERS
    return LAYERS["buildings-dated"].read


def unsettled_years(layer: str = "buildings-dated") -> tuple[int, int]:
    """(first, last) of the newest years that are still filling in — see above."""
    last = last_year(layer)
    return last - CADASTRE_UNSETTLED_YEARS + 1, last


def sealed_vs_built_ratio() -> float:
    """Copernicus sealed surface over GHSL built surface, from OUR two layers.

    M0 measured 341.5 / 152.9 = 2.2 on the raw products; the layers we publish are
    greenhouse-masked and land-clipped and give about 2.1. The viewer quoted 2.2 as
    if it described the layers on screen.
    """
    return area("density-current") / area("density-trend")


def crash_pct(layer: str = "buildings-dated") -> float:
    """Cadastral footprint added per year 2012-2019 as a % of the 2000-2007 rate.

    Spain's construction collapse, read from the register's own annual series: it
    falls monotonically from 2008 to 2013 and stays flat (analysis 21). GHSL cannot
    see this event, which is the caveat the density-trend description carries.
    That description gets the figure from the same function, through the catalogue.
    """
    from .layers import crash_pct as from_statistics
    pct = from_statistics(stats(), layer)
    if pct is None:
        raise ValueError(f"{layer} has no yearly series covering 2000 to 2019")
    return pct


# --- the seam --------------------------------------------------------------

def seam_factor(island: str, which: str = "definition_factor_masked") -> float:
    return next(r[which] for r in seam() if r["island"] == island)


#: Islands whose greenhouse-masked 2016 baseline exceeds this many km2 count as
#: "main" for the seam statement. Below it La Gomera (3 km2) GAINS extent at the
#: seam, and quoting a "drop" range that silently excludes it is what the viewer did.
SEAM_MAIN_ISLAND_KM2 = 10.0


def seam_drop_range(min_km2: float = SEAM_MAIN_ISLAND_KM2) -> tuple[float, float, int]:
    """(smallest drop %, largest drop %, number of islands) at the 2015/16 seam.

    From `net_evo_to_tracker_masked` in seam.json: the ratio of the masked 10 m
    Tracker baseline to the 30 m WSF Evolution extent. A ratio of 0.60 is a 40 %
    apparent drop with nothing demolished — resolution and definition, not change.
    """
    if len(seam()) != ISLANDS:
        # A missing main island would quietly narrow the published range.
        raise ValueError(f"{SEAM} has {len(seam())} records for {ISLANDS} islands, so no seam drop can "
                         f"be stated: restore the tracked file, or run scripts/build.py --seam-only")
    rows = [r for r in seam() if r["trk_e1_nogh"] >= min_km2]
    drops = [100 * (1 - r["net_evo_to_tracker_masked"]) for r in rows]
    return min(drops), max(drops), len(rows)


def pixel_metres(lat: float) -> tuple[float, float, float]:
    """One grid pixel at `lat`, as (north-south m, east-west m, m2).

    The grid is defined in DEGREES, so a pixel is a constant number of degrees on
    both axes and a varying number of metres. North-south a degree is the same
    length everywhere; east-west it shrinks by cos(latitude) as the meridians
    converge, so a "10 m" pixel is never 100 m2 here (CLAUDE.md #2). Lives in
    facts.py rather than inline in a cog block so that the arithmetic a document
    publishes is the arithmetic a test can check.
    """
    import math

    from .config import EARTH_EQUATORIAL_M_PER_DEG, EARTH_MERIDIONAL_M_PER_DEG
    from .grid import PIXEL_DEG
    ns = PIXEL_DEG * EARTH_MERIDIONAL_M_PER_DEG
    ew = PIXEL_DEG * EARTH_EQUATORIAL_M_PER_DEG * math.cos(math.radians(lat))
    return ns, ew, ns * ew


def judged_squares(old: str, new: str, photographs: str | None = None) -> int:
    """30 m squares of the accuracy check (first reading) that the 10 m map called `old` and
    the 5 m map calls `new`; with `photographs`, only those judged so.

    Counts this small are generated because, typed by hand, each would need a registry
    entry such as "3", and that would excuse any other 3 on the page.
    """
    import csv

    from .config import FIGURES
    with (FIGURES / "data" / "m3_rescore_counts.csv").open() as fh:
        rows = [r for r in csv.DictReader(fh) if r["reading"] == "first" and (r["old"], r["new"]) == (old, new)
                and photographs in (None, r["photographs"])]
    if not rows:
        raise KeyError(f"no judged square went from {old} to {new} ({photographs or 'any answer'})")
    return sum(int(r["squares"]) for r in rows)


def resolution_m(layer: str) -> int:
    """The nominal width of a layer's pixels in metres, as the layer declares it."""
    from .layers import LAYERS
    return LAYERS[layer].resolution_m


def pixel_area_range(layer: str | None = None) -> tuple[float, float]:
    """(smallest, largest) pixel area in m2 across the archipelago's latitude span: of a
    shared 10 m pixel, or of a layer that cuts those into smaller ones.

    Smallest in the north, where the east-west side is shortest.
    """
    from .config import CANARIES_BBOX
    from .layers import LAYERS
    south, north = CANARIES_BBOX[1], CANARIES_BBOX[3]
    parts = LAYERS[layer].parts if layer else 1
    return pixel_metres(north)[2] / parts ** 2, pixel_metres(south)[2] / parts ** 2


def pixel_area_overstatement() -> tuple[float, float]:
    """How many per cent too large an area comes out if a pixel is called 100 m2.

    Returned (low, high) as a share of the TRUE area — 100/a - 1, the denominator
    that answers "overstates by". CLAUDE.md #2 quotes the other one, (100-a)/100,
    which is the same error measured against the claimed total and reads smaller.
    """
    from .grid import NOMINAL_M
    lo_area, hi_area = pixel_area_range()
    nominal = NOMINAL_M ** 2
    return (nominal / hi_area - 1) * 100, (nominal / lo_area - 1) * 100


def square_size(layer: str) -> str:
    """The nominal width of a layer's squares, as `layers.py` declares it: "10 m"."""
    from .layers import LAYERS
    return f"{LAYERS[layer].resolution_m} m"


@cache
def _zoomed_out_copies() -> dict[tuple[str, int], tuple[float, float]]:
    import csv

    from .config import FIGURES
    with (FIGURES / "data" / "zoomed_out_copies.csv").open() as f:
        return {(r["place"], int(r["times_smaller"])): (float(r["km2"]), float(r["times_the_real_area"]))
                for r in csv.DictReader(f)}


def zoomed_out(times_smaller: int, place: str = "all islands") -> tuple[float, float]:
    """(km², times the real area) that the coloured squares of a zoomed-out copy of the
    settlement layer from 2016 seem to cover. Measured by analysis 26; 1 is full detail.

    An error when the layer has changed since it was measured. The page calls this, so
    build.py and publish.py stop there (`sync_docs.run`), and so does the figure gate.
    """
    layer = "settlement-era-b"
    copies = _zoomed_out_copies()
    measured, now = copies[place, 1][0], area(layer, None if place == "all islands" else place)
    if abs(measured - now) > 0.0005 * (ISLANDS + 1):           # each island is rounded to 3 decimals
        raise ValueError(f"{layer} covers {now:.3f} km² ({place}) and docs/figures/data/zoomed_out_copies.csv "
                         f"was measured on {measured:.3f}: run scripts/analysis_26_zoomed_out_copies.py")
    return copies[place, times_smaller]


def zoomed_out_land_share(times_smaller: int) -> float:
    """The same, for all the islands, as % of their land."""
    from .config import CANARIES_LAND_KM2
    return 100 * zoomed_out(times_smaller)[0] / CANARIES_LAND_KM2


# --- what a pixel's value means, for a reader who downloads the file ----------

def pixel_meaning(layer: str, language: str = "en") -> str:
    """What the numbers inside a layer's GeoTIFF stand for, in one short paragraph.

    For "Get the data" on the public page. The codes are not measurements, but they
    are figures a reader will act on: someone who adds the wrong offset gets every
    year wrong and nothing tells them. So each comes from what defines it: the offset
    and the undated code from `encoding.py`, the pixel size from `layers.py`, the
    years, dates, bands and class names from the published statistics.
    tests/test_facts.py reads each sentence back and compares it with those
    definitions, and with the published rasters wherever they exist.

    `language="es"` is the same sentence for the Spanish page, built from the same values.
    Its words are those of docs/spanish-glossary.md.
    """
    from .layers import LAYERS

    size = LAYERS[layer].resolution_m
    if language == "es":
        from .figures import spanish_notation
        unit = "de la celda" if layer == "density-trend" else "del píxel"
        return spanish_notation(f"{_codes_es(layer)} Tamaño {unit}: unos {size} m.")
    unit = "Cell" if layer == "density-trend" else "Pixel"
    return f"{_codes(layer)} {unit} size: about {size} m."


def _codes(layer: str) -> str:
    from . import encoding as enc

    props = [entry["properties"] for entry in stats()[layer].values()]
    p = props[0]                     # the labels below are the same on every island

    if layer in ("buildings-dated", "settlement-era-a"):
        years = [int(y) for q in props for y in q["extent_by_year"]]
        first, last = min(years), max(years)
        nothing, year, undated = {
            "buildings-dated": (
                "no building drawn", "the year it was built or comprehensively rebuilt",
                "a registered outline without a year, which may not be a building"),
            "settlement-era-a": (
                "no settlement", "the year the satellite record first shows settlement there",
                f"settled by {_epoch_labels()[1]}, year unknown"),
        }[layer]
        # Only era-a's file has the second band: see `layers._buildings_dated`.
        second = "" if layer == "buildings-dated" else (
            f" A second band only says whether the year is known: {enc.P_DATED} = yes, "
            f"{enc.P_UNDATED} = no, {enc.P_NOT_BUILT} = {nothing}.")
        # Both sources fold everything older into their first year: the cadastre
        # adapter clamps to YEAR_MIN, and WSF Evolution's first year is a baseline.
        return (f"{enc.NOT_BUILT} = {nothing}. "
                f"{first - enc.YEAR_OFFSET} to {last - enc.YEAR_OFFSET} = {year}: add "
                f"{enc.YEAR_OFFSET}, so {first - enc.YEAR_OFFSET} is {first} or earlier and "
                f"{last - enc.YEAR_OFFSET} is {last}. {enc.UNDATED} = {undated}.{second}")
    if layer == "settlement-era-b":
        labels = _epoch_labels()
        n = max(labels)
        return (f"{enc.NOT_BUILT} = no settlement. 1 to {n} = the half-yearly satellite map in "
                f"which settlement first appears: 1 is {labels[1]} and holds everything standing "
                f"by then, 2 is {labels[2]}, and so on to {n}, which is {labels[n]}.")
    if layer == "covered-agriculture":
        return "1 = greenhouse parcel. 0 = anything else."
    if layer == "density-current":
        return ("0 to 100 = the percentage of the pixel that is sealed, meaning covered by "
                "something water cannot pass through. Greenhouses are set to 0.")
    if layer == "density-trend":
        epochs = p["epochs"]
        steps = {b - a for a, b in zip(epochs, epochs[1:], strict=False)}
        if len(steps) != 1:
            raise ValueError(f"{layer}: the epochs are not evenly spaced, so the sentence is wrong")
        observed = [str(e) for e in epochs if p["observed"][str(e)] == "observed"]
        return ("Square metres of built surface in the cell. "
                f"{len(epochs)} bands, one per date: band 1 is {epochs[0]}, then every "
                f"{steps.pop()} years to band {len(epochs)}, {epochs[-1]}. Only "
                f"{', '.join(observed[:-1])} and {observed[-1]} were observed; the other dates "
                "are interpolated, meaning estimated from images of other years, so never use "
                "this layer to date recent growth.")
    if layer == "loss-events":
        bands = " and ".join(f"band {i} covers {label}" for i, label in enumerate(p["periods"], 1))
        classes = ", ".join(f"{code} = {name}" for code, name in
                            sorted(p["classes"].items(), key=lambda kv: int(kv[0])))
        return (f"One band per period: {bands}. In both, with “cover” meaning built-up land: "
                f"{classes}. The sea, and ground the producer could not map, are also "
                f"{enc.NOT_BUILT}.")
    raise ValueError(f"no pixel meaning written for layer {layer!r}")


#: The classes of the change layer in Spanish, by the English name the build publishes.
#: A class the producer adds or renames is an error here, not an English word on the page.
CHANGE_CLASSES_ES = {
    "unchanged non-built-up": "suelo sin construir que no cambia",
    "new cover": "suelo construido nuevo",
    "loss of cover": "suelo construido perdido",
    "unchanged built-up": "suelo construido que no cambia",
    "increased built-up density": "suelo construido que se hizo más denso",
    "decreased built-up density": "suelo construido que se hizo menos denso",
}


def _codes_es(layer: str) -> str:
    """`_codes` in Spanish: the same values in the same order."""
    from . import encoding as enc

    props = [entry["properties"] for entry in stats()[layer].values()]
    p = props[0]
    if layer in ("buildings-dated", "settlement-era-a"):
        years = [int(y) for q in props for y in q["extent_by_year"]]
        first, last = min(years), max(years)
        nothing, year, undated = {
            "buildings-dated": (
                "ningún edificio dibujado", "el año en que se construyó o se rehabilitó integralmente",
                "contorno que consta en el Catastro sin año, y que puede no ser un edificio"),
            "settlement-era-a": (
                "sin zona construida", "el año en que los datos de satélite muestran por primera vez "
                "una zona construida en ese punto",
                f"ya era zona construida en {_epoch_labels()[1]}, de año desconocido"),
        }[layer]
        second = "" if layer == "buildings-dated" else (
            f" Una segunda banda solo dice si se conoce el año: {enc.P_DATED} = sí, "
            f"{enc.P_UNDATED} = no, {enc.P_NOT_BUILT} = {nothing}.")
        return (f"{enc.NOT_BUILT} = {nothing}. "
                f"De {first - enc.YEAR_OFFSET} a {last - enc.YEAR_OFFSET} = {year}: sume "
                f"{enc.YEAR_OFFSET}, de modo que {first - enc.YEAR_OFFSET} es {first} o antes y "
                f"{last - enc.YEAR_OFFSET} es {last}. {enc.UNDATED} = {undated}.{second}")
    if layer == "settlement-era-b":
        labels = _epoch_labels()
        n = max(labels)
        return (f"{enc.NOT_BUILT} = sin zona construida. De 1 a {n} = el mapa semestral de satélite en "
                f"el que la zona construida aparece por primera vez: 1 es {labels[1]} y contiene todo "
                f"lo que ya existía entonces, 2 es {labels[2]}, y así hasta {n}, que es {labels[n]}.")
    if layer == "covered-agriculture":
        return "1 = parcela con invernadero. 0 = cualquier otra cosa."
    if layer == "density-current":
        return ("De 0 a 100 = el porcentaje del píxel que está sellado, es decir, cubierto por algo "
                "que el agua no puede atravesar. Los invernaderos se han puesto a 0.")
    if layer == "density-trend":
        epochs = p["epochs"]
        steps = {b - a for a, b in zip(epochs, epochs[1:], strict=False)}
        if len(steps) != 1:
            raise ValueError(f"{layer}: the epochs are not evenly spaced, so the sentence is wrong")
        observed = [str(e) for e in epochs if p["observed"][str(e)] == "observed"]
        return ("Metros cuadrados cubiertos por edificios en la celda. "
                f"{len(epochs)} bandas, una por fecha: la banda 1 es {epochs[0]}, y después cada "
                f"{steps.pop()} años hasta la banda {len(epochs)}, {epochs[-1]}. Solo se observaron "
                f"{', '.join(observed[:-1])} y {observed[-1]}; las demás fechas están interpoladas, "
                "es decir, estimadas a partir de imágenes de otros años, así que no use nunca esta "
                "capa para fechar el crecimiento reciente.")
    if layer == "loss-events":
        bands = " y ".join(f"la banda {i} cubre {label}" for i, label in enumerate(p["periods"], 1))
        classes = ", ".join(f"{code} = {CHANGE_CLASSES_ES[name]}" for code, name in
                            sorted(p["classes"].items(), key=lambda kv: int(kv[0])))
        return (f"Una banda por periodo: {bands}. En ambas: {classes}. El mar, y el terreno que el "
                f"productor no pudo cartografiar, también son {enc.NOT_BUILT}.")
    raise ValueError(f"no pixel meaning written in Spanish for layer {layer!r}")


def _epoch_labels() -> dict[int, str]:
    """WSF Tracker's half-yearly dates by epoch number: 1 -> "2016-07"."""
    entry = next(iter(stats()["settlement-era-b"].values()))
    return {int(k): v for k, v in entry["properties"]["epoch_labels"].items()}


def reload() -> None:
    """Forget cached statistics — for a process that writes them and then reads them."""
    stats.cache_clear()
    seam.cache_clear()
    sizes.cache_clear()


# --- the version a citation names --------------------------------------------

def data_version(language: str = "en") -> str:
    """What a reader should cite: the package version and the date the published
    statistics were last committed — the only dated, versioned record of a build.
    (The rasters carry no build date; the STAC items record the software version.)
    Falls back to the statistics file's modification date where git is unavailable."""
    import subprocess
    from importlib.metadata import PackageNotFoundError, version
    try:
        v = version("sensisat")
    except PackageNotFoundError:
        v = "0.1.0"
    # Git exports GIT_DIR (and friends) to hooks; inherited, it makes `git` treat the
    # cwd as the work-tree root, the log comes back empty, and the mtime fallback
    # below silently supplies the checkout date instead. Let git find the repo itself.
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        date = subprocess.run(["git", "log", "-1", "--format=%cs", "--", str(STATS)],
                              cwd=STATS.parents[2], env=env,
                              capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        date = ""
    if not date:
        import datetime as dt
        date = dt.date.fromtimestamp(STATS.stat().st_mtime).isoformat()
    return f"sensisat {v}, {'datos del' if language == 'es' else 'data of'} {date}"


# --- formatting ------------------------------------------------------------

def km2(value: float, dp: int = 2) -> str:
    """A figure for English prose. The viewer formats in the reader's locale; these
    documents are written in English, so the convention here is the English one."""
    return f"{value:,.{dp}f}" if value >= 10_000 else f"{value:.{dp}f}"


# --- the contract every document states about its own numbers ---------------

def contract(html: bool = False) -> str:
    """The standard note about which figures are guaranteed current and which are not.

    The reason this exists. Cog guarantees the figures it generates; it cannot
    guarantee the ones nobody marked, and most numbers in `docs/` are deliberately
    NOT marked because they are historical — a measurement that justified a decision,
    which must stay as it was or the reasoning it supports becomes unverifiable.
    That is a defensible design, but it is invisible to a reader, who then cannot
    tell a frozen measurement from one that quietly went out of date. So every
    document says so, in the same words, in a block that is itself generated.
    """
    n = len(stats())
    body = [
        "**About the numbers in this document.** Figures fall into two kinds.",
        "",
        "*Live figures* are generated from the current build — the same "
        f"`data/processed/statistics/layers.json` that produced the {n} published "
        "layers — by `scripts/sync_docs.py`. They cannot be stale: `scripts/build.py` "
        "regenerates them, `pytest` checks them, and `scripts/publish.py` refuses to "
        "assemble the site while any disagrees.",
        "",
        "*Historical measurements* are recorded as they were when they were taken, "
        "and are deliberately NOT updated. They are the evidence for a decision — "
        "the number that disqualified a dataset, or justified a threshold — and "
        "rewriting them to match a later build would destroy the reasoning they "
        "exist to support. Where one is reported, its analysis script is named, so "
        "it can be re-run and compared rather than trusted.",
    ]
    if html:
        out = []
        for para in " \n".join(body).split(" \n \n "):
            out.append("<p>" + para.replace("**", "").replace("*", "") + "</p>")
        return "\n".join(out)
    return "\n".join(body)
