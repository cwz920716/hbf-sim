"""Validity gates 1 to 6 of plan section 4."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hbf_sim.config import make_config
from hbf_sim.flash import simulate_layer
from hbf_sim.formulas import all_in_dram, on_demand_closed_form
from hbf_sim.layout import build_plan, choose_experts
from hbf_sim.numerics import INT4, MXFP4, check
from hbf_sim.token import flash_params, rng_streams, run
from hbf_sim.transfer import run_transfer

PRESETS = ["phone", "drone", "car"]


@pytest.mark.parametrize("preset", PRESETS)
def test_gate1_transfer_matches_all_in_dram(preset):
    """tR = 0, prefetch off, stream-through, interface as fast as DRAM."""
    cfg = make_config(preset, "k2", tR_us=0.0, xfer_prefetch=0, xfer_stream_through=True,
                      embed_read_us=0.0)
    cfg = cfg.with_(xfer_iface=str(cfg.dram_GBps))
    sim = run_transfer(cfg, tokens=1).mean_token
    assert sim == pytest.approx(all_in_dram(cfg), rel=0.01)


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("stream", [False, True])
def test_gate2_transfer_on_demand_closed_form(preset, stream):
    """Prefetch off: sum over layers of tR + S/B + T_compute."""
    cfg = make_config(preset, "k2", xfer_prefetch=0, xfer_stream_through=stream)
    sim = run_transfer(cfg, tokens=1).mean_token
    assert sim == pytest.approx(on_demand_closed_form(cfg), rel=0.01)


@pytest.mark.parametrize("preset", PRESETS)
@pytest.mark.parametrize("layout", ["L1", "L2", "L3"])
@pytest.mark.parametrize("beta_p", [0.25, 0.5, 1.0])
def test_gate3_flash_closed_form(preset, layout, beta_p):
    """RBER 0, tR CV 0, I/O latency 0, beta_p <= 1: busiest plane's pages x tR + t_mac.

    The h exchange splits the layer into two phases. Below beta_p = 1 a plane that
    finished phase A early catches up from its latches, and the closed form holds as
    the plan writes it. At beta_p = 1 the datapath has no slack, so the busiest plane
    of each phase sets the pace: (max A + max B) x tR + t_mac.
    """
    cfg = make_config(preset, "k2", rber=0.0, tR_cv=0.0, io_lat_us=0.0, io_GBps=0.0,
                      layout=layout, beta_p=beta_p)
    fp = flash_params(cfg)
    rt, re_, rf, rr = rng_streams(11)
    for _ in range(3):
        chosen = choose_experts(rr, cfg.shape.n_experts, cfg.shape.top_k, None)
        plan = build_plan(cfg.sizes, cfg.dies, cfg.planes, cfg.page_bytes, layout, chosen)
        lr = simulate_layer(plan, fp, 0.0, rt, re_, rf)
        pa, pb = plan.pages_a.sum(axis=0), plan.pages_b.sum(axis=0)
        busiest = int((pa + pb).max()) if beta_p < 1 else int(pa.max() + pb.max())
        assert lr.flash == pytest.approx(busiest * cfg.tR + fp.t_mac, rel=0.01)


def _dram_bytes_first_principles(cfg) -> float:
    """K2 under P1, from the shape alone: INT8 weights, BF16 MLA cache of 576 values."""
    hidden, heads = 7168, 64
    mla = (hidden * 1536 + 1536 * heads * 192 + hidden * 576 + 512 * heads * 256
           + heads * 128 * hidden)
    layers = cfg.shape.n_layers
    weights = (layers * mla + 3 * hidden * 18432 + (layers - 1) * 384 * hidden
               + 163840 * hidden)
    return weights * 1.0 + layers * 576 * 2 * cfg.context


@pytest.mark.parametrize("preset", PRESETS)
def test_gate4_dram_closed_form(preset):
    """Flash part at zero time: the token time is the DRAM part's bytes over bandwidth."""
    cfg = make_config(preset, "k2", tR_us=0.0, io_lat_us=0.0, io_GBps=0.0, rber=0.0,
                      embed_read_us=0.0)
    sim = run(cfg, tokens=1, moe_layers=3).mean_token
    expect = _dram_bytes_first_principles(cfg) / (cfg.dram_GBps * 1e9)
    assert sim == pytest.approx(expect, rel=0.01)


def test_gate4_compute_roofline():
    """With a slow main chip, the token time is the operations over the peak."""
    cfg = make_config("phone", "k2", tR_us=0.0, io_lat_us=0.0, io_GBps=0.0, rber=0.0,
                      embed_read_us=0.0, main_chip_TOPS=0.01, context=2048)
    sim = run(cfg, tokens=1, moe_layers=2).mean_token
    weights = _dram_bytes_first_principles(cfg) - 61 * 576 * 2 * cfg.context
    ops = 2 * weights + 61 * 2 * 64 * (576 + 512) * cfg.context
    assert sim == pytest.approx(ops / 1e10, rel=0.01)


@pytest.mark.parametrize("variant", ["inorder", "inorder_early", "cfirst", "through"])
@pytest.mark.parametrize("rber", [1e-5, 1e-4])
def test_gate5_free_decoders_cost_nothing(variant, rber):
    """ECC on, RBER above 0, t_dec = 0 and unlimited decoders: the RBER-0 time."""
    base = make_config("drone", "k2", ecc_variant=variant)
    clean = run(base.with_(rber=0.0), tokens=1, moe_layers=3).mean_token
    noisy = run(base.with_(rber=rber, t_dec_us=0.0, decoders=0), tokens=1,
                moe_layers=3).mean_token
    assert noisy == pytest.approx(clean, rel=0.01)


@pytest.mark.parametrize("fmt", [INT4, MXFP4], ids=["int4", "mxfp4"])
@pytest.mark.parametrize("rber", [1e-3, 3e-3, 1e-2])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_gate6_compute_first_then_correct_is_exact(fmt, rber, seed):
    r = check(seed=seed, fmt=fmt, rber=rber)
    assert r.code_bit_errors > 0 and r.scale_bit_errors > 0
    tol = 1e-6  # FP32 rounding, relative to the largest sum of absolute terms
    assert r.err_matvec < tol
    assert r.err_mlp_before_act < tol
    assert r.err_mlp_through_act < tol
    assert r.scales_cleared_before_use
    # The check has power: skipping each rule leaves errors far above rounding.
    assert r.err_no_corrections > 1e3 * tol
    assert r.err_correct_after_act > 1e3 * tol
    assert not math.isfinite(r.err_raw_scales) or r.err_raw_scales > 1e3 * tol


def test_gate6_needs_fallback_cases():
    """At 1e-2 some codewords exceed t and take the fallback; the result stays exact."""
    r = check(seed=5, fmt=INT4, rber=1e-2)
    assert r.fallback_codewords > 0
    assert r.err_mlp_before_act < 1e-6


def test_seeds_reproduce():
    cfg = make_config("car", "k2")
    a = run(cfg, tokens=1, moe_layers=2).mean_token
    b = run(cfg, tokens=1, moe_layers=2).mean_token
    assert a == b
    c = run(cfg.with_(seed=2), tokens=1, moe_layers=2).mean_token
    assert c != a
    assert np.isfinite(c)
