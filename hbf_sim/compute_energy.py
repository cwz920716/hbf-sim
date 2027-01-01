"""Energy of the multiply-accumulates (MACs) a decoded token needs.

Asked for on 2027-01-01 ("both": count the MAC energy on the bonded CMOS). Until then the
decode energy in ``state_read`` was read energy only (array, periphery, DRAM).

Per MAC in the bonded datapath (INT4 weight x BF16 activation, wide accumulate), three ends:

- opt 0.22 pJ: Simba (NVIDIA, MICRO 2019 / CACM 2021), TSMC 16 nm, 8-bit, measured
  0.11 pJ/op core power at 0.42 V on a peak-utilisation benchmark; 2 ops per MAC.
- mid 0.32 pJ: the same chip as a 36-chiplet system, 0.16 pJ/op at 0.52 V.
- pess 1.1 pJ: Horowitz, "Computing's energy problem", ISSCC 2014, 45 nm: 8-bit integer
  multiply 0.2 pJ + 32-bit float add 0.9 pJ (arithmetic only, no buffer reads).

None of these is INT4 x BF16 and none is a NAND bonded-CMOS process; the node of that CMOS is
not known. A main-chip operation (attention over the KV cache, router) costs half a MAC, as in
``prefill``. Experts served from the DRAM cache run on the main chip but are counted at the
datapath's MAC energy here (same count of MACs).
"""

from __future__ import annotations

MAC_PJ = {"opt": 0.22, "mid": 0.32, "pess": 1.1}

MAC_SOURCES = {
    "Simba (Shao et al., MICRO 2019; CACM 2021), 16 nm, 0.11 / 0.16 pJ per op":
        "https://people.eecs.berkeley.edu/~ysshao/assets/papers/shao2021-cacm.pdf",
    "Horowitz, Computing's energy problem, ISSCC 2014 (45 nm)": "https://doi.org/10.1109/ISSCC.2014.6757323",
}


def per_position(cfg) -> dict:
    """MACs (bonded datapath) and main-chip operations for one token position, placement P2:
    MLA passes, layer-0 FFN, LM head and experts on the planes; attention core and router on the
    main chip."""
    from .prefill import PrefillCase, plane_macs_per_token  # late: prefill imports state_read
    s = cfg.shape
    routed = s.n_moe * s.top_k * s.expert_params
    plane = plane_macs_per_token(cfg, PrefillCase(attn="absorbed", p2=True)) + s.vocab * s.hidden
    a = s.attn[0]
    main_ops = s.n_layers * a.ops_per_ctx * cfg.context + s.n_moe * 2 * s.router_params
    return {"macs_routed": float(routed), "macs_other": float(plane - routed), "main_ops": float(main_ops)}


def energy_J(macs: float, main_ops: float, end: str) -> float:
    return 1e-12 * (macs * MAC_PJ[end] + main_ops * MAC_PJ[end] / 2)
