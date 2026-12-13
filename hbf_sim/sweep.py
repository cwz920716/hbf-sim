"""Sweeps: grids of configurations, run in parallel, written to CSV (plan section 6).

A sweep file names its bases (preset and model, with any overrides) and one or more
grids. Each grid is a Cartesian product of parameter lists, applied to every base.
``[reduced]`` holds a smaller version of the same sweep for CI.
"""

from __future__ import annotations

import csv
import itertools
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .config import RunConfig, load_toml, make_config
from .placeholders import UNCALIBRATED
from .token import run
from .transfer import run_transfer


def expand(spec: dict) -> list[dict]:
    """Every point of a sweep spec, as keyword dictionaries for one run each."""
    points = []
    for base in spec["bases"]:
        for grid in spec.get("grid", [{}]):
            keys = list(grid)
            for values in itertools.product(*(grid[k] for k in keys)):
                point = dict(base)
                point.update(dict(zip(keys, values)))
                points.append(point)
    seen, unique = set(), []
    for p in points:
        key = tuple(sorted((k, str(v)) for k, v in p.items()))
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def load_sweep(path: str | Path, reduced: bool = False) -> dict:
    spec = load_toml(path)
    if reduced and "reduced" in spec:
        red = spec["reduced"]
        spec = {**spec, **red}
    spec.setdefault("name", Path(path).stem)
    return spec


def _run_point(args) -> dict:
    point, tokens, moe_layers, do_cif, do_transfer = args
    point = dict(point)
    preset = point.pop("preset")
    model = point.pop("model")
    tokens = int(point.pop("tokens", tokens))
    moe_layers = point.pop("moe_layers", moe_layers)
    cfg = make_config(preset, model, **point)
    row: dict = {}
    if do_cif:
        row.update(run(cfg, tokens=tokens, moe_layers=moe_layers or None).row())
    if do_transfer:
        xr = run_transfer(cfg, tokens=1 if do_cif else tokens).row()
        if row:
            for k, v in xr.items():
                row.setdefault(k, v)
            row["ratio_vs_transfer"] = row["xfer_T_token_s"] / row["T_token_s"]
            row["ratio_vs_all_in_dram"] = row["T_token_s"] / row["all_in_dram_s"]
        else:
            row = xr
    row["status"] = UNCALIBRATED
    return row


def run_sweep(spec: dict, out: str | Path, workers: int | None = None,
              progress: bool = True) -> list[dict]:
    points = expand(spec)
    tokens = int(spec.get("tokens", 1))
    moe_layers = spec.get("moe_layers") or None
    do_cif = bool(spec.get("cif", True))
    do_transfer = bool(spec.get("transfer", False))
    jobs = [(p, tokens, moe_layers, do_cif, do_transfer) for p in points]
    workers = workers or max(1, (os.cpu_count() or 2))
    rows: list[dict] = []
    if progress:
        print(f"{spec['name']}: {len(jobs)} points on {workers} workers", flush=True)
    if workers == 1:
        for i, j in enumerate(jobs):
            rows.append(_run_point(j))
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for i, row in enumerate(ex.map(_run_point, jobs, chunksize=1)):
                rows.append(row)
                if progress and (i + 1) % max(1, len(jobs) // 10) == 0:
                    print(f"  {i + 1}/{len(jobs)}", flush=True)
    write_csv(rows, out)
    return rows


def write_csv(rows: list[dict], out: str | Path) -> None:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k, "")) for k in keys})


def _fmt(v):
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        return f"{v:.6g}"
    return v


def read_csv(path: str | Path) -> list[dict]:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            r[k] = _parse(v)
    return rows


def _parse(v: str):
    if v in ("True", "False"):
        return v == "True"
    try:
        if v.strip() == "":
            return math.nan
        f = float(v)
        return int(f) if f.is_integer() and "." not in v and "e" not in v.lower() else f
    except ValueError:
        return v


def config_of(row: dict) -> RunConfig:
    """Rebuild the configuration a CSV row came from."""
    from dataclasses import fields
    kw = {f.name: row[f.name] for f in fields(RunConfig) if f.name in row}
    return RunConfig(**kw)
