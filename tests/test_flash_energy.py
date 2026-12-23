"""The bottom-up read energy (hbf_sim.flash_energy): checked for consistency only."""

from __future__ import annotations

import pytest

from hbf_sim.flash_energy import (ARRAY, DATASHEET, array_breakdown, datasheet_pj_per_bit,
                                  knob_steps, per_bit, periphery_pj_per_bit)


def test_parts_add_up_and_order():
    lo, mid, hi = (array_breakdown(ARRAY[k])["array"] for k in ("low", "mid", "high"))
    assert lo < mid < hi
    b = array_breakdown(ARRAY["mid"])
    assert b["array"] == pytest.approx(b["bitline"] + b["cell_current"] + b["wordline"]
                                       + b["sense_amp"])


def test_model_reproduces_the_datasheet():
    """Mid array plus the fitted periphery, at the datasheet's die, gives its 4-plane figure."""
    d = DATASHEET
    total = per_bit("mid", 4, d["page_bits"] // 8, d["tR_us"])["total"]
    assert total == pytest.approx(datasheet_pj_per_bit(4), rel=0.05)


def test_shorter_tr_pays_less_periphery():
    assert periphery_pj_per_bit(16, 4096, 3.0)["periphery"] < periphery_pj_per_bit(6, 16384, 20.0)["periphery"]


def test_knobs_reach_the_target_band():
    assert knob_steps()[-1][2] < 0.8
    assert per_bit("knobs", 16, 4096, 3.0)["total"] < 0.8
