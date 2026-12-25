"""Closed forms the simulator is checked against (plan sections 1 and 4)."""

from __future__ import annotations

import math

from .config import RunConfig
from .ecc import CodeModel, kappa
from .mainchip import layer_parts, lm_head, lm_head_time, main_times


def code_model(cfg: RunConfig) -> CodeModel:
    fmt = cfg.shape.routed_format
    scale_frac = (fmt.scale_bits / fmt.group) / fmt.bits if fmt.group else 0.0
    return CodeModel(cfg.codeword_bytes, cfg.t, cfg.page_bytes, cfg.rber, cfg.clustered,
                     scale_frac)


def flash_formula(cfg: RunConfig) -> dict:
    """W, T_sweep and f_active x T_sweep for perfect striping with no tails."""
    s = cfg.sizes
    n_planes = cfg.n_planes
    page, tR = cfg.page_bytes, cfg.tR
    c_plane = s.total_bytes / n_planes
    t_sweep = c_plane / page * tR
    return {
        "W": s.active_bytes_per_layer / (n_planes * page),
        "T_sweep_s": t_sweep,
        "f_active": s.f_active,
        "T_flash_formula_s": s.f_active * t_sweep,
        "plane_bw_GBps": n_planes * page / tR / 1e9 if tR > 0 else math.inf,
        "fill_used": s.total_bytes / (cfg.dies * cfg.capacity_bytes),
    }


def kappa_cfg(cfg: RunConfig) -> float:
    code = code_model(cfg)
    if cfg.ecc_variant == "none" or cfg.rber <= 0 or cfg.tR <= 0:
        return 0.0
    return kappa(cfg.planes, code.cw_per_page, code.mean_p_err, cfg.t_dec_us * 1e-6,
                 cfg.decoders, cfg.tR)


def dram_closed_form(cfg: RunConfig) -> float:
    """The main chip's part of one token: each part at the larger of bytes over bandwidth
    and operations over peak (gate 4)."""
    return sum(main_times(cfg)) + lm_head_time(cfg)


def expert_parts(cfg: RunConfig) -> tuple[float, float]:
    """Active expert bytes and operations of one MoE layer, computed on the main chip."""
    s = cfg.sizes
    m = cfg.shape
    return s.active_bytes_per_layer, 2.0 * (m.top_k * m.expert_params + m.shared_params)


def all_in_dram(cfg: RunConfig) -> float:
    """Reference: a device whose DRAM holds the whole model (plan section 2.9)."""
    bw, peak = cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12
    m = cfg.shape
    eb, eops = expert_parts(cfg)
    total = lm_head_time(cfg)
    for layer in range(m.n_layers):
        total += sum(p.time(bw, peak) for p in layer_parts(cfg, layer))
        if layer >= m.n_dense:
            total += max(eb / bw, eops / peak)
    return total


def on_demand_closed_form(cfg: RunConfig) -> float:
    """Transfer baseline with prefetch off: sum over layers of tR + S/B + T_compute (gate 2).

    T_compute is the main chip's time for the layer: its own part plus, through DRAM,
    reading the experts back; streamed experts are computed as they arrive.
    """
    bw, peak = cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12
    B = cfg.iface_GBps * 1e9
    m = cfg.shape
    eb, eops = expert_parts(cfg)
    total = cfg.embed_read_us * 1e-6 + lm_head_time(cfg)
    for layer in range(m.n_layers):
        total += sum(p.time(bw, peak) for p in layer_parts(cfg, layer))
        if layer >= m.n_dense:
            if cfg.xfer_stream_through:
                total += cfg.tR + max(eb / B, eops / peak)
            else:
                total += cfg.tR + eb / B + max(eb / bw, eops / peak)
    return total


def expected_token(cfg: RunConfig) -> dict:
    """Back-of-envelope token time: DRAM part, vector I/O and f_active x T_sweep."""
    ff = flash_formula(cfg)
    s = cfg.sizes
    io_bw = cfg.io_GBps * 1e9
    per_layer_io = 4 * cfg.io_lat_us * 1e-6 + (s.x_bytes + 2 * s.h_bytes + s.out_bytes) / io_bw
    t_io = cfg.shape.n_moe * per_layer_io
    t_main = dram_closed_form(cfg) + cfg.embed_read_us * 1e-6
    return {"T_main_s": t_main, "T_io_s": t_io, "T_flash_s": ff["T_flash_formula_s"],
            "T_token_s": t_main + t_io + ff["T_flash_formula_s"]}


def dram_bytes(cfg: RunConfig) -> float:
    m = cfg.shape
    return sum(p.dram_bytes for i in range(m.n_layers) for p in layer_parts(cfg, i)) \
        + lm_head(cfg).dram_bytes
