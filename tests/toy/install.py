"""Points the whole package at a toy archipelago, for one test."""

from __future__ import annotations

import importlib
import pkgutil
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import FunctionType, SimpleNamespace

import pytest
import requests

import sensisat
from sensisat.config import DATA, FIGURES, ISLAND_AREA_KM2, ISLAND_BBOX, ROOT

from .guard import only_its_own_folder
from .make import BOXES, LAND, Toy, km2
from .run_script import forget_scripts, runner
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


@contextmanager
def islands_as_they_were():
    """Both tables of the islands at the end as at the start, in the same order too: emptied and
    filled again. `monkeypatch` alone would put a name that it had taken away at the end."""
    tables = [(table, dict(table)) for table in (ISLAND_BBOX, ISLAND_AREA_KM2)]
    try:
        yield
    finally:
        for table, real in tables:
            if list(table.items()) != list(real.items()):
                table.clear()
                table.update(real)


@contextmanager
def installed(made: Toy, folder: Path, patch: pytest.MonkeyPatch):
    """`install`, and at the end nothing left of it. `patch` puts its own part back itself, and
    the tables come back after that: `islands_as_they_were`, around every test in conftest.py."""
    known = set(sys.modules)
    try:
        toy = install(made, folder, patch)
        with only_its_own_folder(folder) as toy.refused:
            yield toy
    finally:
        forget_scripts(known)
        clear_caches()


def _moved(value, moves: list[tuple[Path, Path]]):
    """A path under one of the real folders, in the toy's; anything else as it is."""
    for real, copy in moves:
        if isinstance(value, Path) and value.is_relative_to(real):
            return copy / value.relative_to(real)
    return value


def install(made: Toy, folder: Path, patch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A copy of the toy in `folder`, and the package working on it and on nothing else.

    A folder such as `config.RAW` is bound to its name in every module that imports it, and
    some modules make others from it. So every path under data/, in every module, is moved to
    the copy: a list of them would be out of date with the next module. So is every path under
    docs/figures, where the analysis scripts write the evidence that the documents cite: there
    it is an empty folder. So is a path that a function has as the default of an argument, which
    Python keeps with the function. The two tables of the islands are one dictionary each, shared by all
    modules, and are changed in place.
    """
    data = folder / "data"
    shutil.copytree(made.raw, data / "raw")
    for name in ("interim", "processed", "zones"):
        (data / name).mkdir()
    figures = folder / "figures"
    (figures / "data").mkdir(parents=True)
    moves = [(DATA, data), (FIGURES, figures)]
    for module in _our_modules():
        for name, value in list(vars(module).items()):
            if (moved := _moved(value, moves)) is not value:
                patch.setattr(module, name, moved)
            if isinstance(value, FunctionType) and value.__module__ == module.__name__:
                if value.__defaults__ != (now := tuple(_moved(v, moves) for v in value.__defaults__ or ())):
                    patch.setattr(value, "__defaults__", now or None)
                if value.__kwdefaults__ and value.__kwdefaults__ != (
                        by_name := {k: _moved(v, moves) for k, v in value.__kwdefaults__.items()}):
                    patch.setattr(value, "__kwdefaults__", by_name)

    for table, values in ((ISLAND_BBOX, BOXES), (ISLAND_AREA_KM2, {i: km2(i, LAND[i]) for i in BOXES})):
        table.clear()
        table.update(values)

    from sensisat import zones
    from sensisat.datasets import cadastre, wsf_tracker

    patch.setattr(cadastre, "RECORD", data / "accepted.json")       # the real one is in git
    patch.setattr(wsf_tracker, "VALUES_SHA256", made.checksums)
    clear_caches()
    clock = Clock()
    patch.setattr(zones, "time", clock)
    patch.setitem(zones._LAST_CALL, "t", 0.0)

    # What code of ours puts in the system's temporary folder comes here too (guard.py).
    (folder / "temporary").mkdir()
    patch.setattr(tempfile, "tempdir", str(folder / "temporary"))
    # matplotlib writes a list of the fonts beside its settings, in the home folder, the first time.
    patch.setenv("MPLCONFIGDIR", str(folder / "matplotlib"))

    server = Server(made.online)
    for method in ("get", "head", "post"):
        patch.setattr(requests, method, getattr(server, method))
    return SimpleNamespace(raw=data / "raw", zones=data / "zones", processed=data / "processed",
                           figures=figures, server=server, clock=clock, run=runner(figures, patch))
