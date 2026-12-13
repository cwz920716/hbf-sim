"""The exploratory speed module (hbf_sim.explore): placeholders, checked only for consistency."""

from __future__ import annotations

import numpy as np
import pytest

from hbf_sim.config import make_config
from hbf_sim.explore import (Levers, configure, dense_plan, mla_passes, moe_plan, simulate,
                             tau)
from hbf_sim.flash import simulate_layer
from hbf_sim.layout import build_plan, choose_experts
from hbf_sim.mainchip import Part
from hbf_sim.models import MODELS
from hbf_sim.token import flash_params, rng_streams, run


@pytest.mark.parametrize("preset", ["phone", "car"])
def test_no_levers_is_the_simulator(preset):
    lev = Levers()
    row = simulate(configure(preset, lev), lev, moe_layers=2)
    ref = run(make_config(preset, "k2"), tokens=1, moe_layers=2)
    assert row["T_token_s"] == pytest.approx(ref.mean_token, rel=1e-12)
    assert row["main_s"] == pytest.approx(ref.t_main, rel=1e-12)


def test_tokens_per_pass():
    assert tau(1, 0.8) == 1.0
    assert tau(4, 0.8) == pytest.approx((1 - 0.8 ** 4) / 0.2)
    assert tau(4, 1.0) == 4.0
    assert tau(2, 0.0) == 1.0


def test_mla_passes_add_up_to_the_attention():
    assert sum(p.params for p in mla_passes()) == MODELS["k2"].attn[0].params


def test_unit_mac_scale_changes_nothing():
    cfg = make_config("drone", "k2", rber=1e-4)
    fp = flash_params(cfg)
    out = []
    for scale in (None, 1.0):
        rt, re_, rf, rr = rng_streams(3)
        chosen = choose_experts(rr, cfg.shape.n_experts, cfg.shape.top_k, None)
        plan = build_plan(cfg.sizes, cfg.dies, cfg.planes, cfg.page_bytes, "L1", chosen)
        if scale is not None:
            plan.mac_scale = [scale] * len(plan.experts)
        lr = simulate_layer(plan, fp, 1e-4, rt, re_, rf)
        out.append((lr.t_a, lr.t_h, lr.t_b, lr.t_end, lr.decodes))
    assert out[0] == out[1]


def test_dense_pass_streams_its_pages():
    """No errors, no spread, free I/O: every page is known in advance, so a plane senses its
    pages back to back and the last finishes one t_mac after its last sense."""
    cfg = make_config("drone", "k2", rber=0.0, tR_cv=0.0, io_lat_us=0.0, io_GBps=0.0)
    fp = flash_params(cfg)
    p = mla_passes()[-1]
    plan = dense_plan(cfg, p, cfg.shape.routed_format.bits, 1, 1)
    rt, re_, rf, _ = rng_streams(1)
    lr = simulate_layer(plan, fp, 0.0, rt, re_, rf)
    n = int(plan.pages_a.sum(axis=0).max())
    assert lr.t_a - lr.t_x == pytest.approx(n * cfg.tR + fp.t_mac, rel=1e-9)
    assert sum(plan.slice_a) == pytest.approx(p.out_values * 2)


def test_multi_token_pass_senses_the_union():
    cfg = make_config("drone", "k2")
    rr = np.random.default_rng(7)
    plan = moe_plan(cfg, rr, None, 4, 1)
    n_routed = len(plan.experts) - 1
    assert 8 <= n_routed <= 32
    assert plan.x_bytes == 4 * cfg.sizes.x_bytes
    assert sum(plan.slice_a) == pytest.approx(4 * cfg.sizes.h_bytes)
    assert plan.mac_scale[0] == 4.0  # the shared expert serves every position
    assert sum(plan.mac_scale[1:]) == 4 * 8  # each position uses eight routed experts


def test_p2_leaves_the_attention_core_and_routers_on_the_main_chip():
    lev = Levers(p2=True)
    cfg = configure("phone", lev)
    row = simulate(cfg, lev, moe_layers=1)
    s = cfg.shape
    a = s.attn[0]
    bw, peak = cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12
    core = Part("c", a.kv_bytes_per_ctx * cfg.context, a.ops_per_ctx * cfg.context).time(bw, peak)
    router = Part("r", s.router_params, 2 * s.router_params).time(bw, peak)
    expect = cfg.embed_read_us * 1e-6 + s.n_layers * core + s.n_moe * router
    assert row["main_s"] == pytest.approx(expect, rel=1e-12)
    assert row["attn_flash_s"] > 0 and row["other_flash_s"] > 0
