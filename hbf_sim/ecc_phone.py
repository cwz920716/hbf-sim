"""Exploratory: how the phone's 1T K2 token time and power move with ECC.

Asked for on 2026-12-27 ("我觉得性能关键是ecc", then "顺带扫 ECC"). The base is the
phone case the 12-27 rerun centres on (``phone_package.LOCALITY_BASE``: the 3 µs die, P2,
all levers, 32 dies), at the middle energy end with wordline optimisation (``mid_wl``,
3.5 W) and the optimistic one (``opt_wl``, 6 W).

Swept, each against a source or marked as a placeholder (``SOURCES``):

1. Raw bit error rate (RBER) from 1e-6 (the phone preset) to 3e-3, for each ECC variant:
   ``none`` (no ECC: the model takes the flipped bits, tolerance only), ``inorder`` (decode
   before compute), ``cfirst`` (compute first, decode only codewords whose syndrome is not
   zero) and ``through`` (speculate and patch: compute on raw data, push corrections through
   afterwards).
2. Decode latency ``t_dec`` 0.5 / 2 / 10 µs per codeword.
3. Code strength: BCH-class t = 8 / 16 / 32 / 64 bits per 1 KB codeword. A hard-decision
   LDPC code corrects far more than t = 64 (``SOURCES``); t = 64 stands in for it in timing.

Decoders per die are raised until the decoder load kappa is at most ``KAPPA_TARGET``, as in
``hbf_sim.explore``. Decoder energy is added to the flash read energy per sensed bit:
a syndrome check on every sensed bit, plus a full decode on every codeword decoded. The
time per token is max(simulated time, energy per token / power), as in ``phone_package``.
Nothing here is a measurement of this design.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

from .ecc import CodeModel
from .explore import KAPPA_TARGET, configure, kappa_cfg, scaled_decoders, simulate
from .phone_package import (ENDS, LOCALITY_BASE, PHONE_DRAM_GBPS, PHONE_IO_GBPS, POWER_W,
                            Case, energy_per_token_J, flash_pj, hold_pages, power_floor_s)
from .phone_target import PRESET
from .placeholders import UNCALIBRATED

# Decoder energy, pJ per bit of a codeword that is decoded in full (syndrome, error locator,
# search, correction). "pess" is the one measured figure found: a concatenated-BCH decoder at
# 65 nm. "mid" scales it to a 16 nm class bonded CMOS by C x V^2 (about 0.3 x 0.44); "opt" is
# a placeholder a further 4x lower.
E_DEC_PJ = {"opt": 0.1, "mid": 0.4, "pess": 2.74}
# Syndrome check, pJ per sensed bit: every codeword needs one to know whether it is clean.
# No published figure found: placeholders.
E_SYN_PJ = {"opt": 0.01, "mid": 0.05, "pess": 0.2}
# Area of one decoder, mm^2: hard-decision LDPC bit-flipping decoder at 16 nm (19.3 Gb/s, 4 KB).
DEC_MM2 = 0.120
ENERGY_ENDS = ("opt_wl", "mid_wl")
DEC_END_FOR = {"opt_wl": "opt", "mid_wl": "mid"}

SOURCES = {
    "BCH decoder 2.74 pJ/bit, 17.7 Gb/s, 65 nm (measured)":
        "Lee et al., IEEE JSSC 48(10):2531-2540, 2013 (concatenated BCH for MLC NAND)",
    "LDPC bit-flipping decoder 0.120 mm^2, 19.3 Gb/s, 16 nm, 4 KB":
        "Liu, Liao, Chang, UP-GDBF, IEEE OJCAS 3:228-236, 2022, doi 10.1109/OJCAS.2022.3209152",
    "LDPC decoder 2.97 mm^2, 38.64 Gb/s at RBER 1.456%, 28 nm, 2 KB":
        "A 38.64-Gb/s Large-CPM 2-KB LDPC Decoder for NAND Flash, IEEE OJCAS 2022 (DOAJ record)",
    "decode latency range 0.5-10 µs":
        "4 KB at 19.3 Gb/s is 1.7 µs and 1 KB at 17.7 Gb/s is 0.46 µs (throughput time, above); "
        "soft-decision decoding needs extra senses (several µs each): 10 µs end is a placeholder",
    "model tolerance: random bit flips at BER 3e-4 collapse about 3-5% of trials":
        "Liu and Chen, Rotated Robustness (LLM weights, random bit-flip injection)",
}
NOT_FOUND = [
    "energy per bit of a hard-decision LDPC decoder for NAND (both LDPC papers give area and "
    "throughput only)",
    "syndrome-check energy on its own",
    "a decoder built on the CMOS bonded under a NAND array",
]

RBERS = (1e-6, 1e-5, 1e-4, 3e-4, 1e-3, 3e-3)


@dataclass(frozen=True)
class EccCase:
    part: str
    rber: float
    variant: str
    t_dec_us: float = 2.0
    t: int = 16


def cases(reduced: bool = False) -> list[EccCase]:
    if reduced:
        return [EccCase("rber", 1e-6, "none"), EccCase("rber", 1e-4, "through")]
    out = [EccCase("rber", 1e-6, "none")]
    out += [EccCase("rber", r, v) for r in RBERS for v in ("inorder", "cfirst", "through")]
    out += [EccCase("t_dec", r, v, td) for r in (1e-6, 1e-4) for v in ("cfirst", "through")
            for td in (0.5, 10.0)]
    out += [EccCase("code", r, "through", 2.0, t) for r in (1e-4, 1e-3, 3e-3) for t in (8, 32, 64)]
    return out


def evaluate(e: EccCase, base: Case = LOCALITY_BASE, moe_layers: int | None = 6) -> dict:
    lev = replace(base.scenario.levers(base.n_dies), io_GBps=PHONE_IO_GBPS)
    cfg = configure(PRESET, lev, base.scenario.model).with_(
        dram_GBps=PHONE_DRAM_GBPS, rber=e.rber, ecc_variant=e.variant, t_dec_us=e.t_dec_us, t=e.t)
    cfg = cfg.with_(decoders=scaled_decoders(cfg.with_(decoders=1)))
    r = simulate(cfg, lev, moe_layers)
    code = CodeModel(cfg.codeword_bytes, cfg.t, cfg.page_bytes, cfg.rber)
    sensed, dram, t = r["flash_bytes_sensed_per_token"], r["dram_bytes_per_token"], r["T_token_s"]
    cw_bits = code.n_bits
    row = {"part": e.part, "rber": e.rber, "variant": e.variant, "t_dec_us": e.t_dec_us,
           "t": e.t, "parity_share": 1 - code.data_bits / code.n_bits,
           "p_err": code.p_err(), "p_unc": code.p_unc(),
           "decoders_per_die": cfg.decoders if e.variant != "none" else 0,
           "kappa": kappa_cfg(cfg) if e.variant != "none" else 0.0,
           "T_sim_s": t, "sensed_GB": sensed / 1e9, "dram_GB": dram / 1e9,
           "decodes_per_token": r["decodes_per_token"],
           "resenses_per_token": r["resenses_per_token"],
           "unc_per_token": sensed / cfg.codeword_bytes * code.p_unc(),
           "status": UNCALIBRATED}
    row["decoder_mm2_per_die"] = row["decoders_per_die"] * DEC_MM2
    hold = hold_pages(cfg, base.n_dies)
    for end in ENERGY_ENDS:
        fk, pk = ENDS[end]
        dk = DEC_END_FOR[end]
        if e.variant == "none":
            ecc = 0.0
        else:
            dec_bits = r["decodes_per_token"] * cw_bits
            ecc = E_SYN_PJ[dk] + (dec_bits / (8 * sensed) if sensed else 0.0) * E_DEC_PJ[dk]
        fpj = flash_pj(cfg, fk, hold)
        row[f"flash_pj_{end}"] = fpj
        row[f"ecc_pj_{end}"] = ecc
        row[f"E_token_J_{end}"] = energy_per_token_J(sensed, dram, fpj + ecc)
        row[f"T_{end}_s"] = max(t, power_floor_s(sensed, dram, fpj + ecc, POWER_W[pk]))
    return row


def run_all(cs: list[EccCase], moe_layers: int | None = 6, workers: int | None = None) -> list[dict]:
    workers = workers or max(1, os.cpu_count() or 2)
    if workers == 1:
        return [evaluate(c, moe_layers=moe_layers) for c in cs]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(evaluate, cs, [LOCALITY_BASE] * len(cs), [moe_layers] * len(cs),
                           chunksize=1))


def holds(row: dict, none_T: float, tol: float = 0.05) -> bool:
    """Speculate and patch holds: the dies' own time (power aside) within ``tol`` of the
    no-ECC time, and fewer than 0.01 uncorrectable codewords per token (each is sensed
    again, then goes to the controller). The decoders' energy is shown on its own."""
    return row["T_sim_s"] <= none_T * (1 + tol) and row["unc_per_token"] < 0.01


def _ms(v: float) -> str:
    return f"{v * 1e3:.0f}"


def report(rows: list[dict]) -> str:
    none = next((r for r in rows if r["variant"] == "none"), None)
    none_T = none["T_sim_s"] if none else float("nan")
    L = ["# 手机 1T K2：ECC 扫描（2026-12-27）", "",
         "探索性结果，未校准（UNCALIBRATED）。基准：3 µs die、P2、全部手段、32 die；"
         f"中间端加字线优化（mid_wl，{POWER_W['mid']} W）与乐观端加字线优化（opt_wl，{POWER_W['high']} W）。"
         f"每 die 的解码器数量自动加到解码负载 κ ≤ {KAPPA_TARGET}。"
         "ECC 能耗 = 每个感测位的校验子检查（syndrome check）+ 每个完整解码的码字位 × 解码能耗。", ""]
    if none:
        L += [f"无 ECC（none，只靠模型容错）：只看 die {_ms(none['T_sim_s'])} ms，"
              f"中间加字线 {_ms(none['T_mid_wl_s'])} ms，乐观加字线 {_ms(none['T_opt_wl_s'])} ms。", ""]
    L += ["## 1. 原始误码率（RBER）× ECC 方式（t_dec 2 µs，t = 16）", "",
          "| RBER | 方式 | 码字出错率 | 每 token 不可纠码字 | 每 die 解码器 | 只看 die (ms) | "
          "ECC pJ/bit 中间 | 中间加字线 (ms) | 乐观加字线 (ms) | 推测修补成立 |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if r["part"] != "rber" or r["variant"] == "none":
            continue
        ok = "是" if holds(r, none_T) else "否"
        ok = ok if r["variant"] == "through" else "—"
        L.append(f"| {r['rber']:g} | {r['variant']} | {r['p_err']:.3g} | {r['unc_per_token']:.2g} | "
                 f"{r['decoders_per_die']} | {_ms(r['T_sim_s'])} | {r['ecc_pj_mid_wl']:.2f} | "
                 f"{_ms(r['T_mid_wl_s'])} | {_ms(r['T_opt_wl_s'])} | {ok} |")
    L += ["", "## 2. 解码延迟（decode latency）", "",
          "| RBER | 方式 | t_dec (µs) | 每 die 解码器 | 只看 die (ms) | 中间加字线 (ms) |",
          "| --- | --- | --- | --- | --- | --- |"]
    pick = [r for r in rows if r["part"] == "t_dec" or
            (r["part"] == "rber" and r["rber"] in (1e-6, 1e-4) and r["variant"] in ("cfirst", "through"))]
    for r in sorted(pick, key=lambda r: (r["rber"], r["variant"], r["t_dec_us"])):
        L.append(f"| {r['rber']:g} | {r['variant']} | {r['t_dec_us']:g} | {r['decoders_per_die']} | "
                 f"{_ms(r['T_sim_s'])} | {_ms(r['T_mid_wl_s'])} |")
    L += ["", "## 3. 码强度（每 1 KB 码字可纠 t 位；through）", "",
          "| RBER | t | 校验位占比 | 每 token 不可纠码字 | 只看 die (ms) | 中间加字线 (ms) | 推测修补成立 |",
          "| --- | --- | --- | --- | --- | --- | --- |"]
    pick = [r for r in rows if r["variant"] == "through" and r["rber"] in (1e-4, 1e-3, 3e-3)
            and r["t_dec_us"] == 2.0]
    for r in sorted(pick, key=lambda r: (r["rber"], r["t"])):
        L.append(f"| {r['rber']:g} | {r['t']} | {r['parity_share']:.1%} | {r['unc_per_token']:.2g} | "
                 f"{_ms(r['T_sim_s'])} | {_ms(r['T_mid_wl_s'])} | {'是' if holds(r, none_T) else '否'} |")
    L += ["", "## 解码器能耗与面积（来源）", "",
          f"- 完整解码 pJ/bit：乐观 {E_DEC_PJ['opt']}、中间 {E_DEC_PJ['mid']}、悲观 {E_DEC_PJ['pess']}。"
          "悲观 2.74 是 65 nm 实测；中间按 C×V² 缩到 16 nm 级；乐观是占位值。",
          f"- 校验子检查 pJ/bit（每个感测位）：{E_SYN_PJ['opt']} / {E_SYN_PJ['mid']} / {E_SYN_PJ['pess']}，占位值。",
          f"- 每个解码器面积 {DEC_MM2} mm²（16 nm 硬判决 LDPC 实测），BCH 没找到面积。", ""]
    L += [f"- {k}：{v}" for k, v in SOURCES.items()]
    L += ["", "没找到：" + "；".join(NOT_FOUND) + "。", ""]
    return "\n".join(L)


def ecc_phone(out_dir: str | Path, moe_layers: int | None = 6, workers: int | None = None,
              reduced: bool = False) -> list[dict]:
    out_dir = Path(out_dir)
    rows = run_all(cases(reduced), moe_layers, workers)
    from .sweep import write_csv
    write_csv(rows, out_dir / "ecc_phone.csv")
    (out_dir / "ecc_phone.md").write_text(report(rows))
    return rows
