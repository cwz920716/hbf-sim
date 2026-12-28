"""Design changes for an LLM-only NAND die (hbf_sim.llm_nand): consistency only."""

from __future__ import annotations

import pytest

from hbf_sim.llm_nand import (BITPLANE_AGGR, BITPLANE_REAL, CHANGES, Base, Change, combine,
                              evaluate, per_bit)


def _base() -> Base:
    return Base("t", T_sim=0.030, flash_s=0.020, routed=10e9, shared=0.5e9, rest=1.5e9,
                dram=1.5e9, planes=16, page_bytes=4096, tR_us=3.0, hold=6.0)


def test_no_change_is_baseline():
    b = _base()
    r = evaluate(b, None)
    assert r["sensed_GB"] == pytest.approx(12.0)
    assert r["T_die_s"] == pytest.approx(0.030)
    assert r["T_mid_s"] >= r["T_die_s"]


def test_every_change_helps_or_is_neutral():
    b = _base()
    r0 = evaluate(b, None)
    for ch in CHANGES:
        r = evaluate(b, ch)
        for end in ("opt", "mid", "pess"):
            assert r[f"pj_{end}"] <= r0[f"pj_{end}"] + 1e-12, ch
            assert r[f"T_{end}_s"] <= r0[f"T_{end}_s"] + 1e-12, ch
        assert r["sensed_GB"] <= r0["sensed_GB"] + 1e-12


def test_bitplane_factors():
    assert BITPLANE_AGGR < BITPLANE_REAL < 1.0


def test_tR_and_planes_cut_periphery():
    a = per_bit("mid_wl", 16, 4096, 3.0, 6)
    t = per_bit("mid_wl", 16, 4096, 1.5, 6)
    p = per_bit("mid_wl", 32, 4096, 3.0, 6)
    assert t["periphery"] == pytest.approx(a["periphery"] / 2)
    assert p["die_fixed"] == pytest.approx(a["die_fixed"] / 2)
    assert p["plane_bias"] == pytest.approx(a["plane_bias"])


def test_combine_multiplies():
    c = combine([Change("a", "", "", "", routed_x=0.5, tR_x=0.8),
                 Change("b", "", "", "", routed_x=0.5, planes_x=2, array={"e_sa_fJ": 100})])
    assert c.routed_x == pytest.approx(0.25)
    assert c.tR_x == pytest.approx(0.8)
    assert c.planes_x == pytest.approx(2)
    assert c.array == {"e_sa_fJ": 100}
