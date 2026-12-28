"""PACER-calibrated routing locality (hbf_sim.routing_locality): consistency only."""

from __future__ import annotations

import pytest

from hbf_sim.routing_locality import routed_hit_rate, zipf_s_for_hit


def test_uniform_hit_is_cache_share():
    assert routed_hit_rate(0.0, 96) == pytest.approx(96 / 384)


def test_hit_rises_with_skew_and_cache():
    assert routed_hit_rate(1.0, 4) > routed_hit_rate(0.5, 4)
    assert routed_hit_rate(1.0, 96) > routed_hit_rate(1.0, 4)


def test_fit_inverts_hit_rate():
    s = zipf_s_for_hit(0.6, 96)
    assert routed_hit_rate(round(s, 4), 96) == pytest.approx(0.6, abs=0.03)
    # a smaller cache needs more skew for the same hit rate
    assert zipf_s_for_hit(0.6, 38) > s
