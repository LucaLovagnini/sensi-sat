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


def forget_scripts(known: set[str]) -> None:
    """Drop the modules of scripts/ that were not `known` before. One that was imported on the toy
    holds the toy's folders, and the next test would get it instead of reading it again."""
    for name in set(sys.modules) - known:
        file = getattr(sys.modules[name], "__file__", None)
        if file and Path(file).is_relative_to(ROOT / "scripts"):
            del sys.modules[name]


def runner(figures: Path, patch: pytest.MonkeyPatch) -> Callable[..., SimpleNamespace]:
    """`toy.run("analysis_01_totals.py", "--islands", "Lanzarote")`.

    Gives `said`, what the script printed; `names`, its variables and functions at the end; and
    `table("m0_totals.csv")`, a file of evidence it wrote. A script is read again from its file
    each time, so what it takes from `sensisat.config` is the toy's. Many of the analyses print
    "failed" and go on when a source cannot be read: look for that in `said`. A script that
    ends with an error raises SystemExit here too; one that ends with `SystemExit(0)` gives no
    `names`, because Python keeps none.
    """
    def run(script: str, *arguments: str) -> SimpleNamespace:
        patch.setattr(sys, "argv", [script, *arguments])
        patch.setattr(sys, "path", list(sys.path))            # the scripts add folders to it
        patch.setenv("MPLBACKEND", "Agg")                     # draw into a file, open no window
        said, known = io.StringIO(), set(sys.modules)
        with contextlib.redirect_stdout(said):
            try:
                names = runpy.run_path(str(ROOT / "scripts" / script), run_name="__main__")
            except SystemExit as stop:                        # `raise SystemExit(main())`
                if stop.code:
                    print(said.getvalue(), file=sys.stderr)      # or the reason would be lost
                    raise
                names = {}
            except Exception:
                print(said.getvalue(), file=sys.stderr)
                raise
            finally:
                forget_scripts(known)
        return SimpleNamespace(said=said.getvalue(), names=SimpleNamespace(**names),
                               table=lambda name: pd.read_csv(figures / "data" / name))
    return run
