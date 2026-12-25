"""Exploratory: how fast K2 (1T) can run inside what a phone can hold and cool.

Asked for on 2026-12-23. The user chose the standard K2 over K2-phone ("那就用标准版本，不要
缩小版"), then, told that the phone's 16-die limit in ``hbf_sim.phone_target`` was a
placeholder and that area and power were not modeled, asked to work that out first ("那就先
算这个"). Like ``hbf_sim.explore`` this is exploration, not judging (plan section 4).

Two limits are applied on top of the simulated time per token (``phone_target.run_at``):

1. **Dies.** A phone carries one storage package. The densest phone package on record holds
   16 stacked dies (``PACKAGE``). Two packages, or a 32-die stack, is the generous case.
2. **Power.** Each token senses ``flash_bytes_sensed_per_token`` from the arrays and moves
   ``dram_bytes_per_token`` through DRAM. At an energy per bit for each, a sustained power
   budget caps the token rate: ``T >= E_token / P``. The time per token is the larger of the
   simulated time and that floor. The compute in the bonded CMOS, the SoC and the display are
   left out, so the floor is optimistic.

Every value below carries its source. The sources are vendor pages, papers and one weak
forum figure (the phone's sustained power); none is a measurement of this design.
"""

from __future__ import annotations

import itertools
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .phone_target import Scenario, min_dies, run_at
from .placeholders import UNCALIBRATED

TARGET_S = 0.020

# Package limits, with sources.
PACKAGE = {
    "dies_phone": 16,  # Samsung 1TB eUFS (2019): 16 stacked 512Gb V-NAND, 11.5 x 13.0 mm
    "dies_generous": 32,  # Kioxia 32-die stack (2025): under 2 mm tall, for SSDs, not phones
    "height_mm": 1.0,  # Samsung UFS 4.0 (2022): 13 x 11 x 1 mm
    "phone_max_TB": 2.0,  # iPhone 17 Pro Max (2025): largest phone storage on sale, 2 TB
}

# Energy per bit, with sources. Low and high ends of what was found.
FLASH_PJ_PER_BIT = {
    "low": 8.0,  # HBFWeave (arXiv 2611.39751), citing a 2025 ISSCC 1Tb 3D flash among others
    "high": 102.4,  # FlashPower (DATE 2010), as used by arXiv 2508.06978: read energy / page size
}
DRAM_PJ_PER_BIT = 4.0  # Micron LPCAMM2 (LPDDR5X) technical brief: 4 pJ/bit

# Sustained power, with sources. Weak: a forum figure relayed by a news site.
POWER_W = {
    "phone": 6.0,  # Wccftech (2025), from an r/iphone thread: about 6 W before hands get hot
    "half": 3.0,  # half of that for the memory, the rest for the SoC and display (placeholder)
}

SOURCES = {
    "Samsung 1TB eUFS (2019)": "https://news.samsung.com/global/samsung-breaks-terabyte-threshold-"
                               "for-smartphone-storage-with-industrys-first-1tb-embedded-"
                               "universal-flash-storage",
    "Kioxia 32-die package (2025)": "https://www.kioxia.com/en-jp/business/topics/"
                                    "32die-assembly-technology-202509.html",
    "Samsung UFS 4.0 (2022)": "https://www.cnx-software.com/2022/05/04/"
                              "samsung-ufs-4-0-storage-4200-mb-s-read-speeds-1tb-capacity/",
    "iPhone 17 Pro Max 2 TB (2025)": "https://www.macrumors.com/2025/09/09/"
                                     "iphone-17-lineup-starts-256gb-storage/",
    "HBFWeave, 8 pJ/bit": "https://arxiv.org/html/2611.39751",
    "FlashPower via arXiv 2508.06978, 102.4 pJ/bit": "https://arxiv.org/pdf/2508.06978",
    "Micron LPCAMM2 brief, 4 pJ/bit": "https://smtnet.com/library/files/upload/"
                                      "lpddr5x-camm2-technical-brief.pdf",
    "Phone sustained power ~6 W (weak)": "https://wccftech.com/new-results-show-smartphone-"
                                          "thermal-capabilities-have-hit-a-wall-in-cooling-"
                                          "chipsets/",
    "Kioxia 1Tb TLC, 29 Gb/mm2": "https://www.kioxia.com/en-jp/rd/technology/topics/"
                                 "topics-83.html",
    "Kioxia 2Tb QLC, 37.6 Gb/mm2": "https://www.kioxia.com/en-jp/rd/technology/topics/"
                                   "topics-92.html",
}

LEVER_SETS = {  # (spec, cache): from the most optimistic to none
    "opt": ("free", "zipf+cache"),
    "spec": ("free", "none"),
    "draft": ("draft", "none"),
    "cache": ("none", "zipf+cache"),
    "none": ("none", "none"),
}


@dataclass(frozen=True)
class Case:
    die: str  # key of phone_target.DIES
    p2: bool
    levers: str  # key of LEVER_SETS
    n_dies: int

    @property
    def scenario(self) -> Scenario:
        spec, cache = LEVER_SETS[self.levers]
        return Scenario("k2", self.die, self.p2, spec, cache)


def energy_per_token_J(sensed_bytes: float, dram_bytes: float, flash_pj: float,
                       dram_pj: float = DRAM_PJ_PER_BIT) -> float:
    return 8.0 * (sensed_bytes * flash_pj + dram_bytes * dram_pj) * 1e-12


def power_floor_s(sensed_bytes: float, dram_bytes: float, flash_pj: float, power_w: float) -> float:
    """The shortest time per token the power budget allows."""
    return energy_per_token_J(sensed_bytes, dram_bytes, flash_pj) / power_w


def pj_needed(sensed_bytes: float, dram_bytes: float, power_w: float,
              t_s: float = TARGET_S) -> float:
    """The flash energy per bit at which the budget would allow ``t_s`` per token."""
    left = power_w * t_s - 8.0 * dram_bytes * DRAM_PJ_PER_BIT * 1e-12
    return max(0.0, left / (8.0 * sensed_bytes * 1e-12))


def cases(die_caps=(16, 32)) -> list[Case]:
    out = []
    for die, p2, lev in itertools.product(("ro3", "ro5", "qlc"), (True, False), LEVER_SETS):
        for n in die_caps:
            c = Case(die, p2, lev, n)
            if n >= min_dies(c.scenario):
                out.append(c)
    return out


def evaluate(c: Case, moe_layers: int | None = 6) -> dict:
    r = run_at(c.scenario, c.n_dies, moe_layers)
    sensed, dram, t = r["flash_bytes_sensed_per_token"], r["dram_bytes_per_token"], r["T_token_s"]
    row = {**asdict(c), "scenario": c.scenario.label, "min_dies_capacity": min_dies(c.scenario),
           "flash_TB": r["flash_TB"], "T_sim_s": t, "sensed_GB": sensed / 1e9,
           "dram_GB": dram / 1e9, "status": UNCALIBRATED}
    for fk, fpj in FLASH_PJ_PER_BIT.items():
        e = energy_per_token_J(sensed, dram, fpj)
        row[f"E_token_J_{fk}"] = e
        row[f"P_at_sim_W_{fk}"] = e / t
        for pk, pw in POWER_W.items():
            row[f"T_{fk}_{pk}_s"] = max(t, power_floor_s(sensed, dram, fpj, pw))
    for pk, pw in POWER_W.items():
        row[f"pj_needed_20ms_{pk}"] = pj_needed(sensed, dram, pw)
    return row


def run_all(cs: list[Case], moe_layers: int | None = 6, workers: int | None = None) -> list[dict]:
    workers = workers or max(1, os.cpu_count() or 2)
    if workers == 1:
        return [evaluate(c, moe_layers) for c in cs]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(evaluate, cs, [moe_layers] * len(cs), chunksize=1))


def _pj(v: float) -> str:
    return f"{v:.2f}" if v > 0 else "到不了（光 DRAM 就超）"


def report(rows: list[dict]) -> str:
    L = ["# K2（1T）在手机封装和功耗限制下最快多少（探索性，未校准）", "",
         "由 `python -m hbf_sim phone-package` 生成。不按 plan 第 4 节评判。每行先用模拟器算"
         "每个 token 的时间（只受 die 数限制），再加功耗下限：每个 token 从闪存阵列感测"
         "（sense）的字节和经过 DRAM 的字节乘以每 bit 能耗，除以持续功耗（sustained power）"
         "预算。取两者较大的。主芯片、显示屏和键合 CMOS 里的计算都没算，所以功耗下限偏乐观。",
         "", "## 用到的数和出处", ""]
    L += [f"- 手机单个封装 die 数：{PACKAGE['dies_phone']}（宽松：{PACKAGE['dies_generous']}）",
          f"- 闪存读能耗（read energy）：{FLASH_PJ_PER_BIT['low']:g} 到 "
          f"{FLASH_PJ_PER_BIT['high']:g} pJ/bit；DRAM：{DRAM_PJ_PER_BIT:g} pJ/bit",
          f"- 手机持续功耗：{POWER_W['phone']:g} W（弱出处）；只给内存一半："
          f"{POWER_W['half']:g} W（占位）", ""]
    L += [f"- {k}: {v}" for k, v in SOURCES.items()]
    L += ["", "## 每种组合", "",
          "| 组合 | die 数 | SLC TB | 只看 die（ms） | 感测 GB/token | 模拟速度下的功耗 W"
          "（8 / 102 pJ） | 6 W 下（ms，8 / 102 pJ） | 3 W 下（ms，8 / 102 pJ） | "
          "20 ms 需要的闪存能耗（pJ/bit，6 W） |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in sorted(rows, key=lambda r: (r["n_dies"], r["T_low_phone_s"])):
        L.append(f"| {r['scenario']} | {r['n_dies']} | {r['flash_TB']:.2f} | "
                 f"{r['T_sim_s'] * 1e3:.0f} | {r['sensed_GB']:.1f} | "
                 f"{r['P_at_sim_W_low']:.0f} / {r['P_at_sim_W_high']:.0f} | "
                 f"{r['T_low_phone_s'] * 1e3:.0f} / {r['T_high_phone_s'] * 1e3:.0f} | "
                 f"{r['T_low_half_s'] * 1e3:.0f} / {r['T_high_half_s'] * 1e3:.0f} | "
                 f"{_pj(r['pj_needed_20ms_phone'])} |")
    return "\n".join(L) + "\n"


def phone_package(out_dir: str | Path, moe_layers: int | None = 6, workers: int | None = None,
                  reduced: bool = False) -> list[dict]:
    out_dir = Path(out_dir)
    cs = [Case("qlc", True, "opt", 16)] if reduced else cases()
    rows = run_all(cs, moe_layers, workers)
    from .sweep import write_csv
    write_csv(rows, out_dir / "phone_package.csv")
    (out_dir / "phone_package.md").write_text(report(rows))
    return rows
