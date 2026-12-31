"""State-dependent read time (flash.StateTiming) and hbf_sim.state_read: consistency only."""

from __future__ import annotations

import numpy as np
import pytest

from hbf_sim.flash import FlashParams, StateTiming, state_times
from hbf_sim.layout import LayerPlan
from hbf_sim.state_read import JOINTS, _joint_x, evaluate


def _plan(runs_a, runs_b) -> LayerPlan:
    pa = np.array(runs_a, dtype=np.int64)[:, None]
    pb = np.array(runs_b, dtype=np.int64)[:, None]
    n = len(runs_a)
    return LayerPlan(1, 1, list(range(n)), pa, pb, False, [0.0], [0.0], 0.0, 0.0, 0.0)


def _fp(layout: str, ppb: int = 256) -> FlashParams:
    st = StateTiming(0.25e-6, 0.35e-6, 0.31e-6, 4, ppb, layout)
    return FlashParams(tR=3e-6, tR_cv=0.0, latches=3, cap=1, t_mac=1.5e-6, io_bw=1e9,
                       io_lat=0.0, variant=0, code=None, decoders=0, t_dec=0.0, t_ctrl=0.0,
                       state=st)


def test_id_layout_opens_a_block_per_run():
    times, counts = state_times(_plan([5, 5, 5], [3, 3, 3]), _fp("id"), np.random.default_rng(0))
    assert counts[0] == 6  # one opening per run, both phases
    assert sum(counts) == 24
    t = times[0]
    assert t[0] == pytest.approx(3e-6)
    assert t[1] == pytest.approx(0.56e-6)  # same wordline: 250 + 310 ns
    assert t[4] == pytest.approx(0.66e-6)  # fifth page: next wordline, same block


def test_coact_layout_opens_once_per_phase():
    _, counts = state_times(_plan([5, 5, 5], [3, 3, 3]), _fp("coact"), np.random.default_rng(0))
    assert counts[0] == 2
    _, small = state_times(_plan([5, 5, 5], [3, 3, 3]), _fp("coact", ppb=4), np.random.default_rng(0))
    assert small[0] > 2  # a phase that outgrows a block opens another


def test_state_reads_are_never_slower_than_fixed():
    times, _ = state_times(_plan([7, 2, 9], [4, 0, 6]), _fp("coact_half"), np.random.default_rng(1))
    assert max(times[0]) <= 3e-6 + 1e-15


def test_joint_factor():
    assert _joint_x(32, 8, 0.0) == pytest.approx(1.0)
    keys = {j.key: j for j in JOINTS}
    assert keys["joint8"].routed_x < keys["joint10"].routed_x < keys["bitplane_aggr"].routed_x


def _s(t_eff: float, hold: float) -> dict:
    return {"base": "t", "read": "r", "T_sim": 0.03, "flash_s": 0.02, "routed": 10e9,
            "shared": 0.5e9, "rest": 1.5e9, "dram": 1.5e9, "planes": 16, "page": 4096,
            "tR_us": 3.0, "hold": hold, "t_eff_us": t_eff, "open_share": 1 / hold,
            "same_wl_share": 0.0, "t_mac_us": 1.5, "n_dies": 32}


def test_shorter_sense_cuts_energy_and_joint_cuts_bytes():
    j0 = JOINTS[0]
    a, b = evaluate(_s(3.0, 6), j0), evaluate(_s(0.7, 40), j0)
    assert b["pj_mid"] < a["pj_mid"]
    assert b["T_mid_die_ms"] >= b["T_mid_ms"] >= b["T_mid_sense_ms"]
    c = evaluate(_s(3.0, 6), next(j for j in JOINTS if j.key == "joint10"))
    assert c["sensed_GB"] < a["sensed_GB"] and c["T_mid_ms"] < a["T_mid_ms"]


def test_periphery_rules_bracket_and_power():
    from hbf_sim.state_read import periphery_die_w
    assert 0.15 < periphery_die_w(16, 4096, 3.0) < 0.21


def test_energy_levers_only_cut_energy():
    from hbf_sim.state_read import LEVERS
    j = next(x for x in JOINTS if x.key == "joint10")
    base = evaluate(_s(0.7, 40), j)
    for lv in LEVERS[1:]:
        r = evaluate(_s(0.7, 40), j, lv)
        assert r["lever"] == lv.key
        if lv.switch_ns:
            assert r["T_die_ms"] > base["T_die_ms"]
        else:
            assert r["T_die_ms"] == base["T_die_ms"]
        from hbf_sim.flash_energy import MID_V_BL
        if lv.array.get("v_bl", 0) > MID_V_BL:  # sets the bitline above the default: a comparison
            continue
        if set(lv.array) == {"v_bl"}:  # a bitline level: cheaper only if below the configured default
            assert (r["E_mid_mJ"] - base["E_mid_mJ"]) * (lv.array["v_bl"] - MID_V_BL) >= 0
        else:
            assert r["E_mid_mJ"] < base["E_mid_mJ"]
        assert r["T_mid_die_ms"] >= r["T_mid_ms"] >= r["T_mid_sense_ms"]
