"""Energy of the multiply-accumulates (MACs) a decoded token needs.

Asked for on 2027-01-01 ("both": count the MAC energy on the bonded CMOS). Until then the
decode energy in ``state_read`` was read energy only (array, periphery, DRAM).

Per MAC in the bonded datapath (INT4 weight x BF16 activation), three ends. Re-sourced on
2027-01-02 after the user said the Simba figures (16 nm INT8 x INT8 at 0.42-0.52 V, a research
inference chip) did not fit: they are neither INT4 x BF16 nor a NAND bonded-CMOS process.

- opt 0.31 pJ: FIGNA (FP16 x INT4 GEMM engine) as synthesised in FIGFLEX (arXiv 2610.30480),
  NanGate 15 nm, 1 GHz: 5.04 W chip power for 128 x 128 MACs (on-chip SRAM included).
- mid 1.09 pJ: KVNAND (arXiv 2512.03608), logic on the bonded CMOS under each plane, design after
  Lincoln, synthesised and scaled to 20 nm: 6.98 mW per plane for 16 FMACs at 400 MHz with an
  8 KB buffer; the closest published setting to ours.
- pess 1.5 pJ: Horowitz, ISSCC 2014, 45 nm: 16-bit float multiply 1.1 pJ + add 0.4 pJ
  (INT4 dequantised to FP16 first; arithmetic only).

The node of a bonded NAND CMOS wafer is not published (Kioxia CBA: "a standard CMOS logic
process"); 15-45 nm brackets it.

Main-chip operations (attention over the KV cache in BF16, router) use a phone NPU instead:
0.235 pJ per operation (2 per MAC) = Samsung 4 nm flagship NPU, JSSC 2023, measured
4.26 TFLOPS/W in FP16 on DeepLabV3, for opt and mid. Pess doubles it (attention keeps the
array less busy than a CNN; a guess). Experts served from the DRAM cache run on the main chip
but are counted at the datapath's MAC energy here (same count of MACs).
"""

from __future__ import annotations

MAC_PJ = {"opt": 0.31, "mid": 1.09, "pess": 1.5}
MAIN_OP_PJ = {"opt": 0.235, "mid": 0.235, "pess": 0.47}

MAC_SOURCES = {
    "FIGFLEX (arXiv 2610.30480), Table VII: FIGNA FP16 x INT4, NanGate 15 nm": "https://arxiv.org/abs/2610.30480",
    "KVNAND (arXiv 2512.03608), Table I: bonded-CMOS logic per plane, 20 nm": "https://arxiv.org/abs/2512.03608",
    "Horowitz, Computing's energy problem, ISSCC 2014 (45 nm)": "https://doi.org/10.1109/ISSCC.2014.6757323",
    "Samsung 4 nm 8K-MAC NPU, JSSC 2023: 4.26 TFLOPS/W FP16": "https://ieeexplore.ieee.org/document/9916240",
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
    return 1e-12 * (macs * MAC_PJ[end] + main_ops * MAIN_OP_PJ[end])
