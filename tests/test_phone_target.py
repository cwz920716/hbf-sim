"""The phone's 20 ms search (hbf_sim.phone_target) and the two levers it adds to
hbf_sim.explore: an exact die count and an expert cache in DRAM. Placeholders, checked only
for consistency."""

from __future__ import annotations

import pytest

from hbf_sim.explore import Levers, cached_per_layer, configure, simulate
from hbf_sim.phone_target import (Scenario, dram_resident_GB, min_dies, run_at, scenarios,
                                  search)


def test_exact_die_count_matches_the_ratio():
    a = Levers(die_point="ro", dies_x=2.0)
    cfg = configure("phone", a, "k2-phone")
    b = Levers(die_point="ro", n_dies=cfg.dies)
    ra = simulate(cfg, a, moe_layers=2)
    rb = simulate(configure("phone", b, "k2-phone"), b, moe_layers=2)
    assert rb["dies"] == ra["dies"]
    assert rb["T_token_s"] == pytest.approx(ra["T_token_s"], rel=0.02)


def test_too_few_dies_is_refused():
    with pytest.raises(ValueError):
        configure("phone", Levers(die_point="ro", n_dies=2), "k2-phone")


def test_cache_counts_the_shared_expert_first():
    cfg = configure("phone", Levers(), "k2-phone")
    assert cached_per_layer(cfg, 0.0) == 0
    one = cfg.sizes.expert_bytes * cfg.shape.n_moe / 1e9
    assert cached_per_layer(cfg, one * 1.01) == 1
    assert cached_per_layer(cfg, 1e6) == cfg.shape.n_experts + 1


def test_cache_never_slows_a_token_much_and_helps_with_locality():
    base = Levers(tR_us=3.0, die_point="ro", dram_int4=True, p2=True, n_dies=8,
                  routing="zipf", zipf_s=1.0)
    cached = Levers(**{**base.__dict__, "cache_GB": 8.0})
    r0 = simulate(configure("phone", base, "k2-phone"), base, moe_layers=4)
    r1 = simulate(configure("phone", cached, "k2-phone"), cached, moe_layers=4)
    assert r1["cache_hits_to_dram_per_pass"] > 0
    assert r1["T_token_s"] < r0["T_token_s"]
    assert r1["dram_bytes_per_token"] > r0["dram_bytes_per_token"]


def test_scenarios_and_dram():
    scs = scenarios()
    assert len(scs) == len(set(scs)) == 2 * 3 * 2 * 3 * 4
    p1 = Scenario("k2", "ro3", False, "none", "none")
    p2 = Scenario("k2", "ro3", True, "none", "none")
    assert dram_resident_GB(p1) > dram_resident_GB(p2)
    assert dram_resident_GB(Scenario("k2", "ro3", True, "draft", "cache")) == pytest.approx(
        dram_resident_GB(p2) + 8.5)
    assert min_dies(p2) >= min_dies(p1)


def test_search_stops_at_the_threshold():
    sc = Scenario("k2-phone", "ro3", True, "none", "none")
    r = search(sc, moe_layers=2)
    assert r["reached"]
    assert r["T_token_s"] <= r["target_s"]
    if r["dies"] > r["min_dies_capacity"]:
        assert run_at(sc, r["dies"] - 1, 2)["T_token_s"] > r["target_s"]
