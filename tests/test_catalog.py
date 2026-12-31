"""The catalogue: does it carry the caveats, and does it validate?"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from sensisat import catalog, layers
from sensisat.grid import PIXEL_DEG, for_island, split
from sensisat.raster import write_cog


@pytest.fixture
def built_layer(tmp_path):
    """A minimal buildings-dated layer, written to disk like a real build would."""
    transform, shape = split(for_island("Gran Canaria")[0], (128, 128), 2)     # 5 m, nested
    data = np.zeros(shape, "uint8")
    data[10:50, 10:50] = 116              # 2015
    built = layers.Built(
        data=data, transform=transform, crs="EPSG:4326",
        band_descriptions=["year built or comprehensively rebuilt"],
        # extent_by_year because the cadastre's time span ends where its series does
        # (layers.temporal_end): a cadastre item with no years has no end to state.
        properties={"footprint_km2": 0.14, "caveat": "demolished buildings vanish",
                    "extent_by_year": {"2015": 0.14}},
    )
    # Laid out the way a real build does: the per-island COG and the archipelago
    # mosaic side by side under the layer's directory. The mosaic matters because
    # every item's data asset names IT, not the island file beside it — a fixture
    # without one produced items whose href resolved in no published tree at all,
    # which is the defect found on 2026-10-07.
    layer_dir = tmp_path / "buildings-dated"
    layer_dir.mkdir(exist_ok=True)
    path = write_cog(layer_dir / "gran-canaria.tif", data, transform, "EPSG:4326",
                     band_descriptions=built.band_descriptions)
    write_cog(layer_dir / catalog.mosaic_file("buildings-dated"), data, transform, "EPSG:4326",
              band_descriptions=built.band_descriptions)
    return built, path, tmp_path


def test_item_declares_its_grid_and_bands(built_layer):
    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    assert item.properties["proj:code"] == "EPSG:4326"
    # Shape and transform live on the ASSET, not the item: the file holds the whole
    # archipelago and the item is one island. The item keeps proj:bbox, which IS this
    # island's.
    assert "proj:shape" not in item.properties, (
        "an item-level shape applies to every asset that does not override it")
    assert item.assets["data"].extra_fields["proj:shape"] == [256, 256]
    assert item.properties["proj:bbox"] == list(item.bbox)
    bands = item.assets["data"].extra_fields["raster:bands"]
    assert [b["description"] for b in bands] == ["year built or comprehensively rebuilt"]
    assert bands[0]["spatial_resolution"] == 5
    # The step the catalogue publishes is the file's, and it is the 5 m one it declares.
    step = item.assets["data"].extra_fields["proj:transform"]
    assert (step[0], step[4]) == pytest.approx((PIXEL_DEG / 2, -PIXEL_DEG / 2))
    assert "10 m grid, each square cut into 2 x 2 (5 m)" in item.properties["processing:lineage"]


def test_item_carries_the_caveat_into_the_lineage(built_layer):
    """A number without its condition is a number someone will misuse."""
    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    assert "demolished buildings vanish" in item.properties["processing:lineage"]
    assert catalog.PROCESSING_EXT in item.stac_extensions


def _classes(layer: str, island: str, properties: dict, path, base) -> dict[int, str]:
    item = catalog.item_for(layers.LAYERS[layer], island, properties, path, base_dir=base)
    return {c["value"]: c["description"] for c in item.assets["data"].extra_fields["classification:classes"]}


def test_year_layers_publish_what_their_codes_mean(built_layer):
    """A reader must be able to learn what 'undated' means without reading our code. The
    building layer has one band, of years, so the classes are the two values that are not
    years: with the other layer's classes, 1 (the year 1900) would read "dated"."""
    built, path, base = built_layer
    assert _classes("buildings-dated", "Gran Canaria", built.properties, path, base) == {
        0: "no building drawn", 255: "a registered outline without a year"}

    era_a = base / "settlement-era-a"
    era_a.mkdir()
    data = np.stack([built.data, (built.data > 0).astype("uint8")])
    for name in ("gran-canaria.tif", "archipelago.tif"):
        path = write_cog(era_a / name, data, built.transform, "EPSG:4326",
                         band_descriptions=["year first built", "provenance"])
    assert _classes("settlement-era-a", "Gran Canaria", {**built.properties, "pre-2016, undated": 0.0}, path, base) == {
        0: "not built", 1: "dated by the source", 2: "pre-2016, undated"}


def test_statistics_survive_json_serialisation(built_layer):
    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    json.dumps(item.to_dict())          # must not raise on numpy scalars


def test_saved_catalogue_uses_relative_hrefs(built_layer, tmp_path):
    """The whole folder has to be copyable to any static host and still work."""
    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    collection = catalog.collection_for(layers.LAYERS["buildings-dated"], [item])
    dest = tmp_path / "out"
    catalog_path = catalog.save(catalog.build_catalog([collection]), dest)
    assert catalog_path.exists()

    text = catalog_path.read_text()
    assert str(tmp_path) not in text, "absolute paths would break on another host"


def test_a_catalogue_file_that_says_the_same_keeps_its_bytes(built_layer, tmp_path):
    """Building one layer rewrote the items of the layer built the time before, with the
    same content in another order, and all of them were uploaded again."""
    built, path, base = built_layer
    dest = tmp_path / "out"

    def save(properties):
        item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria", properties, path, base_dir=base)
        catalog.save(catalog.build_catalog([catalog.collection_for(layers.LAYERS["buildings-dated"], [item])]), dest)
        return next(dest.rglob("buildings-dated-gran-canaria.json"))
    item = save(built.properties)
    first = item.read_bytes()
    reordered = dict(reversed(built.properties.items()))
    assert list(reordered) != list(built.properties)
    assert save(reordered).read_bytes() == first
    assert b"0.15" in save({**built.properties, "footprint_km2": 0.15}).read_bytes()
    item.write_bytes(first[:50])                            # cut short by a killed run
    assert save(built.properties).read_bytes() == first


def test_asset_hrefs_resolve_from_the_item_that_carries_them(built_layer, tmp_path):
    """A valid catalogue is not the same as a usable one.

    STAC schemas check the shape of a document, never whether an href points at
    anything. Hrefs written relative to the catalogue ROOT rather than to the item
    validated clean and resolved into directories that do not exist — an item in
    `buildings-dated/buildings-dated-tenerife/` carrying `buildings-dated/tenerife.tif`
    resolves to `buildings-dated/buildings-dated-tenerife/buildings-dated/tenerife.tif`.
    """
    import pystac

    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    collection = catalog.collection_for(layers.LAYERS["buildings-dated"], [item])
    dest = tmp_path / "out"
    catalog.save(catalog.build_catalog([collection]), dest)

    written = pystac.Catalog.from_file(str(dest / "catalog.json"))
    checked = 0
    for child in written.get_children():
        for written_item in child.get_items():
            item_dir = Path(written_item.get_self_href()).parent
            for asset in written_item.assets.values():
                assert not Path(asset.href).is_absolute(), "hrefs must be relative to ship"
                assert (item_dir / asset.href).resolve().exists(), asset.href
                checked += 1
    assert checked


def test_a_partial_build_does_not_erase_the_other_layers(built_layer, tmp_path, monkeypatch):
    """Building one layer must not publish a catalogue denying the other six exist.

    This is what a `--layer buildings-dated` run used to do: the catalogue was
    assembled from that run's records alone, so it came out advertising one layer
    out of seven and the viewer's layer picker lost six entries. The catalogue
    describes the folder, so it is built from what is in the folder.
    """
    import rasterio

    built, path, base = built_layer
    published = tmp_path / "processed"
    for name in ("buildings-dated", "covered-agriculture", "density-current"):
        target = published / name / "gran-canaria.tif"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())

    # Catalogue only what a single-layer run would know about...
    items = {}
    for name in ("buildings-dated", "covered-agriculture", "density-current"):
        target = published / name / "gran-canaria.tif"
        with rasterio.open(target):
            pass
        items.setdefault(name, []).append(
            catalog.item_for(layers.LAYERS[name], "Gran Canaria", built.properties, target,
                             base_dir=published))

    collections = [catalog.collection_for(layers.LAYERS[n], i) for n, i in items.items()]
    dest = tmp_path / "out"
    catalog.save(catalog.build_catalog(collections), dest)

    import pystac
    written = pystac.Catalog.from_file(str(dest / "catalog.json"))
    assert {c.id for c in written.get_children()} == set(items)


def test_the_data_asset_names_the_published_mosaic_not_the_intermediate(built_layer, tmp_path):
    """Regression guard that needs no build on disk, so it runs in every checkout.

    Between 2026-09-24 and 2026-10-07 every item's data asset named its island's
    intermediate COG, which publish.py never ships. The existing resolve test could
    not see it — the island file sits beside the item in the fixture, so the href
    resolved — and the on-disk invariant in test_publish.py skips wherever no
    catalogue has been built (CodeRabbit, PR #14). This builds the catalogue from the
    fixture and asserts what the link resolves TO, against the predicate that decides
    what ships.
    """
    import pystac

    from sensisat.catalog import is_build_intermediate

    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    catalog.save(catalog.build_catalog(
        [catalog.collection_for(layers.LAYERS["buildings-dated"], [item])]), base)

    written = pystac.Catalog.from_file(str(base / "catalog.json"))
    (only,) = [i for c in written.get_children() for i in c.get_items()]
    target = (Path(only.get_self_href()).parent / only.assets["data"].href).resolve()
    assert target.name == catalog.mosaic_file("buildings-dated"), f"data asset names {target.name}"
    assert not is_build_intermediate(target.name, target.parent.name), (
        f"the published item links to {target.name}, which publish.py does not ship")
    # The item is still about one island: its bbox is the island's, not the mosaic's.
    assert only.properties["island"] == "Gran Canaria"


def test_source_terms_carry_the_catastro_access_date_from_the_manifest(tmp_path):
    """The Catastro licence asks every product to state the date the data was
    accessed. The date comes from the download manifest, so a re-fetch moves it: the
    LATEST day among the cadastre's own files, ignoring every other source's."""
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "u1": {"path": "data/raw/catastro/a.zip", "downloaded_at": "2026-09-18T23:59:00+0100"},
        "u2": {"path": "data/raw/catastro/b.zip", "downloaded_at": "2026-09-19T10:00:00+0100"},
        "u3": {"path": "data/raw/ghsl/c.tif", "downloaded_at": "2026-10-01T10:00:00+0100"},
    }))
    terms = catalog.source_terms(["Catastro INSPIRE Buildings"], manifest=manifest)
    assert "accessed 2026-09-19" in terms["Catastro INSPIRE Buildings"]
    assert "{" not in terms["Catastro INSPIRE Buildings"], "an unfilled placeholder was published"
    assert "never presented as cadastral cartography" in terms["Catastro INSPIRE Buildings"]


def test_every_collection_credits_the_island_boundaries(built_layer, tmp_path):
    """Every layer is clipped to OpenStreetMap's island outlines (derive.island_mask),
    so every collection carries OSM's terms, whichever sources its values come from.
    Until 2026-12-01 no published surface credited OpenStreetMap at all."""
    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria",
                            built.properties, path, base_dir=base)
    coll = catalog.collection_for(layers.LAYERS["buildings-dated"], [item])
    terms = coll.extra_fields["sensisat:source_terms"]
    assert "OpenStreetMap contributors" in terms[catalog.ISLAND_BOUNDARIES]
    assert "ODbL" in terms[catalog.ISLAND_BOUNDARIES]
    assert all("{" not in t for t in terms.values()), "an unfilled placeholder was published"


# The Catastro access date, checked in two halves (decision D9 of issue #42). The
# download manifest that records it is not in git, so a single test comparing the
# published text with the manifest skipped on every fresh clone and in CI, and a pull
# request could change the published date unchecked. The cadastre layer also declares
# the day its copy was read (`LayerSpec.read`, tracked), so: the published surfaces
# are checked against that declaration everywhere, and the declaration against the
# manifest wherever there is one.

#: Where a reuser reads the Catastro access date, written by hand, and how many times
#: each states it: the page in its sources table and its citing paragraph, the map's
#: footer once, the data licence in its attribution block and its table of sources.
#: Pinned, because a statement reworded out of the pattern's reach ("retrieved", a
#: date in words) would otherwise drop out of the check while the file's other
#: statement kept it green. A changed count fails until someone looks and decides.
ACCESS_DATE_SURFACES = {"viewer/about-the-data.html": 2, "viewer/index.html": 1, "LICENSE-DATA.md": 2}

#: One statement of an access date: "accessed" or "access date", then a few characters
#: that are not digits (a line break, a Markdown quote marker, "on", bold markers, an
#: opening bracket), then the date. Not "accessed [date]", the citation's placeholder.
ACCESS_DATE_STATEMENT = re.compile(r"access(?:ed|\s+date)\b[^0-9\[]{0,12}?(\d{4}-\d{2}-\d{2})", re.I)


def access_dates_stated(text: str) -> list[str]:
    """Every date the text states as an access date, in order."""
    return ACCESS_DATE_STATEMENT.findall(text)


def test_every_statement_of_an_access_date_is_found():
    """The forms the three surfaces use today, each found; a pattern that missed one
    would leave that statement unchecked. And two mentions of access that state no
    date, which must not borrow a date from the text after them."""
    stated = ("Catastro, Spain; accessed 2026-09-19</td> ... the data was\n  accessed (2026-09-20);"
              " INSPIRE Buildings, accessed\n> 2026-09-21 ... with the access date, **2026-09-22** ..."
              " accessed on 2026-09-23")
    assert access_dates_stated(stated) == ["2026-09-19", "2026-09-20", "2026-09-21", "2026-09-22", "2026-09-23"]
    undated = ("the date the data was accessed (INSPIRE licence v1.0); built 2026-09-24 ..."
               " https://sensisat.org, accessed [date]. Data of 2026-09-25")
    assert access_dates_stated(undated) == []


def test_the_published_access_date_is_the_declared_read_date():
    """The page, the map's footer and LICENSE-DATA.md state the Catastro access date
    by hand (a static page cannot read anything at run time), and the Catastro's
    licence requires it. EVERY statement of it must be the day the cadastre layer
    declares it was read (`LayerSpec.read`), which the catalogue's time span and the
    page's notes already use: the page and the licence each state it twice, and one
    right statement must not vouch for a wrong one beside it, nor for one reworded so
    that it is no longer seen. Tracked files only, so
    this runs in CI: the pull request that moves the declared date fails until every
    statement follows it."""
    root = Path(__file__).resolve().parents[1]
    date = layers.LAYERS["buildings-dated"].read
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""), f"LayerSpec.read is not a date: {date!r}"
    for rel, expected in ACCESS_DATE_SURFACES.items():
        stated = access_dates_stated((root / rel).read_text())
        assert len(stated) == expected, (
            f"{rel} states the Catastro access date {len(stated)} times where {expected} are recorded: "
            f"a statement was reworded out of reach of ACCESS_DATE_STATEMENT, or one was added or "
            f"removed. Check every statement, then change the count in ACCESS_DATE_SURFACES.")
        wrong = [d for d in stated if d != date]
        assert not wrong, (f"{rel} states the Catastro access date as {wrong}; the cadastre layer "
                           f"declares {date} (LayerSpec.read in sensisat/layers.py)")


def test_the_declared_read_date_matches_the_manifest():
    """The other half: the declared read date must be the day the download manifest
    records for the cadastre's files. After a re-fetch the manifest's date moves, and
    this fails on the machine that fetched until `LayerSpec.read` moves with it (and
    then the test above fails until the three surfaces do). Skipped where no cadastre
    file was ever downloaded, which includes every fresh clone and CI."""
    date = catalog.access_dates()["catastro_accessed"]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        pytest.skip("no download manifest with cadastre files in this clone")
    assert layers.LAYERS["buildings-dated"].read == date, (
        f"the cadastre was re-fetched on {date}: update LayerSpec.read in sensisat/layers.py")


# The published sizes: measured by the build into statistics/sizes.json, read by facts.

def _file(path: Path, size: int) -> Path:
    """A file of exactly `size` bytes, without writing them (a sparse file: only the
    size matters here)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)
    return path


def test_published_sizes_count_what_publish_ships(tmp_path):
    """The published total is what `publish.py` copies into dist/data/, as it will be
    served: not the per-island COGs it leaves behind, not a stale `index.json` on
    disk but the one it will write, not the size record itself, and not what a
    machine left lying about. Each file has a size no other combination adds up to,
    so every one of those mistakes gives a different wrong total."""
    _file(tmp_path / ".DS_Store", 6000)                                    # Finder's, not ours
    _file(tmp_path / "statistics" / "layers.json~", 7000)                 # an editor's backup
    _file(tmp_path / ".ipynb_checkpoints" / "points.json", 8000)          # Jupyter's checkpoints
    _file(tmp_path / "density-current" / "._archipelago.tif", 9000)  # macOS's own file
    _file(tmp_path / "trend.zarr" / ".zattrs", 13)                       # hidden, but data: counted
    _file(tmp_path / "buildings-dated" / catalog.mosaic_file("buildings-dated"), 100)
    _file(tmp_path / "buildings-dated" / "archipelago.tif", 3000)        # the name before 5 m: left over
    _file(tmp_path / "buildings-dated" / "gran-canaria.tif", 1000)       # intermediate, not shipped
    _file(tmp_path / "density-current" / catalog.mosaic_file("density-current"), 50)
    _file(tmp_path / "density-current" / "tenerife.tif", 2000)           # intermediate, not shipped
    _file(tmp_path / "density-current" / "gran-canaria.confidence.tif", 5000)  # published until 2026-12-25
    _file(tmp_path / "catalog.json", 7)
    _file(tmp_path / "statistics" / "layers.json", 11)
    _file(tmp_path / "statistics" / catalog.SIZES, 500)                 # the record itself
    _file(tmp_path / catalog.RUNTIME_INDEX, 4000)                       # stale: counted as written
    _file(tmp_path / "m3" / "points.json", 3)                            # the M3 folders ship too

    sizes = catalog.published_sizes(tmp_path, index_bytes=40)

    assert sizes["mosaic_bytes"] == {"buildings-dated": 100, "density-current": 50}
    # mosaics 150, catalogue 7, statistics 11, M3 3, Zarr metadata 13,
    # the index as written 40
    assert sizes["published_bytes"] == 224


def test_what_publish_copies_is_what_the_record_counts(tmp_path):
    """One rule decides both what `publish.py` copies into dist/data/ and what the
    published total counts, so the two cannot drift: copied with publish's own
    ignore rule, the tree weighs exactly the recorded total. A stray `.DS_Store`
    must neither ship nor move a committed figure; a hidden name that is data, a
    Zarr store's `.zarray`, must do both."""
    import shutil
    import sys

    from sensisat.config import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    import publish

    tree = tmp_path / "processed"
    _file(tree / "buildings-dated" / catalog.mosaic_file("buildings-dated"), 100)
    _file(tree / "buildings-dated" / "archipelago.tif", 3000)
    _file(tree / "buildings-dated" / "tenerife.tif", 1000)
    _file(tree / "buildings-dated" / ".DS_Store", 6000)
    _file(tree / "density-current" / catalog.mosaic_file("density-current"), 20)
    _file(tree / "density-current" / "tenerife.confidence.tif", 5000)
    _file(tree / "density-current" / "._archipelago.tif", 9000)
    _file(tree / "statistics" / "layers.json", 11)
    _file(tree / "statistics" / "layers.json~", 7000)
    _file(tree / "#notes#", 5)
    _file(tree / ".ipynb_checkpoints" / "points.json", 8000)
    # A hidden name is not clutter by itself: a Zarr v2 store's metadata must ship.
    _file(tree / "trend.zarr" / ".zarray", 17)

    shutil.copytree(tree, tmp_path / "dist", ignore=publish._not_published)
    shipped = sorted(str(f.relative_to(tmp_path / "dist")) for f in (tmp_path / "dist").rglob("*") if f.is_file())
    assert shipped == [f"buildings-dated/{catalog.mosaic_file('buildings-dated')}", f"density-current/{catalog.mosaic_file('density-current')}",
                       "statistics/layers.json", "trend.zarr/.zarray"]
    weight = sum((tmp_path / "dist" / f).stat().st_size for f in shipped)
    assert catalog.published_sizes(tree, index_bytes=0)["published_bytes"] == weight == 148


def test_the_build_writes_the_sizes_the_facts_read(tmp_path, monkeypatch):
    """`build.py` writes sizes.json and `facts.size_*` read it, through two spellings
    of the same keys and the same path. A key renamed on one side, or a file written
    where facts does not look, fails here rather than as a wrong figure in a document.
    Sizes in whole fractions of a MiB, so each expected figure is exact."""
    import sys

    from sensisat import facts
    from sensisat.config import PROCESSED, ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    import build

    mib = 2**20
    _file(tmp_path / "buildings-dated" / catalog.mosaic_file("buildings-dated"), 3 * mib)
    _file(tmp_path / "density-current" / catalog.mosaic_file("density-current"), mib // 2)
    path = build.write_sizes(tmp_path, index_bytes=mib // 8)

    assert facts.SIZES == PROCESSED / path.relative_to(tmp_path), "facts reads another file than the build writes"
    monkeypatch.setattr(facts, "SIZES", path)
    facts.sizes.cache_clear()
    try:
        assert facts.size_mib("buildings-dated") == 3.0
        assert facts.size_mib("density-current") == 0.5
        assert facts.size_published() == 3 + 0.5 + 0.125
    finally:
        facts.sizes.cache_clear()


def test_the_build_refuses_to_size_another_tree_with_the_real_index(tmp_path):
    """The index's size is computed from data/processed (`publish.runtime_index`), so
    measuring any other tree without saying how big its index is would add the real
    index to a total it does not belong to."""
    import sys

    from sensisat.config import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    import build

    with pytest.raises(ValueError, match="index_bytes"):
        build.write_sizes(tmp_path)
    assert not (tmp_path / "statistics").exists()


def test_a_description_with_a_hole_in_it_is_not_published():
    """Fifty-six records would each have shown a reader "{undated_pct}"."""
    assert catalog._fill("The {undated_pct} % without a year", undated_pct=12.5) == "The 12.5 % without a year"
    with pytest.raises(ValueError, match="unfilled placeholder: 'undated_pct'"):
        catalog._fill("The {undated_pct} % without a year", other=1)


def test_the_change_layer_publishes_the_name_of_every_class(built_layer):
    built, path, base = built_layer
    spec = layers.LAYERS["loss-events"]
    table = catalog._classes_for(spec, {"classes": {"1": "new cover", "2": "loss of cover"}}, 2)
    assert {c.value: c.description for c in table} == {1: "new cover", 2: "loss of cover"}
    assert catalog._classes_for(layers.LAYERS["density-current"], {}, 1) is None


def test_the_summary_counts_the_islands_of_each_layer(built_layer, tmp_path):
    built, path, base = built_layer
    item = catalog.item_for(layers.LAYERS["buildings-dated"], "Gran Canaria", built.properties, path, base_dir=base)
    dest = tmp_path / "out"
    catalog.save(catalog.build_catalog([catalog.collection_for(layers.LAYERS["buildings-dated"], [item])]), dest)
    assert catalog.summary(dest).split() == ["buildings-dated", "1", "islands", "surface"]


def test_numbers_and_paths_of_every_kind_can_be_written_down():
    from pathlib import Path

    kinds = {1: np.float32(0.5), "path": Path("a/b"), "list": [np.int64(2), (np.uint8(3),)]}
    assert json.loads(json.dumps(catalog._jsonable(kinds))) == {"1": 0.5, "path": "a/b", "list": [2, [3]]}


@pytest.mark.parametrize("installed, told", [(True, "9.9"), (False, "0.1.0")])
def test_the_version_is_known_whether_or_not_the_package_is_installed(monkeypatch, installed, told):
    """GitHub installs it and a plain copy does not. With only one of the two tested, the coverage
    was two lines lower there, enough to be under its floor."""
    from importlib import metadata

    def version(name):
        if not installed:
            raise metadata.PackageNotFoundError(name)
        return "9.9"
    monkeypatch.setattr(metadata, "version", version)
    assert catalog._version() == told
