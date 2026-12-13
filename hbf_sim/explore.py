"""Exploratory: how far stacked changes go toward a token ten times faster than the baseline.

Asked for on 2026-12-13 (the user: "速度能不能提高一个数量级", then "跑组合扫描"). This is
exploration, not judging: nothing here feeds the exit criteria of plan section 4, and nothing
here starts the next phase. Every value it adds is a placeholder and uncalibrated
(``SPEED_PLACEHOLDERS``). Only the 1T K2 model is supported.

Levers (``Levers``), each stacked on a preset's baseline (placement P1, one token per pass):

- ``tR_us``: a lower sensing time, as on a low-latency SLC die. The datapath keeps
  ``t_mac = beta_p * tR``, so it speeds up with the die. With ``decoders = -1`` each die gets
  the fewest decoders that keep the decoder load kappa at or below ``KAPPA_TARGET``.
- ``die_point``: the read-optimized die (16 planes, 4 KB pages, 5 us, 32 GB of SLC).
- ``dies_x``: more dies for the same model, at a lower fill.
- ``planes_x``: more planes per die at the same capacity (a hypothetical die).
- ``dram_int4``: weights kept in DRAM at INT4 (4.5 bits per weight) instead of INT8.
- ``p2``: placement P2 for K2 (plan sections 2.3 and 5), approximated. The attention
  projections, the layer-0 FFN and the LM head move to flash in the routed experts' 4-bit
  format and are computed beside the planes as dense passes; each pass broadcasts its input
  to the dies and gathers its output at the main chip. The attention core over the KV cache
  and the routers stay on the main chip. MLA takes five passes per layer (``mla_passes``).
- ``m``, ``alpha``, ``draft_GB``, ``width``, ``routing``: speculative decoding, approximated
  as passes over ``m`` token positions (plan section 5: "senses the union of their experts
  once and uses each sensed page k times"). Each position routes independently; a pass
  senses the union of their experts once. A pass yields ``(1 - alpha**m) / (1 - alpha)``
  tokens on average. Weights and the KV cache are read once per pass, operations scale with
  ``m``, and vectors crossing the flash I/O scale with ``m``. A datapath of ``width`` tokens
  takes ``ceil(n / width)`` times ``t_mac`` for a page that ``n`` positions use (``width``
  0 means ``m``: an m-wide datapath). Drafting reads ``draft_GB`` from DRAM per draft token.
- ``io_lat_us``, ``io_GBps``: the flash vector I/O (0 keeps the baseline's).
"""

from __future__ import annotations

import itertools
import math
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from .config import RunConfig, make_config
from .flash import simulate_layer
from .formulas import kappa_cfg
from .layout import LayerPlan, _dealt_pages, build_plan, choose_experts, page_split, popularity
from .mainchip import Part, layer_parts, lm_head
from .models import ACT_BYTES
from .placeholders import UNCALIBRATED
from .token import flash_params, rng_streams

PRESETS = ("phone", "drone", "car")
KAPPA_TARGET = 0.4  # decoders per die are raised until kappa is at most this (placeholder)
INT4_DRAM_BYTES = 4.5 / 8  # INT4 with a 16-bit scale per 32 weights, as the routed experts

# New values this exploration rests on. All uncalibrated placeholders.
SPEED_PLACEHOLDERS: dict[str, str] = {
    "low_tR": "Sensing times below the die points' (3 to 10 us) stand for low-latency SLC "
              "dies; no part is cited.",
    "datapath_scales": "The datapath keeps t_mac = beta_p * tR (beta_p = 0.5), so at 3 us it "
                       "must compute a 16 KB page's ~29K INT4 weights in 1.5 us.",
    "decoders_scaled": f"Each die gets the fewest decoders that hold kappa at or below "
                       f"{KAPPA_TARGET} (the drone and car baselines run at about 0.38).",
    "more_dies": "More dies (lower fill) or more planes per die at the same capacity; die "
                 "counts are reported, not judged against what a device can hold.",
    "dram_int4": "Weights kept in DRAM at INT4 instead of INT8; model quality not measured.",
    "p2": "Placement P2 for K2 (attention projections, layer-0 FFN, LM head in flash at INT4, "
          "five dense passes per MLA layer, attention core and routers on the main chip); "
          "approximated with the layer model, quality not measured.",
    "spec": "Speculative decoding as passes over m positions: independent routing per "
            "position, acceptance alpha per draft token, draft cost as DRAM bytes per draft "
            "token, and an m-wide datapath unless width says otherwise.",
}


@dataclass(frozen=True)
class Levers:
    """Changes stacked on a preset's baseline; the defaults change nothing."""

    tR_us: float = 0.0  # 0: the die point's
    die_point: str = ""  # "": the preset's
    dies_x: float = 1.0  # dies for the same model, relative to the preset's fill
    planes_x: int = 1  # planes per die, relative to the die point's, at the same capacity
    dram_int4: bool = False
    p2: bool = False
    m: int = 1  # token positions per pass
    alpha: float = 0.8  # acceptance per draft token (used when m > 1)
    draft_GB: float = 0.0  # DRAM bytes read per draft token (0: free drafts)
    width: int = 0  # positions the datapath computes per page in t_mac; 0 means m
    routing: str = "uniform"
    zipf_s: float = 0.0
    io_lat_us: float = 0.0  # 0: the baseline's
    io_GBps: float = 0.0  # 0: the baseline's
    decoders: int = -1  # -1: scaled to hold kappa (KAPPA_TARGET); otherwise per die, as given

    def label(self) -> str:
        parts = []
        if self.tR_us:
            parts.append(f"tR {self.tR_us:g} us")
        if self.die_point:
            parts.append(f"{self.die_point} die")
        if self.dies_x != 1:
            parts.append(f"{self.dies_x:g}x dies")
        if self.planes_x != 1:
            parts.append(f"{self.planes_x}x planes")
        if self.dram_int4:
            parts.append("DRAM INT4")
        if self.p2:
            parts.append("P2")
        if self.m > 1:
            s = f"spec m={self.m} a={self.alpha:g}"
            if self.draft_GB:
                s += f" draft {self.draft_GB:g} GB"
            if self.width and self.width != self.m:
                s += f" width {self.width}"
            parts.append(s)
        if self.routing != "uniform":
            parts.append(f"{self.routing} {self.zipf_s:g}")
        if self.io_lat_us:
            parts.append(f"io {self.io_lat_us:g} us")
        if self.io_GBps:
            parts.append(f"io {self.io_GBps:g} GB/s")
        if self.decoders >= 0:
            parts.append(f"{self.decoders} decoders")
        return " + ".join(parts) or "baseline"


def tau(m: int, alpha: float) -> float:
    """Tokens a pass over m positions yields on average: the first is always kept, and each
    draft token is accepted with probability alpha while all before it were."""
    if m <= 1:
        return 1.0
    if alpha >= 1.0:
        return float(m)
    return (1.0 - alpha ** m) / (1.0 - alpha)


# -- placement P2 for K2: dense passes -------------------------------------------------------

@dataclass(frozen=True)
class DensePass:
    name: str
    mats: tuple[tuple[int, int], ...]  # (rows = outputs, columns = inputs) per matrix
    in_values: int  # values broadcast to the dies
    out_values: int  # values gathered at the main chip

    @property
    def params(self) -> int:
        return sum(r * c for r, c in self.mats)


def mla_passes(hidden=7168, heads=64, q_rank=1536, kv_rank=512, nope=128, rope=64,
               v_dim=128) -> list[DensePass]:
    """K2's MLA in decode, as dense passes. The attention core over the KV cache runs on the
    main chip between ``attn-uk`` and ``attn-uv``; norms and RoPE run on the main chip too."""
    return [
        DensePass("attn-in", ((q_rank, hidden), (kv_rank + rope, hidden)), hidden,
                  q_rank + kv_rank + rope),
        DensePass("attn-q", ((heads * (nope + rope), q_rank),), q_rank, heads * (nope + rope)),
        DensePass("attn-uk", ((heads * kv_rank, nope),), heads * nope, heads * kv_rank),
        DensePass("attn-uv", ((heads * v_dim, kv_rank),), heads * kv_rank, heads * v_dim),
        DensePass("attn-o", ((hidden, heads * v_dim),), heads * v_dim, hidden),
    ]


def _check_k2(cfg: RunConfig) -> None:
    shape = cfg.shape
    if not shape.name.startswith("k2"):
        raise ValueError("placement P2 is approximated for K2 only")
    if sum(p.params for p in mla_passes()) != shape.attn[0].params:
        raise AssertionError("the MLA passes do not add up to the model's attention")


def p2_flash_bytes(cfg: RunConfig) -> float:
    """Bytes P2 adds to flash: attention, layer-0 FFN and LM head in the routed format."""
    s = cfg.shape
    params = s.attn_params + s.n_dense * s.dense_ffn_params + s.embed_params
    return params * s.routed_format.bits / 8


def dense_plan(cfg: RunConfig, p: DensePass, bits: float, m: int, mult: float) -> LayerPlan:
    """One dense pass striped by output rows over all planes, like layout L1. Every page is
    known in advance, so every page may be sensed before the input arrives."""
    n_planes, page = cfg.n_planes, cfg.page_bytes
    pa = np.zeros((len(p.mats), n_planes), dtype=np.int64)
    off, active = 0, 0.0
    for i, (rows, cols) in enumerate(p.mats):
        rb = cols * bits / 8
        pa[i] = _dealt_pages(rows, rb, page, n_planes, off)
        off = (off + page_split(rows, rb, page, n_planes)[1]) % n_planes
        active += rows * rb
    na = pa.sum(axis=0)
    out = float(p.out_values * ACT_BYTES * m)
    return LayerPlan(n_planes, cfg.planes, [-1] * len(p.mats), pa, np.zeros_like(pa), False,
                     (out * na / na.sum()).tolist(), [0.0] * n_planes,
                     float(p.in_values * ACT_BYTES * m), 0.0, active,
                     mac_scale=None if mult == 1 else [float(mult)] * len(p.mats))


def ffn_plan(cfg: RunConfig, bits: float, m: int, mult: float) -> LayerPlan:
    """K2's layer-0 dense FFN in flash: one always-active expert of width 18,432."""
    s = cfg.shape
    n_planes, page = cfg.n_planes, cfg.page_bytes
    rb_a, rb_b = 2 * s.hidden * bits / 8, s.dense_ffn * bits / 8
    pa = _dealt_pages(s.dense_ffn, rb_a, page, n_planes, 0)[None, :]
    pb = _dealt_pages(s.hidden, rb_b, page, n_planes, 0)[None, :]
    na, nb = pa.sum(axis=0), pb.sum(axis=0)
    h, out = float(s.dense_ffn * ACT_BYTES * m), float(s.hidden * ACT_BYTES * m)
    return LayerPlan(n_planes, cfg.planes, [-1], pa, pb, False, (h * na / na.sum()).tolist(),
                     (out * nb / nb.sum()).tolist(), out, h,
                     s.dense_ffn * rb_a + s.hidden * rb_b,
                     mac_scale=None if mult == 1 else [float(mult)])


def moe_plan(cfg: RunConfig, rr: np.random.Generator, pop, m: int, width: int) -> LayerPlan:
    """An MoE layer for m positions: the union of their experts, sensed once. For m = 1 this
    is the layer ``token.run`` simulates, drawn from the same stream."""
    s = cfg.shape
    picks = [choose_experts(rr, s.n_experts, s.top_k, pop) for _ in range(m)]
    count = Counter(e for pick in picks for e in pick)
    chosen = picks[0] if m == 1 else list(count)
    plan = build_plan(cfg.sizes, cfg.dies, cfg.planes, cfg.page_bytes, cfg.layout, chosen,
                      cfg.l2_on_die_sums, cfg.l2_partial_bytes)
    if m > 1:
        plan.x_bytes *= m
        plan.h_bytes *= m
        plan.slice_a = [v * m for v in plan.slice_a]
        plan.slice_b = [v * m for v in plan.slice_b]
        w = width or m
        mult = [math.ceil(m / w)] + [math.ceil(count[e] / w) for e in chosen]
        if any(x != 1 for x in mult):
            plan.mac_scale = [float(x) for x in mult]
    return plan


# -- one configuration ----------------------------------------------------------------------

def scaled_decoders(cfg: RunConfig, target: float = KAPPA_TARGET) -> int:
    d = max(cfg.decoders, 1)
    while kappa_cfg(cfg.with_(decoders=d)) > target and d < 1024:
        d += 1
    return d


def configure(preset: str, lev: Levers, model: str = "k2") -> RunConfig:
    kw: dict = {}
    if lev.die_point:
        kw["die_point"] = lev.die_point
    if lev.tR_us:
        kw["tR_us"] = lev.tR_us
    if lev.dram_int4:
        kw["dram_format_bytes"] = INT4_DRAM_BYTES
    if lev.io_lat_us:
        kw["io_lat_us"] = lev.io_lat_us
    if lev.io_GBps:
        kw["io_GBps"] = lev.io_GBps
    if lev.routing != "uniform":
        kw["routing"], kw["zipf_s"] = lev.routing, lev.zipf_s
    cfg = make_config(preset, model, **kw)
    if lev.planes_x != 1:
        cfg = cfg.with_(planes=cfg.planes * lev.planes_x)
    fill = cfg.fill / lev.dies_x
    total = cfg.sizes.total_bytes + (p2_flash_bytes(cfg) if lev.p2 else 0.0)
    cfg = cfg.with_(fill=fill, n_dies=math.ceil(total / (cfg.capacity_bytes * fill) - 1e-9))
    return cfg.with_(decoders=lev.decoders if lev.decoders >= 0 else scaled_decoders(cfg))


def _scaled(part: Part, m: int) -> Part:
    return part if m == 1 else Part(part.name, part.dram_bytes, part.ops * m)


def simulate(cfg: RunConfig, lev: Levers, moe_layers: int | None = 6) -> dict:
    """One pass over m positions (one token when m = 1). Times are per pass; the row also
    gives them per token (divided by tau). With no levers the token time is token.run's."""
    s = cfg.shape
    m = lev.m
    fp = flash_params(cfg)
    rt, re_, rf, rr = rng_streams(cfg.seed)
    pop = popularity(s.n_experts, cfg.routing, cfg.zipf_s)
    bw, peak = cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12
    n_sim = moe_layers or s.n_moe
    scale = s.n_moe / n_sim
    bits = s.routed_format.bits
    w = lev.width or m
    acc = Counter()

    def layer(plan: LayerPlan, before: float, dense: bool) -> tuple[float, float]:
        lr = simulate_layer(plan, fp, before, rt, re_, rf)
        acc["pages"] += lr.pages
        acc["decodes"] += lr.decodes
        if not dense:
            return lr.flash, lr.io
        end = lr.t_h - fp.io_lat  # outputs gathered; the empty h transfer is not counted
        return lr.t_a - lr.t_x, (lr.t_x - lr.t_main) + (end - lr.t_a)

    main = cfg.embed_read_us * 1e-6
    dram = 0.0
    attn_flash = attn_io = other_flash = other_io = 0.0
    moe_flash = moe_io = 0.0
    moe_pages = 0
    if not lev.p2:
        mains = []
        for i in range(s.n_layers):
            parts = [_scaled(p, m) for p in layer_parts(cfg, i)]
            mains.append(sum(p.time(bw, peak) for p in parts))
            dram += sum(p.dram_bytes for p in parts)
        head = _scaled(lm_head(cfg), m)
        main += sum(mains) + head.time(bw, peak)
        dram += head.dram_bytes
        before_moe = mains
    else:
        _check_k2(cfg)
        a = s.attn[0]
        core = Part("attn-core", a.kv_bytes_per_ctx * cfg.context, a.ops_per_ctx * cfg.context * m)
        router = Part("router", s.router_params * cfg.dram_format_bytes,
                      2 * s.router_params * m)
        t_core, t_router = core.time(bw, peak), router.time(bw, peak)
        main += s.n_layers * t_core + s.n_moe * t_router
        dram += s.n_layers * core.dram_bytes + s.n_moe * router.dram_bytes
        mult = math.ceil(m / w)
        passes = mla_passes()
        plans = [dense_plan(cfg, p, bits, m, mult) for p in passes]
        p0 = acc["pages"]
        for _ in range(n_sim):  # every layer has the same MLA; scaled to all layers below
            for p, plan in zip(passes, plans):
                f, io = layer(plan, t_core if p.name == "attn-uv" else 0.0, True)
                attn_flash += f
                attn_io += io
        a_scale = s.n_layers / n_sim
        attn_flash *= a_scale
        attn_io *= a_scale
        attn_pages = (acc["pages"] - p0) * a_scale
        acc["pages"] = p0 + attn_pages
        for _ in range(s.n_dense):
            f, io = layer(ffn_plan(cfg, bits, m, mult), 0.0, False)
            other_flash += f
            other_io += io
        head = DensePass("lm-head", ((s.vocab, s.hidden),), s.hidden, s.vocab)
        f, io = layer(dense_plan(cfg, head, bits, m, mult), 0.0, True)
        other_flash += f
        other_io += io
        before_moe = [t_router] * s.n_layers
    p0 = acc["pages"]
    for j in range(n_sim):
        li = s.n_dense + (j % s.n_moe)
        f, io = layer(moe_plan(cfg, rr, pop, m, w), before_moe[li], False)
        moe_flash += f
        moe_io += io
    moe_pages = (acc["pages"] - p0) * scale
    acc["pages"] = p0 + moe_pages
    moe_flash *= scale
    moe_io *= scale
    draft = (m - 1) * lev.draft_GB * 1e9 / bw if m > 1 else 0.0
    flash = attn_flash + other_flash + moe_flash
    io = attn_io + other_io + moe_io
    t_pass = main + flash + io + draft
    tk = tau(m, lev.alpha)
    row = {f.name: getattr(lev, f.name) for f in fields(Levers)}
    row.update({
        "preset": cfg.preset, "model": cfg.model, "levers": lev.label(),
        "die_point_used": cfg.die_point, "tR_us_used": cfg.tR_us, "fill_used": cfg.fill,
        "dies": cfg.dies, "planes_per_die": cfg.planes, "planes": cfg.n_planes,
        "flash_TB": cfg.dies * cfg.capacity_bytes / 1e12,
        "page_bytes": cfg.page_bytes, "decoders_used": cfg.decoders,
        "kappa": kappa_cfg(cfg), "dram_format_bytes": cfg.dram_format_bytes,
        "plane_bw_GBps": cfg.n_planes * cfg.page_bytes / cfg.tR / 1e9,
        "moe_layers_simulated": n_sim, "tau": tk,
        "T_pass_s": t_pass, "T_token_s": t_pass / tk, "tokens_per_s": tk / t_pass,
        "main_s": main / tk, "flash_s": flash / tk, "io_s": io / tk, "draft_s": draft / tk,
        "moe_flash_s": moe_flash / tk, "moe_io_s": moe_io / tk,
        "attn_flash_s": attn_flash / tk, "attn_io_s": attn_io / tk,
        "other_flash_s": other_flash / tk, "other_io_s": other_io / tk,
        "dram_bytes_per_token": (dram + (m - 1) * lev.draft_GB * 1e9) / tk,
        "flash_bytes_sensed_per_token": acc["pages"] * cfg.page_bytes / tk,
        "moe_bytes_sensed_per_token": moe_pages * cfg.page_bytes / tk,
        "status": UNCALIBRATED,
    })
    return row


# -- the sweep ------------------------------------------------------------------------------

def factorial() -> list[Levers]:
    """Every combination of six levers, each at its strongest proposed setting."""
    out = []
    for tr, ro, dies, int4, p2, spec in itertools.product((0, 1), repeat=6):
        out.append(Levers(tR_us=3.0 if tr else 0.0, die_point="ro" if ro else "",
                          dies_x=2.0 if dies else 1.0, dram_int4=bool(int4), p2=bool(p2),
                          m=4 if spec else 1))
    return out


def refinements(best: Levers) -> list[Levers]:
    """Around one combination: grade the levers further and add the costs left out."""
    from dataclasses import replace
    out = [replace(best, dies_x=best.dies_x * 2), replace(best, planes_x=2),
           replace(best, io_lat_us=2.0), replace(best, io_GBps=32.0),
           replace(best, tR_us=5.0), replace(best, tR_us=10.0), replace(best, decoders=2)]
    if best.m > 1:
        out += [replace(best, m=2), replace(best, m=8), replace(best, alpha=0.6),
                replace(best, draft_GB=0.5), replace(best, width=1),
                replace(best, routing="zipf", zipf_s=1.0)]
    else:
        out += [replace(best, m=4), replace(best, m=4, routing="zipf", zipf_s=1.0)]
    return out


def _job(args) -> dict:
    preset, lev, moe_layers = args
    return simulate(configure(preset, lev), lev, moe_layers)


def run_many(jobs: list[tuple[str, Levers, int]], workers: int | None = None) -> list[dict]:
    workers = workers or max(1, os.cpu_count() or 2)
    if workers == 1:
        return [_job(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_job, jobs, chunksize=1))


def with_multiples(rows: list[dict]) -> list[dict]:
    base = {r["preset"]: r["T_token_s"] for r in rows if r["levers"] == "baseline"}
    for r in rows:
        r["speedup"] = base[r["preset"]] / r["T_token_s"]
        r["target_10x_s"] = base[r["preset"]] / 10
    return rows


def write_csv(rows: list[dict], path: str | Path) -> None:
    from .sweep import write_csv as _w
    _w(rows, path)


def report(rows: list[dict], top: int = 5) -> str:
    """Markdown: per preset, the fastest combinations, their split and the single levers."""
    lines = ["# Speed combinations toward 10x (exploratory; uncalibrated)", "",
             "Generated by `python -m hbf_sim explore`. Not judged against plan section 4. "
             "Times are per token: a pass over m positions divided by the tokens it yields. "
             "\"Main chip\" is the DRAM-bound part, \"flash\" the planes' sensing and "
             "arithmetic, \"I/O\" the vectors between the main chip and the dies. "
             "\"SLC TB\" is the dies' capacity in SLC mode. Every new value is a placeholder:",
             ""]
    for k, v in SPEED_PLACEHOLDERS.items():
        lines.append(f"- `{k}`: {v}")
    for preset in PRESETS:
        rs = [r for r in rows if r["preset"] == preset]
        if not rs:
            continue
        base = next(r for r in rs if r["levers"] == "baseline")
        fac = [r for r in rs if _in_factorial(r)]
        lines += ["", f"## {preset}", "",
                  f"Baseline {base['T_token_s'] * 1e3:.1f} ms per token (main chip "
                  f"{base['main_s'] * 1e3:.1f}, flash {base['flash_s'] * 1e3:.1f}, I/O "
                  f"{base['io_s'] * 1e3:.1f} ms; {base['dies']} dies); 10x is "
                  f"{base['T_token_s'] * 1e2:.1f} ms."]
        groups = [
            ("Fastest of all runs", rs, top),
            ("Fastest without speculative decoding", [r for r in rs if r["m"] == 1], 3),
            ("Fastest without more dies or planes", [r for r in rs if r["dies_x"] == 1
                                                     and r["planes_x"] == 1], 3),
            ("Single levers", [r for r in fac if _n_levers(r) == 1], 6),
            ("Around the fastest combinations (further levers and the costs left out)",
             [r for r in rs if not _in_factorial(r)], 40),
        ]
        for title, sel, n in groups:
            if sel:
                lines += ["", f"{title}:", ""]
                lines += _table(sorted(sel, key=lambda r: r["T_token_s"])[:n])
    return "\n".join(lines) + "\n"


def _in_factorial(r: dict) -> bool:
    return (r["dies_x"] in (1, 2) and r["planes_x"] == 1 and r["tR_us"] in (0, 3)
            and r["die_point"] in ("", "ro") and r["m"] in (1, 4) and r["alpha"] == 0.8
            and not r["draft_GB"] and not r["width"] and r["routing"] == "uniform"
            and not r["io_lat_us"] and not r["io_GBps"] and r["decoders"] == -1)


def _n_levers(r: dict) -> int:
    return 0 if r["levers"] == "baseline" else r["levers"].count(" + ") + 1


def _table(rs: list[dict]) -> list[str]:
    out = ["| Levers | ms per token | x baseline | main chip | flash | I/O | draft | "
           "dies x planes | SLC TB | decoders |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rs:
        out.append(f"| {r['levers']} | {r['T_token_s'] * 1e3:.1f} | {r['speedup']:.2f} | "
                   f"{r['main_s'] * 1e3:.1f} | {r['flash_s'] * 1e3:.1f} | {r['io_s'] * 1e3:.1f} | "
                   f"{r['draft_s'] * 1e3:.1f} | {r['dies']} x {r['planes_per_die']} | "
                   f"{r['flash_TB']:.2f} | {r['decoders_used']} |")
    return out


def explore(out_dir: str | Path, presets_: tuple[str, ...] = PRESETS, moe_layers: int = 6,
            workers: int | None = None, reduced: bool = False) -> list[dict]:
    """The factorial on every preset, then refinements around each preset's fastest
    combination and its fastest without speculative decoding."""
    out_dir = Path(out_dir)
    combos = factorial()
    if reduced:
        combos = [Levers(), Levers(tR_us=3.0, p2=True, m=2)]
    jobs = [(p, lev, moe_layers) for p in presets_ for lev in combos]
    rows = with_multiples(run_many(jobs, workers))
    if not reduced:
        extra = []
        for p in presets_:
            rs = sorted((r for r in rows if r["preset"] == p), key=lambda r: r["T_token_s"])
            seeds = [rs[0], next(r for r in rs if r["m"] == 1)]
            for r in seeds:
                lev = Levers(**{f.name: r[f.name] for f in fields(Levers)})
                extra += [(p, x, moe_layers) for x in refinements(lev)]
        seen = {(p, lev) for p, lev, _ in jobs}
        extra = [j for j in extra if (j[0], j[1]) not in seen]
        extra = list(dict.fromkeys(extra))
        rows = with_multiples(rows + run_many(extra, workers))
    write_csv(rows, out_dir / "speed_combos.csv")
    (out_dir / "speed_combos.md").write_text(report(rows))
    return rows
