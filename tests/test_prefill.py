"""hbf_sim.prefill: consistency only (prefill and time to first token)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from hbf_sim import mainchip
from hbf_sim.prefill import (PrefillCase, chunk_sizes, config, evaluate, flash_chunk,
                             layer_parts, pairs, plane_macs_per_token)


@pytest.fixture(scope="module")
def flash_small():
    case = PrefillCase(chunk=16)
    return case, {n: flash_chunk(case, n, moe_layers=1) for n in (1, 4, 16)}


def test_one_position_p1_absorbed_matches_decode_main_chip():
    case = PrefillCase(chunk=1, p2=False, attn="absorbed")
    cfg = config(case).with_(context=1)
    for layer in (0, 5):
        ours = layer_parts(cfg, case, layer, 0, 1)
        ref = mainchip.layer_parts(cfg, layer)
        assert sum(p.ops for p in ours) == pytest.approx(sum(p.ops for p in ref))
        assert sum(p.dram_bytes for p in ours) == pytest.approx(sum(p.dram_bytes for p in ref))


@pytest.mark.parametrize("prompt,chunk", [(1000, 64), (1000, 1000), (4096, 1024), (7, 3)])
def test_attention_pairs_do_not_depend_on_chunking(prompt, chunk):
    o = tot = 0
    for n in chunk_sizes(prompt, chunk):
        tot += pairs(o, n)
        o += n
    assert o == prompt
    assert tot == prompt * (prompt + 1) / 2


def test_plane_macs_are_linear_in_the_prompt(flash_small):
    case, fb = flash_small
    cfg = config(case)
    r4 = evaluate(replace(case, chunk=4), 4, fb)
    r16 = evaluate(case, 16, fb)
    per_tok = plane_macs_per_token(cfg, case)
    head = r4["plane_TMAC"] * 1e12 - 4 * per_tok
    assert r16["plane_TMAC"] * 1e12 == pytest.approx(16 * per_tok + head)


def test_union_of_experts_grows_with_the_chunk(flash_small):
    case, fb = flash_small
    cfg = config(case)
    u = [fb[n]["union_experts"] for n in (1, 4, 16)]
    assert u[0] == cfg.shape.top_k  # routed experts; the shared one is not counted
    assert u[0] < u[1] < u[2] <= cfg.shape.n_experts
    # one sense serves several positions once the chunk outgrows the union
    assert fb[16]["pages"] < 16 * fb[1]["pages"]


def test_ttft_grows_with_prompt_and_overlap_is_a_lower_bound(flash_small):
    case, fb = flash_small
    t = []
    for p in (1, 4, 16, 33):
        sizes = set(chunk_sizes(p, case.chunk))
        missing = sizes - fb.keys()
        fbx = {**fb, **{n: flash_chunk(case, n, moe_layers=1) for n in missing}}
        r = evaluate(case, p, fbx)
        assert r["T_overlap_s"] <= r["T_serial_s"] <= r["T_mid_s"] + 1e-12
        t.append(r["T_serial_s"])
    assert t == sorted(t)


def test_wider_datapath_is_not_slower():
    base = PrefillCase(chunk=16)
    wide = replace(base, width=16)
    a, b = flash_chunk(base, 16, 1), flash_chunk(wide, 16, 1)
    assert b["mac_s"] < a["mac_s"]
    assert b["flash_s"] <= a["flash_s"] * 1.001
