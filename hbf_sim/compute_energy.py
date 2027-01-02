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


# Integer datapaths on the bonded CMOS, pJ per MAC, asked for on 2027-01-02 ("我们只需要int4 mac和fp32
# accum", "可能也要int8xint4"). Both change the activations from BF16 (see docs), so they are options,
# not the default. Sources:
# - opt: OzMAC (arXiv 2402.19376) baseline MAC synthesized in TSMC N5 at 500 MHz: INT8 x INT8 0.167 pJ,
#   INT4 x INT4 0.031 pJ (Table V). INT8 x INT4 is not given; 0.076 interpolates the two linearly in
#   (weight bits x activation bits), a guess.
# - mid: Johnson, "Rethinking floating point for deep learning" (arXiv 1811.01721) Table 3, 28 nm,
#   0.81 V, 500 MHz: int8/32 MAC PE 283 uW = 0.566 pJ, of which the 8-bit multiply is 0.216 pJ. INT8 x
#   INT4 halves the multiply (0.458) and INT4 x INT4 quarters it (0.404), accumulator and registers kept:
#   guesses on a sourced total.
# - pess: the whole int8/32 PE, 0.566 pJ, whatever the width.
# FP32 accumulation: products are summed as integers and each partial sum is scaled and added in FP32
# once per weight-scale group. One FP32 FMA (pJ): mid = Johnson's FP16 FMA PE (1358 uW / 500 MHz =
# 2.72 pJ) x Horowitz (ISSCC 2014) FP32 / FP16 mult + add = 4.6 / 1.5, so 8.3; opt = that x the N5 /
# 28 nm ratio of the INT8 MAC (0.167 / 0.566), so 2.5. Both derived.
INT_MAC_PJ = {"w4a8": {"opt": 0.076, "mid": 0.458, "pess": 0.566},
              "w4a4": {"opt": 0.031, "mid": 0.404, "pess": 0.566}}
FP32_FMA_PJ = {"opt": 2.46, "mid": 8.34, "pess": 8.34}


def int_mac_pj(kind: str, group: int | None) -> dict:
    """pJ per MAC by end for an integer datapath; ``group`` = inputs per weight scale (None = one scale
    per output channel, where the FP32 step is once per ~7K inputs and is left out)."""
    return {e: v + (FP32_FMA_PJ[e] / group if group else 0.0) for e, v in INT_MAC_PJ[kind].items()}


def energy_J(macs: float, main_ops: float, end: str, mac_pj: dict | None = None) -> float:
    return 1e-12 * (macs * (mac_pj or MAC_PJ)[end] + main_ops * MAIN_OP_PJ[end])
