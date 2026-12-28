"""Refresh cost from a read-count limit (hbf_sim.read_disturb): consistency only."""

from __future__ import annotations

import pytest

from hbf_sim.read_disturb import (READ_LIMIT, block_reads_per_s, pages_per_block,
                                  refresh_pj_per_bit, refresh_summary)


def test_refresh_energy_scales():
    assert refresh_pj_per_bit(600, 1e6, 700) == pytest.approx(0.42)
    assert refresh_pj_per_bit(600, 1e5, 700) == pytest.approx(10 * refresh_pj_per_bit(600, 1e6, 700))


def test_rate_and_interval():
    pages = pages_per_block(300, 2)
    assert pages == 600
    rate = block_reads_per_s(pages, 400e9, 600e9)
    assert rate == pytest.approx(400)
    s = refresh_summary(pages, 400e9, 600e9, 3.0, "mid")
    assert s["refresh_interval_s"] == pytest.approx(READ_LIMIT["mid"] / 400)
    assert s["refreshes_per_hour"] == pytest.approx(3600 / s["refresh_interval_s"])


def test_lower_limit_costs_more():
    a = refresh_summary(600, 400e9, 600e9, 3.0, "mid")
    b = refresh_summary(600, 400e9, 600e9, 3.0, "pess")
    assert b["refresh_pj_per_bit"] > a["refresh_pj_per_bit"]
    assert b["hours_of_generation_to_wear_out"] < a["hours_of_generation_to_wear_out"]


def test_read_retry_and_tolerance_raise_the_limit():
    from hbf_sim.read_disturb import MEASURES, read_retry_gain
    assert read_retry_gain("pess") > 1
    assert read_retry_gain("pess") < read_retry_gain("mid") < read_retry_gain("opt")
    for e in ("pess", "mid", "opt"):
        assert MEASURES["retry_tol"](e) >= MEASURES["retry"](e) >= MEASURES["none"](e)


def test_night_refresh():
    from hbf_sim.read_disturb import night_refresh
    # 100 reads/s for 1 h a day is 3.6e5 a day: a 1e6 limit lasts 2 whole days between rewrites
    n = night_refresh(1e6, 100.0, 1.0, 600e9, 10.0, 700.0, 2e4)
    assert n["night_ok"] and n["days_between"] == pytest.approx(1e6 / 3.6e5)
    assert n["night_bytes"] == pytest.approx(300e9)
    assert n["years"] == pytest.approx(2e4 * 2 / 365)
    # a day's reads past the limit: every block rewritten more than once a day
    m = night_refresh(1e5, 100.0, 1.0, 600e9, 10.0, 700.0, 2e4)
    assert not m["night_ok"] and m["rewrites_per_day"] == pytest.approx(3.6)


def test_no_end_of_life_tier():
    # 2026-12-27: the phone never reaches end of life, so the 1e4 tier is gone
    assert set(READ_LIMIT) == {"opt", "mid", "pess"}


def test_phone_wear():
    from hbf_sim.read_disturb import PHONE_YEARS, phone_wear
    w = phone_wear(1.0, 2e4)
    assert w["cycles"] == pytest.approx(365 * PHONE_YEARS)
    assert w["share"] == pytest.approx(365 * PHONE_YEARS / 2e4)
