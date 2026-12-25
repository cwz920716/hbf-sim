"""The phone's package and power limits (hbf_sim.phone_package): checked for consistency only."""

from __future__ import annotations

import pytest

from hbf_sim.phone_package import (Case, cases, energy_per_token_J, evaluate, pj_needed,
                                   power_floor_s)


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
    for k in ("T_low_phone_s", "T_high_phone_s", "T_low_half_s", "T_high_half_s"):
        assert r[k] >= r["T_sim_s"]
    assert r["T_high_half_s"] >= r["T_low_phone_s"]
