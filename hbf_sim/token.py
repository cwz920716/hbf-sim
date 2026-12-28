"""One decoded token on one device (plan sections 2.6 and 5).

A token reads its embedding row from ordinary flash, then runs every layer: the main
chip's part from DRAM, and for an MoE layer the flash part (``flash.simulate_layer``)
with its vector I/O. The LM head ends the token. Layers are independent given the
configuration, so ``moe_layers`` may simulate fewer MoE layers than the model has and
scale the flash part; percentiles are reported only when whole tokens are simulated.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

import numpy as np

from .config import RunConfig
from .flash import VARIANTS, FlashParams, StateTiming, simulate_layer
from .formulas import code_model, dram_bytes, flash_formula, kappa_cfg
from .layout import build_plan, choose_experts, popularity
from .mainchip import lm_head_time, main_times


def flash_params(cfg: RunConfig) -> FlashParams:
    code = code_model(cfg) if cfg.rber > 0 else None
    cap = max(1, int(round(cfg.sense_cap * cfg.planes)))
    io_bw = cfg.io_GBps * 1e9 if cfg.io_GBps > 0 else math.inf
    state = None
    if cfg.read_timing == "state":
        state = StateTiming(cfg.t_wl_us * 1e-6, cfg.t_blk_us * 1e-6, cfg.t_cmd_us * 1e-6,
                            cfg.strings_per_wl, cfg.pages_per_block, cfg.state_layout)
    elif cfg.read_timing != "fixed":
        raise ValueError(f"read_timing {cfg.read_timing!r}")
    t_mac = cfg.t_mac_us * 1e-6 if cfg.t_mac_us > 0 else cfg.beta_p * cfg.tR
    return FlashParams(
        tR=cfg.tR, tR_cv=cfg.tR_cv, latches=cfg.latches, cap=cap, t_mac=t_mac,
        io_bw=io_bw, io_lat=cfg.io_lat_us * 1e-6, variant=VARIANTS[cfg.ecc_variant], code=code,
        decoders=cfg.decoders, t_dec=cfg.t_dec_us * 1e-6, t_ctrl=cfg.t_ctrl_us * 1e-6,
        prediction=cfg.routing_prediction, state=state)


def rng_streams(seed: int) -> list[np.random.Generator]:
    """Separate streams for tR, bit errors, re-senses and fix-ups, and routing, so that
    turning errors on or off leaves the sensing times and the routing unchanged."""
    return [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(4)]


@dataclass
class RunResult:
    cfg: RunConfig
    tokens: int
    moe_layers_simulated: int
    token_times: list[float] = field(default_factory=list)
    flash: list[float] = field(default_factory=list)  # per token, scaled
    io: list[float] = field(default_factory=list)
    t_main: float = 0.0  # per token, exact
    etas: list[float] = field(default_factory=list)
    eta_a: list[float] = field(default_factory=list)
    eta_b: list[float] = field(default_factory=list)
    h_round_trip: list[float] = field(default_factory=list)  # last phase-A end to h at the planes
    counts: dict = field(default_factory=dict)  # summed over simulated layers
    pages_planned: int = 0
    io_bytes: float = 0.0

    @property
    def whole_tokens(self) -> bool:
        return self.moe_layers_simulated == self.cfg.shape.n_moe

    @property
    def mean_token(self) -> float:
        return statistics.fmean(self.token_times)

    @property
    def mean_flash(self) -> float:
        return statistics.fmean(self.flash)

    @property
    def mean_io(self) -> float:
        return statistics.fmean(self.io)

    def percentile(self, q: float) -> float:
        if not self.whole_tokens or len(self.token_times) < 2:
            return math.nan
        return float(np.percentile(self.token_times, q))

    def row(self) -> dict:
        cfg = self.cfg
        ff = flash_formula(cfg)
        n_layers = self.tokens * self.moe_layers_simulated
        per_tok = cfg.shape.n_moe / n_layers  # from summed layer counts to per token
        c = self.counts
        bits = cfg.shape.routed_format.bits
        fix_weights = c.get("fixups", 0) * cfg.page_bytes * 8 / bits
        row = cfg.as_row()
        row.update({
            "tokens": self.tokens,
            "moe_layers_simulated": self.moe_layers_simulated,
            "T_token_s": self.mean_token,
            "tokens_per_s": 1.0 / self.mean_token,
            "p50_s": self.percentile(50),
            "p99_s": self.percentile(99),
            "T_main_s": self.t_main,
            "T_io_s": self.mean_io,
            "T_flash_s": self.mean_flash,
            "dram_share": self.t_main / self.mean_token,
            "T_flash_formula_s": ff["T_flash_formula_s"],
            "T_sweep_s": ff["T_sweep_s"],
            "f_active": ff["f_active"],
            "rho": self.mean_flash / ff["T_flash_formula_s"] if ff["T_flash_formula_s"] else math.nan,
            "W": ff["W"],
            "W_sim": self.pages_planned / n_layers / cfg.n_planes,
            "eta_mean": statistics.fmean(self.etas),
            "eta_max": max(self.etas),
            "eta_a_mean": statistics.fmean(self.eta_a),
            "eta_b_mean": statistics.fmean(self.eta_b),
            "h_round_trip_us": statistics.fmean(self.h_round_trip) * 1e6,
            "kappa": kappa_cfg(cfg),
            "plane_bw_GBps": ff["plane_bw_GBps"],
            "fill_used": ff["fill_used"],
            "pages_per_token": c.get("pages", 0) * per_tok,
            "mac_weights_per_token": cfg.sizes.active_weights_per_token + fix_weights * per_tok,
            "dram_bytes_per_token": dram_bytes(cfg),
            "flash_io_bytes_per_token": self.io_bytes * per_tok,
            "decodes_per_token": c.get("decodes", 0) * per_tok,
            "uncorrectable_per_token": c.get("uncorrectable", 0) * per_tok,
            "resenses_per_token": c.get("resenses", 0) * per_tok,
            "fixups_per_token": c.get("fixups", 0) * per_tok,
            "scale_cw_errors_per_token": c.get("scale_cw", 0) * per_tok,
        })
        return row


def run(cfg: RunConfig, tokens: int = 1, moe_layers: int | None = None) -> RunResult:
    """Simulate `tokens` tokens; each simulates `moe_layers` MoE layers (default: all)."""
    m = cfg.shape
    sizes = cfg.sizes
    fp = flash_params(cfg)
    rt, re_, rf, rr = rng_streams(cfg.seed)
    mains = main_times(cfg)
    t_main = cfg.embed_read_us * 1e-6 + sum(mains) + lm_head_time(cfg)
    n_sim = moe_layers or m.n_moe
    scale = m.n_moe / n_sim
    pop = popularity(m.n_experts, cfg.routing, cfg.zipf_s)
    res = RunResult(cfg, tokens, n_sim, t_main=t_main)
    counts = {"pages": 0, "resenses": 0, "fixups": 0, "decodes": 0, "uncorrectable": 0,
              "scale_cw": 0}
    for _ in range(tokens):
        flash = io = 0.0
        for j in range(n_sim):
            layer = m.n_dense + (j % m.n_moe)
            chosen = choose_experts(rr, m.n_experts, m.top_k, pop)
            plan = build_plan(sizes, cfg.dies, cfg.planes, cfg.page_bytes, cfg.layout, chosen,
                              cfg.l2_on_die_sums, cfg.l2_partial_bytes)
            lr = simulate_layer(plan, fp, mains[layer], rt, re_, rf)
            flash += lr.flash
            io += lr.io
            res.etas.append(plan.eta)
            pa, pb = plan.pages_a.sum(axis=0), plan.pages_b.sum(axis=0)
            res.eta_a.append(float(pa.max() / pa.mean()))
            res.eta_b.append(float(pb.max() / pb.mean()) if pb.mean() > 0 else 1.0)
            res.h_round_trip.append(lr.t_h - lr.t_a)
            res.pages_planned += int(pa.sum() + pb.sum())
            res.io_bytes += plan.x_bytes + sum(plan.slice_a) + plan.h_bytes + sum(plan.slice_b)
            for k in counts:
                counts[k] += getattr(lr, k)
        res.flash.append(flash * scale)
        res.io.append(io * scale)
        res.token_times.append(t_main + (flash + io) * scale)
    res.counts = counts
    return res
