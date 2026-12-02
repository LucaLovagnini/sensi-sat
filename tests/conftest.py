"""Fixtures: tiny rasters with known answers. And three rules every test runs under.

Every fixture here is small enough to reason about by hand. That is the point —
a test that needs a 42-megapixel island to fail tells you nothing about *why* it
failed, and a test over real data would also be testing whether the download
worked. The real data is exercised by the QA gates during a build; these tests
check that the machinery underneath behaves as documented.

The three rules are defined in this file, so there is one place to read them:

1. **No test touches the network.** An autouse fixture refuses every outgoing
   socket connection, and the name lookup that comes before one. A test once
   downloaded eight island outlines and a 10 MB archive on every clean checkout,
   silently, because it replaced one function and not the one called before it.
2. **A test that reads the local build says so**, with `@pytest.mark.needs_rasters`
   or `@pytest.mark.needs_index`, and skips with one reason when the build is
   absent. The rasters, STAC items (the JSON catalogue entries describing each
   layer) and `index.json` under `data/processed/` are not in git; only
   `data/processed/statistics/` is. A guard that tested a tracked file never
   skipped, and its three tests failed on every fresh clone.
3. **Every skip is counted, by reason, at the end of every run**, and with
   `SENSISAT_CI=1` (set by the GitHub workflow) a skip whose reason is not in
   `ALLOWED_IN_CI` fails the run. A skipped check is not a passed check
   (CLAUDE.md #11), and a new skip nobody looked at is how a check goes missing.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections import Counter

import numpy as np
import pytest
from rasterio.transform import from_origin

from sensisat.config import PROCESSED
from sensisat.grid import PIXEL_DEG

# ---------------------------------------------------------------------------
# Rule 2: tests that read the local build
# ---------------------------------------------------------------------------

#: One raster that only a local build writes: the cadastre layer's mosaic of all
#: eight islands. If it is absent, nothing under data/processed/ except the tracked
#: statistics can be expected to be there.
BUILD_RASTER = PROCESSED / "buildings-dated" / "archipelago.tif"

#: The viewer's runtime index. `scripts/publish.py` writes it and `scripts/build.py`
#: deletes it as stale (CLAUDE.md #20), so a machine can hold a fresh build without it.
RUNTIME_INDEX = PROCESSED / "index.json"

LOCAL_BUILD = "needs the local build (data/processed rasters are not in git)"
NOT_PUBLISHED = "needs data/processed/index.json: run scripts/publish.py after scripts/build.py"
NO_MANIFEST = "no download manifest with cadastre files in this clone"  # tests/test_catalog.py

#: The skips a CI run accepts, each with the reason it is acceptable. Anything else
#: that skips under SENSISAT_CI=1 is reported as a failure. Matching is exact, so a
#: reworded skip message fails CI until it is added here on purpose.
ALLOWED_IN_CI = {
    LOCAL_BUILD: (
        "build.py and publish.py write these files from about 13 GiB of downloads, and "
        "they are not committed. The tests check the published data itself, which only "
        "changes when someone rebuilds, on a machine that holds the build, where they run."
    ),
    NO_MANIFEST: (
        "data/raw/manifest.json is the local record of every file ever downloaded, and "
        "it is not committed. The access-date test compares the published Catastro date "
        "with it, so it can only run on a machine that fetched the cadastre."
    ),
}


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", f"needs_rasters: reads untracked files under data/processed; skips with {LOCAL_BUILD!r}")
    config.addinivalue_line(
        "markers", "needs_index: as needs_rasters, and also reads data/processed/index.json")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Turn the two markers into ordinary `skipif` marks, checked in this order.

    Done as marks rather than a `pytest.skip()` call so that `-rs` reports each
    skip at the test's own line, not at a line of this file.
    """
    for item in items:
        wants_index = item.get_closest_marker("needs_index") is not None
        if wants_index or item.get_closest_marker("needs_rasters"):
            item.add_marker(pytest.mark.skipif(not BUILD_RASTER.exists(), reason=LOCAL_BUILD))
        if wants_index:
            item.add_marker(pytest.mark.skipif(not RUNTIME_INDEX.exists(), reason=NOT_PUBLISHED))


# ---------------------------------------------------------------------------
# Rule 3: every skip counted; in CI, only the allowed ones
# ---------------------------------------------------------------------------

STRICT = os.environ.get("SENSISAT_CI") == "1"

#: Skips turned into failures in this run, by reason, for the summary.
_REFUSED: Counter[str] = Counter()


def _skip_reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    """The text given to `pytest.skip()` or to `skipif(reason=...)`.

    pytest stores a skip as `(path, line, "Skipped: <reason>")`. Anything else is
    returned whole, so it still appears in the summary.
    """
    longrepr = report.longrepr
    if isinstance(longrepr, tuple) and len(longrepr) == 3:
        return str(longrepr[2]).removeprefix("Skipped: ")
    return str(longrepr)


def _refuse_if_not_allowed(report: pytest.TestReport | pytest.CollectReport) -> None:
    if not (STRICT and report.skipped) or hasattr(report, "wasxfail"):
        return                                   # an expected failure is not a skip
    reason = _skip_reason(report)
    if reason in ALLOWED_IN_CI:
        return
    _REFUSED[reason] += 1
    report.outcome = "failed"
    report.longrepr = (
        f"skipped under SENSISAT_CI=1 for a reason that is not allowed in CI:\n"
        f"    {reason}\n"
        f"A skipped check is not a passed check (CLAUDE.md #11). Make the test run in "
        f"CI, or add this exact reason to ALLOWED_IN_CI in tests/conftest.py, saying why.")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    report = yield
    _refuse_if_not_allowed(report)
    return report


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector: pytest.Collector):
    """The same rule for a whole module skipped at import (`pytest.importorskip`)."""
    report = yield
    _refuse_if_not_allowed(report)
    return report


def pytest_terminal_summary(terminalreporter, exitstatus: int, config: pytest.Config) -> None:
    skipped = Counter(_skip_reason(r) for r in terminalreporter.stats.get("skipped", []))
    write = terminalreporter.write_line
    terminalreporter.section("skips by reason")
    if not skipped and not _REFUSED:
        write("no test skipped")
    for reason, n in sorted(skipped.items()):
        allowed = "allowed in CI" if reason in ALLOWED_IN_CI else "NOT allowed in CI"
        write(f"{n} {'test' if n == 1 else 'tests'} skipped: {reason}  [{allowed}]")
    for reason, n in sorted(_REFUSED.items()):
        write(f"{n} {'test' if n == 1 else 'tests'} FAILED for skipping under SENSISAT_CI=1: {reason}",
              red=True)


# ---------------------------------------------------------------------------
# Rule 1: no network
# ---------------------------------------------------------------------------

class NetworkBlocked(RuntimeError):
    """Raised instead of opening a connection to another machine."""


def _is_local(host) -> bool:
    """True for this machine: loopback names and addresses, and Unix-domain sockets."""
    if host is None:
        return True                              # a Unix socket path, or a local bind
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    host = str(host).strip("[]")
    if host in ("", "localhost") or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False                             # a name: resolving it is already traffic


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch):
    """Refuse every outgoing connection, and fail the test even if the code swallows it.

    Covers what Python opens in this process: `requests`, `urllib`, `urllib3`,
    `asyncio` and `aiohttp` all go through `socket.getaddrinfo` (the name lookup)
    and `socket.socket.connect`, which are replaced here. Connections to this
    machine (loopback, Unix sockets) still work, for a local server or test client.

    The attempt is recorded as well as refused, and the test fails at teardown if
    there was one. Several callers catch broad exceptions on purpose (the negative
    control gate turns any error into a failed gate), so an exception alone could
    be absorbed and the test could still pass.

    Limit: a child process (`node --test`, `rio cogeo`, `git`) is not covered. A
    child `pytest`, which the figure gate starts, is, because it loads this file.
    """
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def refuse(what: str):
        attempts.append(what)
        raise NetworkBlocked(f"tests must not use the network: {what} (see no_network in tests/conftest.py)")

    def host_of(address):
        # An AF_INET or AF_INET6 address is (host, port, ...); an AF_UNIX one is a path.
        return address[0] if isinstance(address, tuple) else None

    def connect(self, address):
        if not _is_local(host_of(address)):
            refuse(f"socket.connect({address!r})")
        return real_connect(self, address)

    def connect_ex(self, address):
        if not _is_local(host_of(address)):
            refuse(f"socket.connect({address!r})")
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        if not _is_local(host):
            refuse(f"socket.getaddrinfo({host!r})")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield
    if attempts:
        pytest.fail("the test tried to use the network:\n  " + "\n  ".join(attempts), pytrace=False)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tiny_transform():
    """A 10-pixel-per-side grid near the Canaries, on the real pixel size."""
    return from_origin(-15.5, 28.1, PIXEL_DEG, PIXEL_DEG)


@pytest.fixture
def coarse_transform():
    """The same origin at 3x the pixel size — WSF Evolution's 30 m against our 10 m."""
    return from_origin(-15.5, 28.1, PIXEL_DEG * 3, PIXEL_DEG * 3)


@pytest.fixture
def square_mask():
    """A 10x10 grid with a 4x4 block of built pixels."""
    mask = np.zeros((10, 10), dtype=bool)
    mask[2:6, 2:6] = True
    return mask


@pytest.fixture
def zones_gdf():
    """One polygon covering the left half of the tiny grid."""
    import geopandas as gpd
    from shapely.geometry import box

    return gpd.GeoDataFrame(
        {"name": ["left half"]},
        geometry=[box(-15.5, 28.1 - 10 * PIXEL_DEG, -15.5 + 5 * PIXEL_DEG, 28.1)],
        crs="EPSG:4326",
    )
