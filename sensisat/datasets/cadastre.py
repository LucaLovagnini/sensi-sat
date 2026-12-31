"""Spanish Catastro, INSPIRE Buildings — the primary pre-2016 timeline (M1.1).

This is the only source in SensiSat that is not derived from satellite imagery. It
is the official building register: every building the state knows about, as a
polygon, with the year it was built or comprehensively rebuilt (see
`year_first_built` — a *reforma integral* resets the year). That makes it
categorically different from everything else here, with a different set of
strengths and blind spots.

**What it is good at.** It sees individual buildings, including the dispersed
rural ones a 30 m satellite pixel cannot resolve — WSF Evolution misses about half
the 100 m cells that contain a pre-1985 building, and 89 % of them on La Gomera.
It carries a construction year for 98.5 % of Canary buildings, from 1900 to the
year the register was read (`facts.last_year`; it said "2020" here while the layer
held 2026, issue #31), produced by one method throughout, so there is no seam
anywhere in that range. The newest years are still filling in, because a building
is registered some time after it is finished (`facts.unsettled_years`).

**What it cannot see.**

1. *Roads, ports, airports, quarries.* Verified by reading the raw feed for Santa
   Lucia de Tirajana: `building.gml` holds 12,481 buildings, `buildingpart.gml`
   39,537 parts, and `otherconstruction.gml` just 87 features - every one of them
   an open-air swimming pool. There is not one road reference in any of the three
   files. Roads were ~17 % of WSF's 1985 baseline, which is why WSF Evolution
   stays in the roster as a complementary layer (M1.4) rather than being replaced.
2. *Demolished buildings.* The register describes what stands today. A building
   put up in 1960 and demolished in 1995 is simply absent, so the further back you
   look the more the cadastre reads as a floor rather than a count. This is
   survivorship bias, and it is the price of the 1900 start date.
3. *Spain.* There is no cadastre outside it, which is why era-a is a plug-in with
   WSF Evolution as the global fallback.

**Encoding.** One band, uint8:

    0          no building
    1..200     year first built, offset by 1899 (1 = 1900, 121 = 2020)
    255        a building stands here, construction year unknown

255 is deliberately not folded into "no building" and not given an invented year.
It is the same honesty the `pre-2016 undated` class buys in era-a: a pixel we know
is built but cannot date is a third state, not a missing one.

License: the Catastro's INSPIRE services are free to reuse with attribution
(Direccion General del Catastro). Source: catastro.hacienda.gob.es/webinspire
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import warnings
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import Affine

from ..config import ISLAND_BBOX, RAW
from ..download import _load_manifest, _sha256, fetch
from ..encoding import UNDATED, YEAR_MAX, YEAR_MIN, YEAR_OFFSET, decode_year  # noqa: F401
from ..encoding import built_by as _built_by
from ..encoding import merge_oldest as _merge_oldest
from ..grid import for_island

NAME = "Catastro INSPIRE Buildings (Direccion General del Catastro)"
MEASURE = "extent"
ENCODING = "year first built"
RESOLUTION_M = 5         # what we publish it at; the outlines themselves are vectors
LICENSE = "Free reuse with attribution (Direccion General del Catastro)"
SOURCE_URL = "https://www.catastro.hacienda.gob.es/webinspire/index.html"

ATOM = "https://www.catastro.hacienda.gob.es/INSPIRE/buildings/{prov}/ES.SDGC.bu.atom_{prov}.xml"
PROVINCES = ("35", "38")  # Las Palmas; Santa Cruz de Tenerife

DEST = RAW / "catastro"
INDEX = DEST / "municipality_index.json"
#: What the last accepted reading of the register held, as `on_disk` gives it: how many
#: buildings, and how many with a year, in each municipality of each island.
#: In git, because the downloads are not: a new computer has nothing else to compare with.
#: Not in data/processed/statistics/, because everything there is published.
RECORD = Path(__file__).with_name("cadastre_buildings.json")

_ENTRY = re.compile(r'href="([^"]*A\.ES\.SDGC\.BU\.(\d{5})\.zip)"')


# ---------------------------------------------------------------------------
# Discovery and download
# ---------------------------------------------------------------------------
def municipalities(province: str) -> list[tuple[str, str]]:
    """[(code, zip url)] for one province, from its ATOM feed.

    The feed is the authoritative list; hard-coding 88 municipality codes would be
    a hand-typed table that silently rots when a code changes.
    """
    import requests

    from ..config import HTTP_HEADERS

    r = requests.get(ATOM.format(prov=province), headers=HTTP_HEADERS, timeout=120)
    r.raise_for_status()
    seen: dict[str, str] = {}
    for url, code in _ENTRY.findall(r.text):
        seen.setdefault(code, url)
    if not seen:
        # A maintenance page, say. Taken for an empty list, it would leave out the whole province.
        raise ConnectionError(f"{r.url} answered without a single municipality: try again later")
    return sorted(seen.items())


def all_municipalities() -> list[tuple[str, str]]:
    """Every Canary municipality across both provinces (88 as of 2026-09)."""
    out: list[tuple[str, str]] = []
    for prov in PROVINCES:
        out.extend(municipalities(prov))
    return out


# Each municipality zip holds three feature files. Only `building` is used, and
# `buildingpart` is by far the largest - 1.6 GiB against 866 MiB across the
# archipelago - so it is left compressed. `otherconstruction` is small and is kept
# because it is the file that proves the cadastre holds no roads (87 features on
# Santa Lucia, every one a swimming pool).
WANTED_SUFFIXES = (".building.gml", ".otherconstruction.gml", ".xml")


def _gml(code: str) -> Path:
    return DEST / code / f"A.ES.SDGC.BU.{code}.building.gml"


def _is_whole(gml: Path) -> bool:
    """Does the file reach its closing tag? One cut short is read as holding fewer buildings,
    or none, without an error."""
    with gml.open("rb") as fh:
        fh.seek(max(0, gml.stat().st_size - 200))
        return fh.read().rstrip().endswith(b"</gml:FeatureCollection>")


def _whole_gml(code: str) -> Path:
    gml = _gml(code)
    if not gml.exists() or not _is_whole(gml):
        raise FileNotFoundError(f"{gml} is {'cut short' if gml.exists() else 'missing'}: run "
                                "cadastre.build_index(rebuild=True), which unpacks it again")
    return gml


def _archive(code: str) -> Path:
    return DEST / f"A.ES.SDGC.BU.{code}.zip"


def _downloaded(code: str) -> tuple[str | None, dict]:
    """The address of a municipality's archive and its entry in the manifest of downloads: the
    latest one, because the register can move an archive to another address."""
    return max(((url, entry) for url, entry in _load_manifest().items() if url.endswith(f"/{_archive(code).name}")),
               key=lambda found: found[1]["downloaded_at"], default=(None, {}))


def _named(code: str) -> str:
    """The municipality as the register's addresses name it: "35001-AGAETE"."""
    url, _ = _downloaded(code)
    return url.split("/")[-2] if url else code


def _check_archive(code: str) -> None:
    """What is built is what the manifest says was downloaded. A missing archive is downloaded
    again; one that is another file, copied in by hand say, is refused."""
    zip_path = _archive(code)
    url, entry = _downloaded(code)
    if zip_path.exists():
        if _sha256(zip_path) != entry.get("sha256"):
            raise ValueError(f"{_named(code)}: {zip_path} is not the file in data/raw/manifest.json: delete it, "
                             "and it is downloaded again")
    elif url is None:
        raise FileNotFoundError(f"{code}: {zip_path} was never downloaded: run cadastre.build_index(rebuild=True)")
    else:
        try:
            try:
                fetch(url, zip_path, quiet=True)
            except Exception:                                   # it may have another address now
                if not (current := dict(all_municipalities()).get(code)):
                    raise LookupError(f"{_named(code)}: {zip_path} is missing, and the register's list no longer holds "
                                      "this municipality: run cadastre.build_index(rebuild=True). If it was merged "
                                      "into another, delete that one's archive too, so that it is downloaded "
                                      "again") from None
                fetch(current, zip_path, quiet=True)
        except LookupError:
            raise
        except Exception as exc:
            raise ConnectionError(f"{_named(code)}: {zip_path} is missing and could not be downloaded "
                                  f"({type(exc).__name__}: {exc}): build again when the server answers") from exc


def fetch_municipality(code: str, url: str, *, quiet: bool = True) -> Path:
    """Download one municipality and unzip the parts we use. Returns its directory."""
    if _archive(code).exists():
        _check_archive(code)                    # `fetch` would record whatever file is there as the right one
    fetch(url, _archive(code), quiet=quiet)
    return unpack(code)


def unpack(code: str) -> Path:
    """Unzip the parts we use, unless the buildings on disk are already those of the archive.

    "Those of the archive" means the same length and checksum: a newer archive put in the
    place of the old one is unpacked, and so is a file cut short. Each file is unpacked under
    a temporary name and takes its own only when it is complete (`zipfile` checks the checksum
    at the end). The buildings come last: where they are the archive's, the rest is.
    """
    zip_path, gml = _archive(code), _gml(code)
    gml.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            wanted = [m for m in zf.namelist() if m.endswith(WANTED_SUFFIXES)]
            if gml.name not in wanted:
                raise ValueError(f"{zip_path} holds no {gml.name}")
            inside = zf.getinfo(gml.name)
            if (gml.exists() and gml.stat().st_size == inside.file_size
                    and zlib.crc32(gml.read_bytes()) == inside.CRC):
                return gml.parent
            for member in sorted(wanted, key=lambda m: m == gml.name):
                target = gml.parent / Path(member).name
                part = target.with_name(target.name + ".part")
                with zf.open(member) as src, part.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                # GDAL's notes on the file that goes, which `_bounds_of` would believe. First, so
                # that an interruption cannot leave them beside the new file.
                target.with_suffix(".gfs").unlink(missing_ok=True)
                os.replace(part, target)
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise ValueError(f"{_named(code)}: {zip_path} is damaged ({exc}): delete it, and it is downloaded again") from exc
    return gml.parent


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------
def buildings(code: str, *, columns=("beginning", "conditionOfConstruction", "end")):
    """Buildings of one municipality as a GeoDataFrame, with an integer `year`.

    **What the year actually means** (established 2026-09-20 against the Catastro's
    own methodology, not inferred). It is NOT the year the building went up. The
    Direccion General del Catastro defines it verbatim as:

        "Fecha de finalizacion de la construccion que consta en la base de datos
         catastral. En el supuesto de rehabilitacion integral de una construccion,
         la fecha de finalizacion de dicha rehabilitacion tiene la consideracion de
         fecha de construccion."

    A comprehensive rehabilitation RESETS the year, and the Catastro's own published
    map from this field is titled "Fecha de construccion o reforma integral". So a
    1970 house rebuilt in 2019 is a 2019 building here. This is correct for the
    register's purpose, which is taxation, and it is the measured cause of M3's
    finding that a quarter to a third of what we date 2016-2024 was already standing
    in 2015. See `docs/data-evaluation.md` and `scripts/analysis_20_*`.

    `beginning` is an ISO timestamp. Buildings with no parseable date keep year 0
    and become the UNDATED class, never a guess. Dates before 1900 are clamped to
    1900: they are real, but they are also the range where the register is least
    reliable, and the published HISDAC-ES derivative starts at 1900 too, so
    clamping keeps the two comparable.

    Two fields invite misreading, so both were checked against the raw feed:

    - `end` is *not* a demolition date, and it is *not* the end of a construction
      period either -- an earlier version of this docstring said so and was wrong.
      A Building here is a container of several CONSTRUCTION UNITS; per the INSPIRE
      dataset specification, `beginning` carries the oldest unit's date and `end`
      the newest. Measured across the feed the gap reaches 213 years, which no
      construction period explains. **Taking `beginning` is therefore right**: it is
      the oldest date the register still holds, so it is the least
      rehabilitation-contaminated estimate available. Nothing here uses `end` to
      retire a building; the register simply omits what no longer stands.
    - the 163 undated rows (1.3 %) are undated because their dates are malformed -
      `--01-01T00:00:00` with no year at all, or `88-01-01T00:00:00`, which could
      be 1888 or 1988. A two-digit year is ambiguous, so it stays UNDATED instead
      of being resolved to whichever century looks likelier.
    """
    import geopandas as gpd

    gml = _whole_gml(code)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gdf = gpd.read_file(gml)
    if gdf.empty:
        raise ValueError(f"{gml} holds no buildings, and every municipality has some")

    # A register that lost its years, or renamed the field, would draw a map without one.
    # GDAL can still list a field that is gone, from its notes on an earlier file (.gfs).
    if "beginning" not in gdf.columns or not gdf["beginning"].astype("string").str.match(r"\d{4}").any():
        raise ValueError(f"{gml} gives no year for any building")
    y = gdf["beginning"].astype("string").str.extract(r"^(\d{4})", expand=False).astype("Float64")
    y = y.where(y.notna(), 0).astype("int64")
    gdf["year"] = np.where(y == 0, 0, np.clip(y, YEAR_MIN, YEAR_MAX))
    keep = [c for c in columns if c in gdf.columns]
    return gdf[[*keep, "year", "geometry"]]


_GFS_EXTENT = re.compile(
    r"<ExtentXMin>([\d.eE+-]+)</ExtentXMin>\s*<ExtentXMax>([\d.eE+-]+)</ExtentXMax>\s*"
    r"<ExtentYMin>([\d.eE+-]+)</ExtentYMin>\s*<ExtentYMax>([\d.eE+-]+)</ExtentYMax>",
    re.S,
)
_GFS_SRS = re.compile(r"<SRSName>([^<]+)</SRSName>")


def _bounds_of(code: str) -> tuple[float, float, float, float]:
    """Lon/lat bounds of a municipality.

    Read from the `.gfs` sidecar GDAL writes beside the GML on first open, which
    records the layer's extent and CRS - parsing a few hundred bytes instead of
    re-reading tens of megabytes of XML. The GML is only opened when that sidecar
    is missing, which also creates it for next time.
    """
    import geopandas as gpd
    from pyproj import Transformer

    gml = _whole_gml(code)
    gfs = gml.with_suffix(".gfs")
    if gfs.exists():
        text = gfs.read_text(errors="ignore")
        extent, srs = _GFS_EXTENT.search(text), _GFS_SRS.search(text)
        if extent and srs:
            xmin, xmax, ymin, ymax = (float(v) for v in extent.groups())
            epsg = srs.group(1).rsplit(":", 1)[-1]
            tf = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)
            (lon_min, lon_max), (lat_min, lat_max) = tf.transform([xmin, xmax], [ymin, ymax])
            return lon_min, lat_min, lon_max, lat_max

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        g = gpd.read_file(gml, columns=[])
    return tuple(g.to_crs("EPSG:4326").total_bounds)


def build_index(*, rebuild: bool = False) -> dict[str, dict]:
    """{municipality code: {island, bounds}}, derived from the data and cached.

    The ATOM feed carries no bounding box, so which island a municipality sits on
    is not knowable without looking at its geometry. Rather than hand-type 88
    assignments, each municipality's own bounds are read once and cached.

    Both fields matter, for a reason that only shows up in one place. `island` is
    the island a municipality's centre falls on; `bounds` is what `codes_for` uses.
    They differ for La Graciosa, which is not a municipality at all - it belongs to
    Teguise, whose centre is on Lanzarote. Selecting by centre would leave La
    Graciosa with no buildings; selecting by overlap gives it Teguise's, which is
    where its buildings actually are.
    """
    if INDEX.exists() and not rebuild:
        cached = json.loads(INDEX.read_text())
        # An index of before issue #70 can hold a failed municipality, as one without bounds.
        if cached and all(isinstance(e, dict) and e.get("bounds") for e in cached.values()):
            return cached

    index: dict[str, dict] = {}
    failed: list[str] = []
    entries = all_municipalities()
    for i, (code, url) in enumerate(entries, 1):
        print(f"\r  indexing {i:3d}/{len(entries)}  {code}", end="", flush=True)
        try:
            fetch_municipality(code, url)
            count_buildings(code)
            bounds = _bounds_of(code)
            if not all(math.isfinite(v) for v in bounds):
                raise ValueError("it has no bounds")
            if not any(_overlaps(bounds, box) for box in ISLAND_BBOX.values()):
                raise ValueError(f"it is on none of the islands: {bounds}")
        except Exception as exc:                # the others are still tried, to name them all
            failed.append(f"{code}: {type(exc).__name__}: {exc}")
            continue
        minx, miny, maxx, maxy = bounds
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        index[code] = {
            "island": next((name for name, (lo, la, hi, ha) in ISLAND_BBOX.items()
                            if lo <= cx <= hi and la <= cy <= ha), None),
            "bounds": [round(v, 6) for v in bounds],
        }
    print()
    if failed or not index:
        # Never stored: a municipality without bounds is on no island, so it would be left
        # out of the layer by every later build, without a word (issue #70).
        raise RuntimeError(f"{len(failed)} of {len(entries)} municipalities cannot be used. No index was "
                           "written; what was downloaded is kept, so running again tries only the rest.\n  "
                           + "\n  ".join(failed))
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    _write_whole(INDEX, index)
    return index


def _write_whole(path: Path, content: dict) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n")
    os.replace(part, path)


def _overlaps(a, b) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


# ---------------------------------------------------------------------------
# Is everything there? The reading compared with the last accepted one
# ---------------------------------------------------------------------------
def count_buildings(code: str) -> dict[str, int]:
    """How many buildings the file of one municipality holds, and how many of them have a year.

    Counted in the text, which takes a second for all of them. Reading the outlines takes
    twenty and gives the same two numbers for each of the 88 (checked on 2026-12-26).
    """
    gml = _whole_gml(code)
    text = gml.read_bytes()
    if not (buildings := text.count(b"<bu-ext2d:Building ")):
        raise ValueError(f"{gml} holds no buildings, and every municipality has some")
    return {"buildings": buildings, "dated": len(re.findall(rb":beginning>\d{4}", text))}


#: A municipality that lost more than this share of its buildings, or of those with a year,
#: must be accepted by name.
LARGEST_FALL = 0.05


@dataclass(frozen=True)
class Change:
    """One municipality that is not as in the accepted reading. None: it is not there."""

    island: str
    code: str
    was: dict[str, int] | None
    now: dict[str, int] | None

    @property
    def serious(self) -> bool:
        if self.was is None:
            return False
        return self.now is None or any(self.now[k] < self.was[k] * (1 - LARGEST_FALL) for k in self.was)

    def __str__(self) -> str:
        def told(count: dict[str, int]) -> str:
            return f"{count['buildings']:,d} buildings, {count['dated']:,d} with a year"
        what = (f"is GONE, with its {told(self.was)}" if self.now is None else
                f"is new, with {told(self.now)}" if self.was is None else
                f"had {told(self.was)}, and has {told(self.now)}")
        return f"{self.island}: {self.code} {what}"


def _recorded() -> dict[str, dict[str, dict[str, int]]]:
    return json.loads(RECORD.read_text()) if RECORD.exists() else {}


#: The files behind the last `on_disk`, and when each had last changed, just before it was read.
_read: dict[Path, int | None] = {}


def _last_change(path: Path) -> int | None:
    """The time the system gives a file at every write (ctime). No program can set it, so a file
    that was replaced and put back has another one. Reading or copying it does not count, but a
    new link, permission or attribute does: the build then stops for nothing, and runs again."""
    return path.stat().st_ctime_ns if path.exists() else None


def on_disk(islands: list[str]) -> dict[str, dict[str, dict[str, int]]]:
    """{island: {municipality: its counts}}. One that reaches two islands counts in full on both.

    Counts what the archives hold, unpacking them again where the files on disk are others.
    """
    build_index()                               # made now, if it is not there
    _read.clear()
    _read[INDEX] = _last_change(INDEX)
    codes = {island: codes_for(island) for island in islands}
    counts = {}
    for code in sorted(set().union(*codes.values())):
        _check_archive(code)
        unpack(code)
        _read[_gml(code)] = _last_change(_gml(code))
        counts[code] = count_buildings(code)
    return {island: {code: counts[code] for code in codes[island]} for island in islands}


def changed_since_read() -> list[str]:
    """The files that `on_disk` read and that have changed since: buildings of a municipality,
    or the index that says which municipalities each island has."""
    return [path.name for path, then in _read.items() if _last_change(path) != then]


def changes(islands: list[str], now: dict | None = None) -> list[Change]:
    """Where the register on disk is not the accepted one, the serious ones first. `now` is
    what `on_disk` gave, if it was read already.

    The size of a layer cannot show that a town is missing: without its largest one, 28.8 %
    of Gran Canaria's built area, the island still passed the check on its total (issue #70).
    So the municipalities are compared by name, and any difference counts.
    """
    before, now = _recorded(), now or on_disk(islands)
    found = [Change(island, code, was, count) for island in islands
             for code in sorted({*before.get(island, {}), *now[island]})
             if (was := before.get(island, {}).get(code)) != (count := now[island].get(code))]
    return sorted(found, key=lambda c: (not c.serious, -(c.was or c.now)["buildings"]))      # largest towns first


def accept(islands: list[str], named: list[str], now: dict | None = None) -> list[Change]:
    """Make what is on disk, or the reading `now` of it, the accepted reading of these islands.

    A serious change is accepted only if its municipality is in `named`. If one is not,
    nothing is written, and those are returned.
    """
    now = now or on_disk(islands)
    if refused := [c for c in changes(islands, now) if c.serious and c.code not in named]:
        return refused
    _write_whole(RECORD, {**_recorded(), **now})
    return []


def island_of_each(code: str, outlines) -> np.ndarray:
    """The island each outline (a GeoSeries) stands on, for counting buildings per island.

    `index[code]["island"]` is one island for the whole municipality, so it counts La
    Graciosa's buildings as Lanzarote's. Here the outline's centre decides, by the nearest
    island: the drawn coastline can leave a building on a pier a few metres out to sea.
    """
    near = [name for name in ISLAND_BBOX if code in codes_for(name)]
    if len(near) == 1:
        return np.full(len(outlines), near[0], dtype=object)
    if bare := int((outlines.isna() | outlines.is_empty).sum()):
        # Without a place it has no distance to any island, and the first one would get it.
        raise ValueError(f"{code}: {bare} building{'s' if bare > 1 else ''} without an outline cannot be "
                         "given an island: leave them out first")
    from .. import zones  # here, because reading outlines does not need it

    land = zones.islands(near).to_crs("EPSG:3035")
    if missing := set(near) - set(land["name"]):
        # Without its coastline, an island's buildings would all go to the other one.
        raise RuntimeError(f"no coastline for {', '.join(sorted(missing))}: buildings cannot be given an island")
    centres = outlines.to_crs("EPSG:3035").centroid
    away = np.stack([centres.distance(polygon).to_numpy() for polygon in land.geometry])
    return land["name"].to_numpy(dtype=object)[np.argmin(away, axis=0)]


def codes_for(island: str) -> list[str]:
    """Municipality codes whose extent overlaps an island's box.

    Overlap, not containment: a municipality that straddles two islands is built
    into both, and the rasteriser clips it to each island's boundary anyway, so
    including one municipality too many costs a little time and changes no number.
    Missing one, by contrast, silently loses every building it holds.
    """
    return sorted(code for code, entry in build_index().items()
                  if _overlaps(entry["bounds"], ISLAND_BBOX[island]))


def year_first_built(island: str, *, codes: list[str] | None = None,
                     transform: Affine | None = None, shape: tuple[int, int] | None = None,
                     progress: bool = True) -> tuple[np.ndarray, Affine, str]:
    """Rasterise an island's buildings, onto the shared 10 m grid unless given another.

    The published layer gives the same grid cut in two each way (`grid.split`), 5 m.
    Returns (uint8 array, transform, crs) in the encoding documented above.

    **Paint order is the whole algorithm.** Where buildings overlap a pixel, the
    pixel must carry the year it FIRST became built - so shapes are painted newest
    first and oldest last, letting the oldest win. Undated buildings are painted
    before all of them, so any dated neighbour overrides them: a known year always
    beats "built, year unknown".
    """
    if transform is None or shape is None:
        transform, shape = for_island(island)
    codes = codes if codes is not None else codes_for(island)
    if not codes:
        raise LookupError(f"no cadastral municipalities indexed for {island!r}")

    out = np.zeros(shape, dtype="uint8")
    for i, code in enumerate(codes, 1):
        if progress:
            print(f"\r  {island}: municipality {i:3d}/{len(codes)}  {code}", end="", flush=True)
        gdf = buildings(code).to_crs("EPSG:4326")
        undated = gdf[gdf["year"] == 0]
        dated = gdf[gdf["year"] > 0].sort_values("year", ascending=False)

        shapes = [(g, UNDATED) for g in undated.geometry if g is not None and not g.is_empty]
        shapes += [(g, int(y) - YEAR_OFFSET) for g, y in zip(dated.geometry, dated["year"], strict=True)
                   if g is not None and not g.is_empty]
        if not shapes:
            continue
        burnt = rasterize(shapes, out_shape=shape, transform=transform, fill=0, dtype="uint8")

        # Combine municipalities: an already-dated pixel keeps the older year.
        out = _merge_oldest(out, burnt)
    if progress:
        print()
    return out, transform, "EPSG:4326"


def built_mask(arr: np.ndarray, year: int | None = None) -> np.ndarray:
    """Boolean "a building stands here by `year`" — see sensisat.encoding."""
    return _built_by(arr, year)
