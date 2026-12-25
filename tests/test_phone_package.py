"""The phone's package and power limits (hbf_sim.phone_package): checked for consistency only."""

from __future__ import annotations

import pytest

from hbf_sim.phone_package import (Case, bytes_breakdown, cases, energy_per_token_J, evaluate,
                                   pj_needed, power_floor_s)


def test_energy_and_floor():
    e = energy_per_token_J(1e9, 0.0, 10.0)
    assert e == pytest.approx(0.08)
    assert power_floor_s(1e9, 0.0, 10.0, 4.0) == pytest.approx(0.02)
    assert pj_needed(1e9, 0.0, 4.0) == pytest.approx(10.0)
    assert pj_needed(1e9, 1e12, 1.0) == 0.0


def test_cases_respect_capacity():
    cs = cases()
    assert not any(c.die.startswith("ro") and c.n_dies == 16 for c in cs)  # K2 needs 17
    assert any(c.die == "qlc" and c.n_dies == 16 for c in cs)


def test_power_floor_never_shortens_a_token():
    r = evaluate(Case("qlc", True, "opt", 16), moe_layers=2)
    for k in ("T_opt_s", "T_mid_s", "T_pess_s", "T_knobs_s"):
        assert r[k] >= r["T_sim_s"]
    assert r["T_pess_s"] >= r["T_mid_s"] >= r["T_opt_s"] >= r["T_knobs_s"]
    assert r["flash_pj_knobs"] < r["flash_pj_opt"] < r["flash_pj_mid"] < r["flash_pj_pess"]
    for e in ("opt", "mid", "pess"):
        assert r[f"flash_pj_{e}_wl"] < r[f"flash_pj_{e}"]
        assert r[f"T_{e}_s"] >= r[f"T_{e}_wl_s"] >= r["T_sim_s"]
    assert r["hold_pages"] >= 1
    for e in ("opt", "mid", "pess"):
        assert r[f"flash_pj_{e}_rf"] > r[f"flash_pj_{e}_wl"]
        assert r[f"T_{e}_rf_s"] >= r[f"T_{e}_wl_s"]


def test_bytes_breakdown_adds_up():
    b = bytes_breakdown()
    assert b["expert_MB"] == pytest.approx(24.77, abs=0.01)  # 3 x 7168 x 2048 x 4.5 bit
    assert b["sensed_p1_GB"] == pytest.approx(b["routed_GB"] + b["shared_GB"])
    assert b["sensed_p1_GB"] == pytest.approx(13.38, abs=0.01)
    assert b["sensed_p2_GB"] - b["sensed_p1_GB"] == pytest.approx(b["p2_extra_GB"])
