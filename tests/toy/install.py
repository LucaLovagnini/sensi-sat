"""Points the whole package at a toy archipelago, for one test."""

from __future__ import annotations

import importlib
import pkgutil
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

import sensisat
from sensisat.config import DATA, FIGURES, ISLAND_AREA_KM2, ISLAND_BBOX, ROOT

from .make import BOXES, LAND, Toy, km2
from .run_script import runner
from .server import Server


class Clock:
    """Time that passes only when somebody sleeps, so that no test waits for a polite pause."""

    def __init__(self) -> None:
        self.now, self.slept = 1_000_000.0, []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _our_modules() -> list:
    """Every module of the package, and the scripts that a test has imported."""
    for module in pkgutil.walk_packages(sensisat.__path__, "sensisat."):
        importlib.import_module(module.name)
    folders = (ROOT / "sensisat", ROOT / "scripts")
    return [m for m in list(sys.modules.values())
            if (file := getattr(m, "__file__", None)) and any(Path(file).is_relative_to(f) for f in folders)]


def clear_caches() -> None:
    """Forget what functions of ours remember (`functools.cache`): the real islands before a
    test on the toy, and the toy's after it."""
    for module in _our_modules():
        for value in list(vars(module).values()):
            if callable(getattr(value, "cache_clear", None)) and getattr(value, "__module__", None) == module.__name__:
                value.cache_clear()


def install(made: Toy, folder: Path, patch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A copy of the toy in `folder`, and the package working on it and on nothing else.

    A folder such as `config.RAW` is bound to its name in every module that imports it, and
    some modules make others from it. So every path under data/, in every module, is moved to
    the copy: a list of them would be out of date with the next module. So is every path under
    docs/figures, where the analysis scripts write the evidence that the documents cite: there
    it is an empty folder. The two tables of the islands are one dictionary each, shared by all
    modules, and are changed in place.
    """
    data = folder / "data"
    shutil.copytree(made.raw, data / "raw")
    for name in ("interim", "processed", "zones"):
        (data / name).mkdir()
    figures = folder / "figures"
    (figures / "data").mkdir(parents=True)
    for module in _our_modules():
        for name, value in list(vars(module).items()):
            for real, copy in ((DATA, data), (FIGURES, figures)):
                if isinstance(value, Path) and value.is_relative_to(real):
                    patch.setattr(module, name, copy / value.relative_to(real))

    for table, values in ((ISLAND_BBOX, BOXES), (ISLAND_AREA_KM2, {i: km2(i, LAND[i]) for i in BOXES})):
        for island in list(table):
            if island in values:
                patch.setitem(table, island, values[island])
            else:
                patch.delitem(table, island)

    from sensisat import zones
    from sensisat.datasets import cadastre, wsf_tracker

    patch.setattr(cadastre, "RECORD", data / "accepted.json")       # the real one is in git
    patch.setattr(wsf_tracker, "VALUES_SHA256", made.checksums)
    clear_caches()
    clock = Clock()
    patch.setattr(zones, "time", clock)
    patch.setitem(zones._LAST_CALL, "t", 0.0)

    server = Server(made.online)
    for method in ("get", "head", "post"):
        patch.setattr(requests, method, getattr(server, method))
    return SimpleNamespace(raw=data / "raw", zones=data / "zones", processed=data / "processed",
                           figures=figures, server=server, clock=clock, run=runner(figures, patch))
