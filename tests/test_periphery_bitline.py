from dataclasses import replace

from hbf_sim.flash_energy import array_breakdown, with_wordline
from hbf_sim.periphery_bitline import ALL_BITLINE, BITLINE, PERIPHERY


def test_each_bitline_lever_saves():
    p0 = with_wordline("mid", 6)
    base = array_breakdown(p0)["array"]
    for _, _, kw, _ in BITLINE:
        if replace(p0, **kw) == p0:  # e.g. bitline 0.5 V when the configured default is 0.5 V
            continue
        assert array_breakdown(replace(p0, **kw))["array"] < base
    assert array_breakdown(replace(p0, **ALL_BITLINE))["bitline"] < 0.2 * array_breakdown(p0)["bitline"]


def test_periphery_factors_fall():
    f = [x for _, x, _ in PERIPHERY]
    assert f[0] == 1.0 and f == sorted(f, reverse=True)
