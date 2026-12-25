"""Limiting cases of the plane model, the layouts, the error model and the shapes."""

from __future__ import annotations

import pytest

from hbf_sim.config import make_config
from hbf_sim.ecc import CodeModel, bch_m, kappa
from hbf_sim.flash import simulate_layer
from hbf_sim.formulas import flash_formula, kappa_cfg
from hbf_sim.layout import build_plan, choose_experts, page_split
from hbf_sim.models import MODELS, flash_sizes
from hbf_sim.token import flash_params, rng_streams, run


def _layer(cfg, layout="L2", seed=5):
    fp = flash_params(cfg)
    rt, re_, rf, rr = rng_streams(seed)
    chosen = choose_experts(rr, cfg.shape.n_experts, cfg.shape.top_k, None)
    plan = build_plan(cfg.sizes, cfg.dies, cfg.planes, cfg.page_bytes, layout, chosen)
    return plan, simulate_layer(plan, fp, 0.0, rt, re_, rf), fp


def _ideal(**kw):
    return make_config("drone", "k2", rber=0.0, tR_cv=0.0, io_lat_us=0.0, io_GBps=0.0, **kw)


def test_one_latch_serializes_sensing_and_arithmetic():
    cfg = _ideal(latches=1)
    plan, lr, fp = _layer(cfg)
    n = int((plan.pages_a.sum(axis=0) + plan.pages_b.sum(axis=0)).max())
    assert lr.flash == pytest.approx(n * (cfg.tR + fp.t_mac), rel=1e-9)


def test_slow_datapath_sets_the_pace():
    cfg = _ideal(beta_p=2.0)
    plan, lr, fp = _layer(cfg)
    n = int((plan.pages_a.sum(axis=0) + plan.pages_b.sum(axis=0)).max())
    assert lr.flash == pytest.approx(cfg.tR + n * fp.t_mac, rel=1e-9)


def test_half_of_the_planes_sensing_doubles_the_time():
    cfg = _ideal(sense_cap=0.5)
    plan, lr, fp = _layer(cfg)
    n = int((plan.pages_a.sum(axis=0) + plan.pages_b.sum(axis=0)).max())
    assert lr.flash == pytest.approx(2 * n * cfg.tR, rel=0.02)


def test_more_latches_never_slower():
    times = [_layer(make_config("drone", "k2", latches=n))[1].flash for n in (1, 2, 3, 5)]
    assert all(a >= b - 1e-12 for a, b in zip(times, times[1:]))


def test_slow_decoders_set_the_pace():
    """kappa well above 1: the flash part grows to about kappa times its error-free time."""
    cfg = make_config("drone", "k2", rber=1e-4, decoders=1, t_dec_us=10.0)
    k = kappa_cfg(cfg)
    assert k > 10
    clean = run(cfg.with_(ecc_variant="none"), tokens=1, moe_layers=2).mean_flash
    slow = run(cfg, tokens=1, moe_layers=2).mean_flash
    assert slow / clean == pytest.approx(k, rel=0.25)


def test_variant_none_equals_rber_zero():
    cfg = make_config("car", "k2")
    a = run(cfg.with_(ecc_variant="none"), tokens=1, moe_layers=2).mean_token
    b = run(cfg.with_(rber=0.0), tokens=1, moe_layers=2).mean_token
    assert a == b


def test_l1_balanced_l3_not():
    cfg = make_config("car", "k2")
    l1 = [_layer(cfg, "L1", s)[0].eta for s in range(4)]
    l3 = [_layer(cfg, "L3", s)[0].eta for s in range(4)]
    assert max(l1) < 1.1
    assert min(l3) > 2.0


def test_page_split_holds_the_rows_with_fewest_pages():
    k, r = page_split(2048, 8064.0, 16384, 150)
    assert (k, r) == (6, 124)  # two rows fit a page: 1,024 pages over 150 planes
    k, r = page_split(7168, 1152.0, 16384, 150)
    assert 150 * k + r == 512  # 14 rows per page


def test_k2_sizes_match_the_notes():
    s = flash_sizes(MODELS["k2"])
    assert s.total_bytes == pytest.approx(572e9, rel=0.01)
    assert s.active_bytes_per_token == pytest.approx(13.38e9, rel=0.01)
    assert s.f_active == pytest.approx(9 / 385)
    assert MODELS["k2"].total_params == pytest.approx(1026e9, rel=0.01)
    assert MODELS["k2"].active_params == pytest.approx(31.7e9, rel=0.01)


def test_k2_phone_and_k3_sizes_match_the_notes():
    assert MODELS["k2-phone"].total_params == pytest.approx(242e9, rel=0.01)
    assert flash_sizes(MODELS["k2-phone"]).total_bytes == pytest.approx(133.5e9, rel=0.01)
    k3 = MODELS["k3"]
    assert sum(a.name == "kda" for a in k3.attn) == 69
    assert k3.total_params == pytest.approx(2779.5e9, rel=0.002)
    assert k3.active_params == pytest.approx(104.2e9, rel=0.01)
    s = flash_sizes(k3)
    assert s.total_bytes == pytest.approx(1453e9, rel=0.01)
    assert s.active_bytes_per_token == pytest.approx(32.3e9, rel=0.01)


def test_die_counts_match_the_plan():
    assert make_config("phone", "k2").dies == 9
    assert make_config("drone", "k2").dies == 13
    assert make_config("car", "k2").dies == 25
    assert make_config("phone", "k2-phone").dies == 2
    assert make_config("car", "k3").dies == 32
    assert make_config("car", "k3", fill=0.5).dies == 64


def test_ecc_figures_match_the_notes():
    code = CodeModel(1024, 16, 16384, 1e-5)
    assert bch_m(8192, 16) == 14
    assert code.n_bits == 8192 + 224
    assert code.p_err() == pytest.approx(0.081, abs=0.002)
    assert kappa(6, 16, code.p_err(), 2e-6, 2, 20e-6) == pytest.approx(0.39, abs=0.01)
    hi = CodeModel(1024, 16, 16384, 1e-3)
    assert hi.p_unc() == pytest.approx(79000 / (13.377e9 / 1024), rel=0.05)


def test_formula_matches_the_notes():
    ff = flash_formula(make_config("drone", "k2"))
    assert ff["W"] == pytest.approx(175, abs=1)
    assert ff["T_flash_formula_s"] == pytest.approx(0.209, rel=0.01)


def test_unknown_parameter_is_refused():
    with pytest.raises(KeyError):
        make_config("drone", "k2", no_such_knob=1)


@pytest.mark.parametrize("variant", ["inorder", "inorder_early", "cfirst", "through"])
def test_fallback_senses_a_page_once(variant):
    # 2 KB codewords with t = 8 at RBER 1e-3: nearly every codeword is uncorrectable,
    # yet every variant senses a page again only once (the controller decodes it whole).
    cfg = make_config("drone", "k2", ecc_variant=variant, rber=1e-3, codeword_bytes=2048, t=8)
    r = run(cfg, tokens=1, moe_layers=1).row()
    assert r["resenses_per_token"] <= r["pages_per_token"]
    assert r["uncorrectable_per_token"] > 4 * r["resenses_per_token"]


def test_int4_group_128_is_k2_only():
    c = make_config("car", "k2", routed_group=128)
    assert c.shape.routed_format.bits == pytest.approx(4.125)
    assert c.sizes.total_bytes < make_config("car", "k2").sizes.total_bytes
    with pytest.raises(ValueError):
        make_config("car", "k3", routed_group=128).shape


def test_fallback_share_closed_form():
    # Revision 1's estimate of the share of pages sensed again (docs/criteria-r1.md).
    from hbf_sim.criteria import fallback_share_cfg, kappa_fb_cfg
    from hbf_sim.ecc import CLUSTER_FACTOR, CLUSTER_FRACTION
    from hbf_sim.formulas import code_model

    assert fallback_share_cfg(make_config("drone", "k2", rber=0.0)) == 0.0
    assert fallback_share_cfg(make_config("drone", "k2", ecc_variant="none", rber=1e-3)) == 0.0
    cfg = make_config("drone", "k2", ecc_variant="cfirst", rber=1e-3)
    code = code_model(cfg)
    f = fallback_share_cfg(cfg)
    assert f == pytest.approx(1 - (1 - code.p_unc()) ** code.cw_per_page, rel=1e-9)
    assert kappa_fb_cfg(cfg) == pytest.approx(f * (1 + cfg.t_ctrl_us / cfg.tR_us), rel=1e-12)
    cl = make_config("drone", "k2", ecc_variant="cfirst", rber=1e-4, clustered=True)
    lo = fallback_share_cfg(make_config("drone", "k2", ecc_variant="cfirst", rber=1e-4))
    hi = fallback_share_cfg(make_config("drone", "k2", ecc_variant="cfirst",
                                        rber=1e-4 * CLUSTER_FACTOR))
    assert fallback_share_cfg(cl) == pytest.approx(
        (1 - CLUSTER_FRACTION) * lo + CLUSTER_FRACTION * hi, rel=1e-9)


def test_fallback_share_matches_the_simulated_share():
    from hbf_sim.criteria import fallback_share_cfg

    cfg = make_config("drone", "k2", ecc_variant="cfirst", rber=1e-3)
    r = run(cfg, tokens=1, moe_layers=1).row()
    measured = r["resenses_per_token"] / r["pages_per_token"]
    assert measured == pytest.approx(fallback_share_cfg(cfg), rel=0.1)
