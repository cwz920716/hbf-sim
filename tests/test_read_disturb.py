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
