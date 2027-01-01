"""Fixtures: tiny rasters with known answers. And three rules every test runs under.

Every fixture here is small enough to reason about by hand. That is the point —
a test that needs a 42-megapixel island to fail tells you nothing about *why* it
failed, and a test over real data would also be testing whether the download
worked. The real data is exercised by the QA gates during a build; these tests
check that the machinery underneath behaves as documented.

The three rules are defined in this file, so there is one place to read them:

1. **No test touches the network.** For the whole session, Python's socket
   functions refuse every connection and name lookup that would leave this
   machine, and the proxy settings are cleared so a proxy on this machine cannot
   carry traffic out for us. A test once downloaded eight island outlines and a
   10 MB archive on every clean checkout, silently, because it replaced one
   function and not the one called before it. Child processes and C libraries
   (GDAL's own downloads) are not covered.
2. **A test that reads the local build says so**, with a marker, and skips with
   one reason when the build is absent. The rasters, STAC items (the JSON
   catalogue entries describing each layer) and `index.json` under
   `data/processed/` are not in git; only `data/processed/statistics/` is. A
   guard that tested a tracked file never skipped, and its tests failed on every
   fresh clone.
3. **Every skip and every expected failure (xfail) is counted, by reason, at the
   end of every run**, and two settings make them fail:
   - `SENSISAT_CI=1` (set by the GitHub workflow): a skip must have a reason in
     `ALLOWED_IN_CI`, and each allowed reason must account for exactly the number
     of tests recorded beside it, or none where its cause is absent. An xfail must
     be in `ALLOWED_XFAILS_IN_CI`.
   - `SENSISAT_NO_SKIPS=1` (set wherever pytest runs as a gate: the figure gate
     in build.py, the whole suite in publish.py, the pre-push hook, verify_m4c.py): every skip
     and every xfail fails, with no allowed list. A gate that could not run a
     check has not passed it.
   A skipped check is not a passed check (CLAUDE.md #11), and a new skip nobody
   looked at is how a check goes missing.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pytest
from rasterio.transform import from_origin

from sensisat.config import PROCESSED
from sensisat.grid import PIXEL_DEG
from sensisat.layers import LAYERS

# ---------------------------------------------------------------------------
# Rule 2: tests that read the local build
# ---------------------------------------------------------------------------

#: One raster that only a local build writes: the cadastre layer's mosaic of all
#: eight islands. If it is absent, nothing under data/processed/ except the tracked
#: statistics can be expected to be there.
BUILD_RASTER = PROCESSED / "buildings-dated" / f"{LAYERS['buildings-dated'].mosaic_name}.tif"

#: The viewer's runtime index. `scripts/publish.py` writes it and `scripts/build.py`
#: deletes it as stale (CLAUDE.md #20), so a machine can hold a fresh build without it.
RUNTIME_INDEX = PROCESSED / "index.json"

LOCAL_BUILD = "needs the local build (data/processed rasters are not in git)"
NOT_PUBLISHED = "needs data/processed/index.json: run scripts/publish.py after scripts/build.py"
NO_MANIFEST = "no download manifest with cadastre files in this clone"  # tests/test_catalog.py, test_list_downloads.py

MARKERS = {
    "needs_rasters": f"reads untracked files under data/processed; skips with {LOCAL_BUILD!r}",
    "needs_index": "as needs_rasters, and also reads data/processed/index.json",
}


@dataclass(frozen=True)
class Allowed:
    count: int      # how many tests skip for this reason in a full run on a bare checkout
    why: str


#: The skips a CI run accepts, how many of each, and why each is acceptable. Any
#: other skip under SENSISAT_CI=1 fails, and so does any count other than the
#: recorded one (or none at all, where the cause is absent), so a new allowed skip
#: needs an edit here, beside its justification. Matching is exact.
ALLOWED_IN_CI = {
    LOCAL_BUILD: Allowed(18, (
        "build.py and publish.py write these files from about 13 GiB of downloads, and "
        "they are not committed. These tests check the published data itself (the "
        "rasters, their pixel size and bands, the pixel codes the page explains, the STAC items, index.json, and "
        "that the tracked sizes.json still describes them), which only changes when someone rebuilds, on a machine that "
        "holds the build, where they run.")),
    NO_MANIFEST: Allowed(2, (
        "data/raw/manifest.json is the local record of every file ever downloaded, and "
        "it is not committed. One half of the access-date check compares the cadastre's "
        "declared read date with it, so it can only run on a machine that fetched the "
        "cadastre. The other half, the published surfaces against that declared date, "
        "reads tracked files and runs everywhere. The same for docs/figures/data/downloads.csv: "
        "one test compares it with the files that are here, and another with what the code says.")),
}

#: Expected failures (xfail) a CI run accepts, in the same form. None today: an
#: xfail with `run=False`, or an imperative `pytest.xfail()`, never runs the test,
#: so it is a skip under another name.
ALLOWED_XFAILS_IN_CI: dict[str, Allowed] = {}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Turn the markers into ordinary `skipif` marks, checked in this order.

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
# Rule 3: every skip and xfail counted; refused in CI unless allowed, and in a gate
# ---------------------------------------------------------------------------

def _flag(name: str) -> bool:
    """An on/off setting from the environment: "1" on, "0" or unset off, anything
    else an error. `SENSISAT_CI: true` in a workflow arrives as "true"; reading
    that as off would switch strictness off without a word."""
    value = os.environ.get(name, "")
    if value not in ("", "0", "1"):
        raise pytest.UsageError(f"{name} must be 1, 0 or unset, not {value!r} (see tests/conftest.py)")
    return value == "1"


class _Run:
    """What this run has seen. One per process: a child pytest keeps its own."""

    ci = False
    no_skips = False
    accepted: Counter[tuple[str, str]] = Counter()   # (kind, reason) -> tests
    refused: Counter[tuple[str, str]] = Counter()
    deselected = 0
    count_problems: list[str] = []
    gate_problems: list[str] = []
    counts_checked = False


def _mode() -> str:
    if _Run.no_skips:
        return "SENSISAT_NO_SKIPS=1, a gate: every skip and xfail fails"
    if _Run.ci:
        return "SENSISAT_CI=1: only the allowed skips, in their recorded numbers"
    return "local: reported, not refused"


def _skip_reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    """The text given to `pytest.skip()` or to `skipif(reason=...)`.

    pytest stores a skip as `(path, line, "Skipped: <reason>")`. Anything else is
    returned whole, so it still appears in the summary.
    """
    longrepr = report.longrepr
    if isinstance(longrepr, tuple) and len(longrepr) == 3:
        return str(longrepr[2]).removeprefix("Skipped: ")
    return str(longrepr)


def _classify(report: pytest.TestReport | pytest.CollectReport) -> tuple[str, str] | None:
    """("skip", reason) or ("xfail", reason) for a test that did not run as a pass
    or a failure; None otherwise. An xfail that passed (XPASS) is a failure already,
    because xfail_strict is on."""
    if not report.skipped:
        return None
    if hasattr(report, "wasxfail"):
        return "xfail", report.wasxfail or "(no reason given)"
    return "skip", _skip_reason(report)


def _judge(report: pytest.TestReport | pytest.CollectReport) -> None:
    kind_reason = _classify(report)
    if kind_reason is None:
        return
    kind, reason = kind_reason
    allowed = ALLOWED_IN_CI if kind == "skip" else ALLOWED_XFAILS_IN_CI
    if _Run.no_skips:
        why = ("SENSISAT_NO_SKIPS=1: this run is a gate, and a gate that could not run a "
               "check has not passed it.")
    elif _Run.ci and reason not in allowed:
        list_name = "ALLOWED_IN_CI" if kind == "skip" else "ALLOWED_XFAILS_IN_CI"
        why = (f"SENSISAT_CI=1: the reason is not in {list_name} in tests/conftest.py. "
               f"Make the test run in CI, or add this exact reason there, saying why.")
    else:
        _Run.accepted[kind_reason] += 1
        return
    _Run.refused[kind_reason] += 1
    report.outcome = "failed"
    if hasattr(report, "wasxfail"):
        del report.wasxfail                      # so it is reported as the failure it now is
    report.longrepr = (f"{'skipped' if kind == 'skip' else 'expected to fail (xfail)'}, which "
                       f"this run refuses:\n    {reason}\n{why}\n"
                       f"A skipped check is not a passed check (CLAUDE.md #11).")


def _full_run(config: pytest.Config) -> bool:
    """Did this run select the whole suite? The recorded counts only hold then."""
    return (config.args_source == pytest.Config.ArgsSource.TESTPATHS
            and not config.option.keyword and not config.option.markexpr
            and not _Run.deselected)


def _check_counts(config: pytest.Config) -> None:
    if not (_Run.ci and not _Run.no_skips and _full_run(config)):
        return
    _Run.counts_checked = True
    for kind, allowed in (("skip", ALLOWED_IN_CI), ("xfail", ALLOWED_XFAILS_IN_CI)):
        seen = {reason: n for (k, reason), n in _Run.accepted.items() if k == kind}
        for reason, rule in allowed.items():
            # None is right where the cause is absent: a machine with the build, or
            # with a download manifest, runs those tests. Any other number must be
            # exactly the recorded one.
            if seen.get(reason, 0) not in (0, rule.count):
                _Run.count_problems.append(
                    f"{seen[reason]} {kind}s for {reason!r}, but {rule.count} are recorded in "
                    f"tests/conftest.py: change the count there, on purpose, next to its reason")


def _check_gate_selection(config: pytest.Config) -> None:
    """A gate runs everything it was pointed at. Deselecting a test (`--deselect`,
    `-k`, `-m`, perhaps arriving through PYTEST_ADDOPTS) leaves its check unrun
    as surely as a skip does, so under SENSISAT_NO_SKIPS it fails the run too."""
    if not _Run.no_skips:
        return
    if _Run.deselected:
        n = _Run.deselected
        _Run.gate_problems.append(f"{n} test{'s were' if n != 1 else ' was'} deselected (--deselect, "
                                  f"-k or -m, perhaps through PYTEST_ADDOPTS)")
    for flag, value in (("-k", config.option.keyword), ("-m", config.option.markexpr)):
        if value:
            _Run.gate_problems.append(f"{flag} {value!r} is set")


def _session_problems() -> list[str]:
    """What fails the run as a whole rather than one test."""
    outside = [f"network use {where}: {what}" for where, what in _Net.attempts if where == OUTSIDE_A_TEST]
    gate = [f"{p}: a gate (SENSISAT_NO_SKIPS=1) must run its whole selection" for p in _Run.gate_problems]
    return _Run.count_problems + gate + outside


# ---------------------------------------------------------------------------
# Rule 1: no network, for the whole session
# ---------------------------------------------------------------------------

OUTSIDE_A_TEST = "outside any test (import, collection, or session set-up or teardown)"
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


class NetworkBlocked(RuntimeError):
    """Raised instead of reaching another machine."""


class _Net:
    where = OUTSIDE_A_TEST                       # the test running now, by node id
    attempts: list[tuple[str, str]] = []         # (where, what)
    reported = 0                                 # attempts already turned into a failure
    patch: pytest.MonkeyPatch | None = None


def _is_local(host) -> bool:
    """True for this machine: loopback names and addresses, the unspecified address,
    and Unix-domain sockets.

    The unspecified address (0.0.0.0, ::) is allowed on purpose: as a destination
    the kernel delivers it to this machine (checked on macOS; Linux does the same),
    and as a lookup it means "bind here". Neither sends anything away.
    """
    if host is None:
        return True                              # a Unix socket path, or a local bind
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    host = str(host).strip("[]")
    if host in ("", "localhost") or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False                             # a name: resolving it is already traffic
    mapped = getattr(ip, "ipv4_mapped", None)    # ::ffff:127.0.0.1 is IPv4 loopback
    return ip.is_loopback or ip.is_unspecified or bool(mapped and (mapped.is_loopback or mapped.is_unspecified))


def _host_of(address):
    # An AF_INET or AF_INET6 address is (host, port, ...); an AF_UNIX one is a path.
    return address[0] if isinstance(address, tuple) else None


def _refuse(what: str):
    _Net.attempts.append((_Net.where, what))
    raise NetworkBlocked(f"tests must not use the network: {what} (see rule 1 in tests/conftest.py)")


def _block_the_network() -> pytest.MonkeyPatch:
    patch = pytest.MonkeyPatch()
    for var in PROXY_VARIABLES:
        patch.delenv(var, raising=False)
    patch.setenv("NO_PROXY", "*")
    patch.setenv("no_proxy", "*")

    def lookup(name: str):
        real = getattr(socket, name)

        def guarded(host, *args, **kwargs):
            if not _is_local(host):
                _refuse(f"socket.{name}({host!r})")
            return real(host, *args, **kwargs)
        return guarded

    # Forward lookups, and the reverse one (an address to a name: gethostbyaddr, which
    # socket.getfqdn also goes through). Each is a query to a name server.
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        patch.setattr(socket, name, lookup(name))

    real_getnameinfo = socket.getnameinfo

    def getnameinfo(sockaddr, flags):
        # The other reverse lookup: it takes a socket address, (host, port, ...).
        if not _is_local(_host_of(sockaddr)):
            _refuse(f"socket.getnameinfo({sockaddr!r})")
        return real_getnameinfo(sockaddr, flags)

    patch.setattr(socket, "getnameinfo", getnameinfo)

    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_sendto = socket.socket.sendto

    def connect(self, address):
        if not _is_local(_host_of(address)):
            _refuse(f"socket.connect({address!r})")
        return real_connect(self, address)

    def connect_ex(self, address):
        if not _is_local(_host_of(address)):
            _refuse(f"socket.connect_ex({address!r})")
        return real_connect_ex(self, address)

    def sendto(self, data, *flags_and_address):
        # sendto(data, address) or sendto(data, flags, address): a datagram needs no connect.
        if flags_and_address and not _is_local(_host_of(flags_and_address[-1])):
            _refuse(f"socket.sendto(..., {flags_and_address[-1]!r})")
        return real_sendto(self, data, *flags_and_address)

    patch.setattr(socket.socket, "connect", connect)
    patch.setattr(socket.socket, "connect_ex", connect_ex)
    patch.setattr(socket.socket, "sendto", sendto)
    return patch


def _network_failure_for(nodeid: str) -> str | None:
    """The attempts this test made that have not failed anything yet, as a message.

    Recorded as well as refused, because several callers catch broad exceptions on
    purpose (the negative control gate turns any error into a failed gate), so the
    exception alone could be absorbed and the test could still pass.
    """
    new = [what for where, what in _Net.attempts[_Net.reported:] if where == nodeid]
    _Net.reported = len(_Net.attempts)
    return ("the test tried to use the network:\n  " + "\n  ".join(new)) if new else None


# ---------------------------------------------------------------------------
# The hooks that apply the three rules
# ---------------------------------------------------------------------------

def pytest_configure(config: pytest.Config) -> None:
    _Net.patch = _block_the_network()            # first, before any test module is imported
    for name, text in MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {text}")
    _Run.ci, _Run.no_skips = _flag("SENSISAT_CI"), _flag("SENSISAT_NO_SKIPS")


def pytest_unconfigure(config: pytest.Config) -> None:
    if _Net.patch is not None:
        _Net.patch.undo()
        _Net.patch = None
    # The run-level failures, once more as the very last line: pytest's own summary
    # line above it counts only tests, so it can read "215 passed" on a failed run.
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None and (problems := _session_problems()):
        reporter.write_sep("=", f"FAILED by tests/conftest.py: {len(problems)} run-level "
                                f"problem{'s' if len(problems) > 1 else ''}, listed above", red=True)


def pytest_deselected(items: list[pytest.Item]) -> None:
    _Run.deselected += len(items)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    _Net.where = item.nodeid
    try:
        return (yield)
    finally:
        _Net.where = OUTSIDE_A_TEST


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    report = yield
    _judge(report)
    if call.when == "teardown" and (message := _network_failure_for(item.nodeid)):
        report.outcome = "failed"
        report.longrepr = message
    return report


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector: pytest.Collector):
    """The same rules for a whole module skipped at import (`pytest.importorskip`)."""
    report = yield
    _judge(report)
    return report


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    _check_counts(session.config)
    _check_gate_selection(session.config)
    if _session_problems():
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus: int, config: pytest.Config) -> None:
    write = terminalreporter.write_line
    terminalreporter.section(f"skips and expected failures, by reason ({_mode()})")
    if not _Run.accepted and not _Run.refused:
        write("none")
    for (kind, reason), n in sorted(_Run.accepted.items()):
        allowed = ALLOWED_IN_CI if kind == "skip" else ALLOWED_XFAILS_IN_CI
        verdict = "allowed in CI" if reason in allowed else "NOT allowed in CI"
        noun = {"skip": "skipped", "xfail": "expected to fail (xfail)"}[kind]
        write(f"{n} {'test' if n == 1 else 'tests'} {noun}: {reason}  [{verdict}]")
    for (kind, reason), n in sorted(_Run.refused.items()):
        write(f"{n} {'test' if n == 1 else 'tests'} FAILED for a refused {kind}: {reason}", red=True)
    if _Run.counts_checked and not _Run.count_problems:
        write("every allowed reason accounts for its recorded number of tests, or none")
    elif _Run.ci and not _Run.no_skips and not _Run.counts_checked:
        write("counts per reason not checked: this run selected part of the suite")
    # Said on every run: with no Spanish page the translation check passes having checked
    # nothing, which must not look like a check that passed (CLAUDE.md #11).
    # Whatever is wrong there fails its own test; it must not break this summary.
    try:
        from sensisat.translation import check
        write(f"translation check: {check().summary}")
    except Exception as err:
        write(f"translation check: could not run ({type(err).__name__}: {err})", red=True)
    for problem in _session_problems():
        write(f"FAIL: {problem}", red=True)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def _toy_files(tmp_path_factory: pytest.TempPathFactory):
    """The files of the toy archipelago, made once a session. Tests get a copy: `toy`."""
    from toy.make import make

    return make(tmp_path_factory.mktemp("toy"))


@pytest.fixture(autouse=True)
def _islands_as_they_were():
    """Around every test, and so outside `monkeypatch`, whose own repairs come first."""
    from toy.install import islands_as_they_were

    with islands_as_they_were():
        yield


@pytest.fixture
def toy(_toy_files, tmp_path, monkeypatch: pytest.MonkeyPatch):
    """The package at work on three invented islands (tests/toy): `raw`, `zones` and `processed`
    are its folders, `figures` is where the scripts write their evidence, `server` answers for
    every producer, `clock` is the time it waits by, and `run` runs a script."""
    from toy.install import installed

    with installed(_toy_files, tmp_path, monkeypatch) as islands:
        yield islands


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
