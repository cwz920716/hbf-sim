"""Exploratory: how fast K2 (1T) can run inside what a phone can hold and cool.

Asked for on 2026-12-23. The user chose the standard K2 over K2-phone ("那就用标准版本，不要
缩小版"), asked to work out the phone's package and power limits first ("那就先算这个"), then,
after the first version, asked for a recompute from scratch with every input checked again
("重算一遍，从头开始"), and then, finding 10 pJ/bit high, asked for the read energy to be
built up from the array ("重算"; see ``hbf_sim.flash_energy``). Like ``hbf_sim.explore`` this is exploration, not judging (plan
section 4).

Two limits are applied on top of the simulated time per token:

1. **Dies.** A phone carries one storage package. The densest phone package on record holds
   16 stacked dies (``PACKAGE``). A 32-die stack (shipped for SSDs, not phones) is the
   generous case.
2. **Power.** Each token senses ``flash_bytes_sensed_per_token`` from the arrays and moves
   ``dram_bytes_per_token`` through DRAM. At an energy per bit for each, a sustained power
   budget caps the token rate: ``T >= E_token / P``. The time per token is the larger of the
   simulated time and that floor. The compute in the bonded CMOS, the SoC and the display are
   left out, so the floor is optimistic.

The simulation uses the phone preset with two values replaced by checked ones: DRAM bandwidth
(``PHONE_DRAM_GBPS``) and the flash-to-SoC vector link (``PHONE_IO_GBPS``). Every value carries
its source in ``SOURCES``; what was looked for and not found is in ``NOT_FOUND``. None is a
measurement of this design.
"""

from __future__ import annotations

import itertools
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .config import make_config
from .flash_energy import array_params, per_bit
from .read_disturb import pages_per_block, refresh_summary
from .layout import build_plan
from .explore import INT4_DRAM_BYTES, configure, p2_flash_bytes, simulate
from .phone_target import CACHE_GB, PRESET, Scenario, min_dies
from .placeholders import UNCALIBRATED

TARGET_S = 0.020

# Package limits.
PACKAGE = {
    "dies_phone": 16,  # Samsung 1TB eUFS (2019): 16 stacked 512Gb dies, the most on record
    "dies_generous": 32,  # Kioxia 32-die stack (2025): under 2 mm, shipped for SSDs only
    "height_mm": 0.85,  # Kioxia UFS 4.1 1TB (2025): 9.0 x 13.0 x 0.85 mm; die count unpublished
    "phone_max_TB": 2.0,  # iPhone 17 Pro Max (2025): largest phone storage on sale
}

# Flash read energy per bit sensed comes from ``flash_energy.per_bit`` (array built up from
# bitlines, wordlines and sense amplifiers, plus the die's periphery for its tR). The earlier
# whole-die figures are kept for comparison only.
FLASH_PJ_PER_BIT_EARLIER = {
    "isscc2025": 10.0,  # Kioxia ISSCC 2025 1Tb TLC, as cited by an imec review (second-hand)
    "datasheet_4plane": 24.0,  # Frontgrade UT81NDQ512G8T: SLC, 4 planes, whole die at 3.3 V
    "datasheet_1plane": 50.0,  # same datasheet, 1 plane
}
DRAM_PJ_PER_BIT = 4.0  # Micron LPCAMM2 (LPDDR5X) technical brief, module level

# Sustained power for the memory, in W. The whole phone's budget is given to flash and DRAM,
# so even the low end is optimistic for this design.
POWER_W = {
    "high": 6.0,  # whole phone in games, measured (Dame Tech via Notebookcheck, 2025): 5.4-7.2 W
    "mid": 3.5,  # Electronics Cooling (2015): 45 C skin limit, 2.2-3.5 W, 3.8 W at best spreading
    "low": 2.2,  # same study, a typical phone without a large spreader
}

# Interface values replacing the phone preset's placeholders in this module only.
PHONE_DRAM_GBPS = 84.8  # LPDDR5X at 5300 MHz (Snapdragon 8 Elite Gen 5) x 64-bit bus (assumed)
PHONE_DRAM_GB = 16  # common flagship; up to 24 GB supported (same product brief)
PHONE_IO_GBPS = 4.64  # UFS 4.1 maximum data rate (Kioxia UFS 4.1); the preset's 8 GB/s was a guess

# The ends reported: (flash_energy end, power key). "knobs" is the array with every design knob
# of ``flash_energy.KNOB_LIST`` applied: a target, not a device.
# "_wl" ends add the four wordline levers of ``flash_energy.WL_REAL`` (asked for on 2026-12-23,
# "Wordline能不能优化"); "knobs" has every knob at its far end, layers kept at 300.
ENDS = {"opt": ("low", "high"), "mid": ("mid", "mid"), "pess": ("high", "low"),
        "opt_wl": ("low_wl", "high"), "mid_wl": ("mid_wl", "mid"), "pess_wl": ("high_wl", "low"),
        "knobs": ("knobs", "high")}
# "_rf" ends: the "_wl" ends plus the refresh that read disturb forces (``read_disturb``),
# at that end's read-count limit and program energy (asked for on 2026-12-23, "查读干扰上限").
RF_ENDS = {"opt_rf": "opt", "mid_rf": "mid", "pess_rf": "pess"}

SOURCES = {
    "Samsung 1TB eUFS (2019), 16 dies": "https://news.samsung.com/global/samsung-breaks-"
                                        "terabyte-threshold-for-smartphone-storage-with-"
                                        "industrys-first-1tb-embedded-universal-flash-storage",
    "Kioxia 32-die package (2025)": "https://www.kioxia.com/en-jp/business/topics/"
                                    "32die-assembly-technology-202509.html",
    "Kioxia UFS 4.1 (sizes, 4640 MB/s)": "https://www.kioxia.com/en-jp/business/memory/"
                                         "mlc-nand/ufs4.html",
    "iPhone 17 Pro Max 2 TB (2025)": "https://www.macrumors.com/2025/09/09/"
                                     "iphone-17-lineup-starts-256gb-storage/",
    "Frontgrade UT81NDQ512G8T datasheet (2022), ICC1 and tR": "https://www.frontgrade.com/"
                                                              "sites/default/files/documents/"
                                                              "datasheet-ut81ndq512g8t.pdf",
    "imec review citing Kioxia ISSCC 2025, ~10 pJ/bit": "https://imec-publications.be/server/"
                                                        "api/core/bitstreams/c6fc0f40-0432-"
                                                        "486b-bbdc-fb85f4e470e8/content",
    "Kioxia ISSCC 2025 summary (29% less read energy)": "https://www.kioxia.com/en-jp/rd/"
                                                        "technology/topics/topics-83.html",
    "Samsung UFS 4.0, 6.0 MB/s per mA (package check)": "https://www.cnx-software.com/2022/05/"
                                                        "04/samsung-ufs-4-0-storage-4200-mb-"
                                                        "s-read-speeds-1tb-capacity/",
    "Micron LPCAMM2 brief, 4 pJ/bit": "https://smtnet.com/library/files/upload/"
                                      "lpddr5x-camm2-technical-brief.pdf",
    "Electronics Cooling (2015), 2.2-3.8 W at 45 C": "https://www.electronics-cooling.com/2015/"
                                                     "11/a-figure-of-merit-for-smart-phone-"
                                                     "thermal-management/",
    "Notebookcheck (2025), phones in games 5.4-7.2 W": "https://www.notebookcheck.net/Apple-"
                                                       "iPhone-16-Pro-Max-outshines-Galaxy-S25-"
                                                       "Ultra-in-gaming-efficiency-and-thermals-"
                                                       "with-Wuthering-Waves-and-Genshin-"
                                                       "Impact.957565.0.html",
    "FlashPower (Mohan et al. 2013), V_BL swing 0.7 V, V_read 4.5 V":
        "https://cseweb.ucsd.edu/~swanson/papers/TransOnCAD2013.pdf",
    "Ko et al. 2026 (V-NAND CIM model: 0.1 fF/um, 3 fF/um2, 5 V, 325 fJ)":
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC13109473/",
    "Cai et al. DSN 2015, read disturb vs V_pass (2Y nm planar MLC)": "https://arxiv.org/abs/1805.03283",
    "SanDisk US7606079, lower read pass voltage on unprogrammed wordlines":
        "https://patents.google.com/patent/US7606079",
    "Snapdragon 8 Elite Gen 5 brief (LPDDR5X 5300 MHz, 24 GB, UFS 4.1)":
        "https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/"
        "Snapdragon-8-Elite-Gen-5-product-brief.pdf",
}

NOT_FOUND = [
    "Kioxia ISSCC 2025 原文（read energy 的绝对值）：IEEE Xplore 要付费，ResearchGate 没有全文，"
    "Kioxia 官网只给相对值 29%。10 pJ/bit 是 imec 综述转引的。",
    "200 层以上 die 的读电流（ICC1）：Micron、Samsung、SK hynix、Kioxia 的数据手册都不公开。"
    "能公开下载的最新一份是 Frontgrade 的（标注 B17A，推测是 Micron 64 层）。",
    "手机持续功耗（sustained power）的正式测量：没找到近两年的论文。评测给的是游戏时整机功耗，"
    "不写测多久；TechPowerUp、ComputerBase、AnandTech 的页面抓不下来。",
    "UFS 4.1 封装里有几个 die：Kioxia、Samsung、SK hynix 的产品页都不写。16 die 是 2019 年 "
    "Samsung 1TB eUFS 公布的数。",
    "手机里闪存到 SoC 比 UFS 更快的链路：没有在售产品。UFS 5.0 规格是 10.8 GB/s，还没上市。",
    "能引用的“阵列感测 1 到 10 pJ/bit”：FlashPower、Ko 等 2026、Jang 等、NITRO、Tanzawa 2018 都只给公式或"
    "相对比例。3D NAND 位线、字线电容和读电压泵效率也没有公开实测值。",
    "子块数减少的面积代价：没找到。",
    "3D NAND pSLC 的读干扰上限（刷新前读多少次）、写一页的能耗和写入时间：没有公开实测；"
    "用的是平面 SLC 的数和厂商经验值。",
]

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
    zipf: float = 1.0

    @property
    def scenario(self) -> Scenario:
        spec, cache = LEVER_SETS[self.levers]
        return Scenario("k2", self.die, self.p2, spec, cache, self.zipf)


def bytes_breakdown(model: str = "k2") -> dict:
    """Bytes per token from the model's shape alone, before any lever: what the flash must
    sense, what DRAM must read, and what DRAM must hold. Uniform routing, no cache, one
    token per pass. Weights in DRAM are INT4 (as ``Scenario.levers`` sets)."""
    cfg = make_config(PRESET, model)
    s = cfg.shape
    wbytes = s.routed_format.bits / 8
    expert = s.expert_params * wbytes
    shared = s.shared_params * wbytes
    routed = s.n_moe * s.top_k * expert
    shared_all = s.n_moe * s.n_shared * shared
    attn = s.attn_params * wbytes
    dense = s.n_dense * s.dense_ffn_params * wbytes
    head = s.embed_params * wbytes
    kv = sum(a.kv_bytes_per_ctx for a in s.attn) * cfg.context
    p2 = p2_flash_bytes(cfg)
    dram_w = (s.attn_params + s.n_dense * s.dense_ffn_params + s.embed_params) * INT4_DRAM_BYTES
    return {
        "expert_MB": expert / 1e6, "experts_flash_GB": cfg.sizes.total_bytes / 1e9,
        "routed_GB": routed / 1e9, "shared_GB": shared_all / 1e9,
        "attn_GB": attn / 1e9, "dense_GB": dense / 1e9, "head_GB": head / 1e9,
        "kv_GB": kv / 1e9, "p2_extra_GB": p2 / 1e9,
        "sensed_p1_GB": (routed + shared_all) / 1e9,
        "sensed_p2_GB": (routed + shared_all + p2) / 1e9,
        "dram_read_p1_GB": (dram_w + kv) / 1e9, "dram_read_p2_GB": kv / 1e9,
        "dram_hold_p1_GB": (dram_w + kv) / 1e9,
        "dram_hold_p1_cache_GB": (dram_w + kv) / 1e9 + CACHE_GB,
    }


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
    for die, p2, lev in itertools.product(("ro2", "ro3", "ro5", "qlc"), (True, False), LEVER_SETS):
        for n in die_caps:
            c = Case(die, p2, lev, n)
            if n >= min_dies(c.scenario):
                out.append(c)
    return out


def run_case(c: Case, moe_layers: int | None = 6):
    """``phone_target.run_at`` with the checked DRAM bandwidth and vector link; also returns
    the config, whose planes, page size and tR set the flash energy per bit."""
    lev = replace(c.scenario.levers(c.n_dies), io_GBps=PHONE_IO_GBPS)
    cfg = configure(PRESET, lev, c.scenario.model).with_(dram_GBps=PHONE_DRAM_GBPS)
    return simulate(cfg, lev, moe_layers), cfg


def hold_pages(cfg, n_dies: int) -> float:
    """Pages one plane reads of one expert in a row (one wordline ramp), in the config's layout:
    the planes read every expert's phase A, then every expert's phase B, so each phase of each
    expert is one run. Top-8 experts stand for any eight under L1, where all stripe alike."""
    plan = build_plan(cfg.sizes, n_dies, cfg.planes, cfg.page_bytes, cfg.layout,
                      list(range(1, cfg.sizes.model.top_k + 1)))
    a, b = plan.pages_a, plan.pages_b
    return float((a.sum() + b.sum()) / ((a > 0).sum() + (b > 0).sum()))


def flash_pj(cfg, end: str, hold: float = 1.0) -> float:
    return per_bit(end, cfg.planes, cfg.page_bytes, cfg.tR_us, hold)["total"]


def evaluate(c: Case, moe_layers: int | None = 6) -> dict:
    r, cfg = run_case(c, moe_layers)
    sensed, dram, t = r["flash_bytes_sensed_per_token"], r["dram_bytes_per_token"], r["T_token_s"]
    row = {**asdict(c), "scenario": c.scenario.label, "min_dies_capacity": min_dies(c.scenario),
           "flash_TB": r["flash_TB"], "T_sim_s": t, "sensed_GB": sensed / 1e9,
           "dram_GB": dram / 1e9, "status": UNCALIBRATED}
    hold = row["hold_pages"] = hold_pages(cfg, c.n_dies)
    for end, (fk, pk) in ENDS.items():
        fpj = flash_pj(cfg, fk, hold)
        e = energy_per_token_J(sensed, dram, fpj)
        row[f"flash_pj_{end}"] = fpj
        row[f"E_token_J_{end}"] = e
        row[f"T_{end}_s"] = max(t, power_floor_s(sensed, dram, fpj, POWER_W[pk]))
    stored = cfg.sizes.total_bytes + (p2_flash_bytes(cfg) if c.p2 else 0.0)
    for end, base in RF_ENDS.items():
        fk, pk = ENDS[f"{base}_wl"]
        p = array_params(fk, hold)
        pages = pages_per_block(p.n_wl, p.sub_blocks)
        rf0 = refresh_summary(pages, 1.0, 1.0, cfg.tR_us, base)
        fpj = row[f"flash_pj_{base}_wl"] + rf0["refresh_pj_per_bit"]
        t_rf = t * (1.0 + rf0["program_time_share"])  # planes also busy programming
        T = max(t_rf, power_floor_s(sensed, dram, fpj, POWER_W[pk]))
        rf = refresh_summary(pages, sensed / T, stored, cfg.tR_us, base)
        row[f"flash_pj_{end}"] = fpj
        row[f"T_{end}_s"] = T
        row[f"refresh_interval_s_{end}"] = rf["refresh_interval_s"]
        row[f"program_share_{end}"] = rf["program_time_share"]
        row[f"wear_hours_{end}"] = rf["hours_of_generation_to_wear_out"]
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
    b = bytes_breakdown()
    pw = POWER_W
    L = ["# K2（1T）在手机封装和功耗限制下最快多少（从头重算，探索性，未校准）", "",
         "由 `python -m hbf_sim phone-package` 生成。不按 plan 第 4 节评判。每行先用模拟器算"
         "每个 token 的时间（只受 die 数限制），再加功耗下限：每个 token 从闪存阵列感测"
         "（sense）的字节和经过 DRAM 的字节乘以每 bit 能耗，除以持续功耗（sustained power）"
         "预算。取两者较大的。主芯片、显示屏和键合 CMOS 里的计算都没算，所以功耗下限偏乐观。",
         "", "## 每个 token 要读多少字节（只按模型形状算，不加任何手段）", "",
         f"- 一个专家（expert）：3 × 7168 × 2048 参数 × 4.5 bit = {b['expert_MB']:.2f} MB；"
         f"闪存里全部专家 {b['experts_flash_GB']:.1f} GB",
         f"- 路由专家（routed）：60 层 × top-8 × {b['expert_MB']:.2f} MB = {b['routed_GB']:.2f} GB",
         f"- 共享专家（shared）：60 层 × 1 = {b['shared_GB']:.2f} GB",
         f"- P1 闪存感测合计：**{b['sensed_p1_GB']:.2f} GB/token**",
         f"- P2 再把注意力（attention）{b['attn_GB']:.2f} GB、第 0 层稠密 FFN "
         f"{b['dense_GB']:.2f} GB、LM head {b['head_GB']:.2f} GB 放进闪存："
         f"**{b['sensed_p2_GB']:.2f} GB/token**",
         f"- KV cache 每 token 读 {b['kv_GB']:.2f} GB（上下文 8192）",
         f"- DRAM 每 token 读：P1 {b['dram_read_p1_GB']:.2f} GB（INT4 权重加 KV），"
         f"P2 {b['dram_read_p2_GB']:.2f} GB（只有 KV）",
         f"- DRAM 要放下：P1 {b['dram_hold_p1_GB']:.2f} GB，加 {CACHE_GB:g} GB 专家缓存是 "
         f"{b['dram_hold_p1_cache_GB']:.2f} GB（手机 {PHONE_DRAM_GB} GB）",
         "", "投机解码（speculative decoding）不减少每 token 的感测量：5 个位置的专家并集约 39 个，"
         "平均每次只确认约 3.36 个 token。Zipf 路由加缓存把一部分字节从闪存挪到 DRAM。",
         "", "## 用到的数和出处", "",
         f"- 手机单个封装 die 数：{PACKAGE['dies_phone']}（宽松：{PACKAGE['dies_generous']}）",
         "- 闪存读能耗（read energy）：按 `hbf_sim/flash_energy.py` 逐项算（阵列 + 外围），"
         "随 die 的 plane 数、页大小和 tR 变；见下表“每 bit 能耗”",
         f"- DRAM：{DRAM_PJ_PER_BIT:g} pJ/bit",
         f"- 持续功耗：{pw['high']:g} / {pw['mid']:g} / {pw['low']:g} W，全给内存（偏乐观）",
         f"- DRAM 带宽 {PHONE_DRAM_GBPS:g} GB/s，闪存到 SoC 的向量 I/O {PHONE_IO_GBPS:g} GB/s",
         "- 乐观 = 阵列低端 + 6 W；中间 = 阵列中间 + 3.5 W；悲观 = 阵列高端 + 2.2 W；"
         "加“字线”的三端再用上字线四条优化（连读不放电、导通电压 3.5 V、2 个子块、泵 0.6、"
         "电荷回收 0.3）；加“刷新”的三端再加上读干扰的刷新（`hbf_sim/read_disturb.py`：刷新前读 480 万 / "
         "100 万 / 10 万次，写加擦 0.44 / 0.7 / 1.06 nJ/bit，写一页 200 µs）；"
         "旋钮 = 所有设计旋钮推到头、层数保持 300 + 6 W（目标，不是器件）", ""]
    L += [f"- {k}: {v}" for k, v in SOURCES.items()]
    L += ["", "## 查过但没找到的", ""] + [f"- {x}" for x in NOT_FOUND]
    L += ["", "## 每种组合", "",
          "| 组合 | die 数 | SLC TB | 只看 die（ms） | 感测 GB/token | DRAM GB/token | "
          "连读页数 | 每 bit 能耗（pJ，乐观 / 中间 / 悲观） | 加字线（pJ） | 旋钮（pJ） | "
          "乐观 / 中间 / 悲观（ms） | 加字线（ms） | 加字线和刷新（pJ） | 加字线和刷新（ms） | "
          "中间刷新间隔（分钟） | 旋钮（ms） | "
          "20 ms 需要的闪存能耗（pJ/bit，6 W / 3.5 W） |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in sorted(rows, key=lambda r: (r["n_dies"], r["T_opt_s"])):
        L.append(f"| {r['scenario']} | {r['n_dies']} | {r['flash_TB']:.2f} | "
                 f"{r['T_sim_s'] * 1e3:.0f} | {r['sensed_GB']:.1f} | {r['dram_GB']:.1f} | "
                 f"{r['hold_pages']:.0f} | "
                 f"{r['flash_pj_opt']:.1f} / {r['flash_pj_mid']:.1f} / {r['flash_pj_pess']:.1f} | "
                 f"{r['flash_pj_opt_wl']:.1f} / {r['flash_pj_mid_wl']:.1f} / "
                 f"{r['flash_pj_pess_wl']:.1f} | {r['flash_pj_knobs']:.2f} | "
                 f"{r['T_opt_s'] * 1e3:.0f} / {r['T_mid_s'] * 1e3:.0f} / "
                 f"{r['T_pess_s'] * 1e3:.0f} | {r['T_opt_wl_s'] * 1e3:.0f} / "
                 f"{r['T_mid_wl_s'] * 1e3:.0f} / {r['T_pess_wl_s'] * 1e3:.0f} | "
                 f"{r['flash_pj_opt_rf']:.1f} / {r['flash_pj_mid_rf']:.1f} / "
                 f"{r['flash_pj_pess_rf']:.1f} | {r['T_opt_rf_s'] * 1e3:.0f} / "
                 f"{r['T_mid_rf_s'] * 1e3:.0f} / {r['T_pess_rf_s'] * 1e3:.0f} | "
                 f"{r['refresh_interval_s_mid_rf'] / 60:.0f} | "
                 f"{r['T_knobs_s'] * 1e3:.0f} | "
                 f"{_pj(r['pj_needed_20ms_high'])} / {_pj(r['pj_needed_20ms_mid'])} |")
    return "\n".join(L) + "\n"


LOCALITY_BASE = Case("ro3", True, "opt", 32)  # the fastest middle case, P2, all levers


def locality_cases(base: Case = LOCALITY_BASE) -> list[tuple[str, Case]]:
    """The base case at the Zipf exponents PACER's hits imply (``routing_locality``), beside
    uniform routing with the same cache and the Zipf 1 the earlier results assumed."""
    from .routing_locality import PACER_CACHE_SHARE, PACER_HITS, fitted_exponents

    out = [("均匀路由（无局部性）", replace(base, zipf=0.0)), ("以前假设 Zipf 1", replace(base, zipf=1.0))]
    for k, (lo, hi) in fitted_exponents().items():
        f = PACER_CACHE_SHARE[k]
        out.append((f"PACER {PACER_HITS[0]:.0%}，缓存占 {f:.0%}", replace(base, zipf=lo)))
        out.append((f"PACER {PACER_HITS[1]:.0%}，缓存占 {f:.0%}", replace(base, zipf=hi)))
    seen, uniq = set(), []
    for label, c in out:
        if c.zipf not in seen:
            seen.add(c.zipf)
            uniq.append((label, c))
    return uniq


def locality_report(pairs: list[tuple[str, dict]]) -> str:
    from .routing_locality import PACER_NOTES, routed_hit_rate

    cfg = make_config(PRESET, "k2")
    from .explore import cached_per_layer
    routed_cached = max(0, cached_per_layer(cfg, CACHE_GB) - 1)  # the shared expert comes first
    L = ["", "## 专家路由局部性：按 PACER 校准（2026-12-27）", "",
         "PACER 测到 batch 1 时 53% 到 90% 的读已在缓存里，但那是 B200 封装的大缓存（约占专家的三成）加预测保护；"
         f"手机的 {CACHE_GB:g} GB 缓存每层只放共享专家和 {routed_cached} 个路由专家（384 个里）。"
         "所以不直接搬命中率，而是反推路由的 Zipf 指数：缓存占专家 10% / 30% / 50% 时，"
         "要多偏的路由才能有 PACER 的命中率；再看这个指数下手机缓存能命中多少。"
         "PACER 的命中里有一部分是预取的，所以反推的指数偏高（偏乐观）。", ""]
    L += [f"- {a}：{b}" + (f"，{c}" if c else "") for a, b, c in PACER_NOTES]
    L += ["", "| 情形 | Zipf 指数 | 手机缓存命中（路由专家） | 只看 die（ms） | 感测 GB/token | 中间加字线（ms） | 乐观加字线（ms） |",
          "| --- | --- | --- | --- | --- | --- | --- |"]
    for label, r in pairs:
        h = routed_hit_rate(round(r["zipf"], 4), routed_cached)
        L.append(f"| {label} | {r['zipf']:g} | {h:.0%} | {r['T_sim_s'] * 1e3:.0f} | {r['sensed_GB']:.1f} | "
                 f"{r['T_mid_wl_s'] * 1e3:.0f} | {r['T_opt_wl_s'] * 1e3:.0f} |")
    return "\n".join(L) + "\n"


def phone_package(out_dir: str | Path, moe_layers: int | None = 6, workers: int | None = None,
                  reduced: bool = False) -> list[dict]:
    out_dir = Path(out_dir)
    cs = [Case("qlc", True, "opt", 16)] if reduced else cases()
    rows = run_all(cs, moe_layers, workers)
    loc = locality_cases(Case("qlc", True, "opt", 16) if reduced else LOCALITY_BASE)
    loc_rows = run_all([c for _, c in loc], moe_layers, workers)
    from .sweep import write_csv
    write_csv(rows, out_dir / "phone_package.csv")
    write_csv(loc_rows, out_dir / "phone_locality.csv")
    (out_dir / "phone_package.md").write_text(
        report(rows) + locality_report([(lab, r) for (lab, _), r in zip(loc, loc_rows)]))
    return rows
