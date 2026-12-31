"""Runs a script of `scripts/` on the toy archipelago, as if it had been started by hand."""

from __future__ import annotations

import contextlib
import io
import runpy
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from sensisat.config import ROOT


def runner(figures: Path, patch: pytest.MonkeyPatch) -> Callable[..., SimpleNamespace]:
    """`toy.run("analysis_01_totals.py", "--islands", "Lanzarote")`.

    Gives `said`, what the script printed; `names`, its variables and functions at the end; and
    `table("m0_totals.csv")`, a file of evidence it wrote. A script is read again from its file
    each time, so what it takes from `sensisat.config` is the toy's. Many of the analyses print
    "failed" and go on when a source cannot be read: look for that in `said`.
    """
    def run(script: str, *arguments: str) -> SimpleNamespace:
        patch.setattr(sys, "argv", [script, *arguments])
        patch.setattr(sys, "path", list(sys.path))            # the scripts add folders to it
        patch.setenv("MPLBACKEND", "Agg")                     # draw into a file, open no window
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            names = runpy.run_path(str(ROOT / "scripts" / script), run_name="__main__")
        return SimpleNamespace(said=said.getvalue(), names=SimpleNamespace(**names),
                               table=lambda name: pd.read_csv(figures / "data" / name))
    return run
