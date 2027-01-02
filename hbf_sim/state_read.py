"""Exploratory: read time by wordline and block state, and per-token expert count and bit width.

Asked for on 2026-12-28 ("把前两条加进模拟器"), from the weekly related-work report:

1. **HBFound** (Xu, Li, Xie, arXiv 2612.39128): a 3D NAND read is not a fixed tR. A plane keeps
   the wordline and block of its last read; another page on the same wordline takes about 250 ns,
   another wordline of the same block about 350 ns, another block 4 to 6 us (SLC-mode 3D NAND
   above 200 layers, measured characteristics the paper cites). The simulator adds 290 ns of
   command setup and 20 ns of waiting to the fast reads. The paper's layout keeps successive
   pages block-local; its scheduler reorders reads. Here ``flash.StateTiming`` times every page
   by that state inside the event simulator, with three placements of a layer's experts on a
   plane: by expert id (co-activated experts rarely share a block), half the run boundaries in
   the same block, and all co-activated experts of a phase in one block (an upper bound; K2's
   co-activation statistics are not known). A block switch keeps the die's own tR (3 us for the
   read-optimised die), not HBFound's 5 us.

   Faster reads leave the bonded datapath (``t_mac = beta_p * tR``, 1.5 us a page) as the limit,
   so each placement is also run with the datapath sized to the fast read
   (``beta_p * (t_blk + t_cmd)``). Energy: the periphery's share follows the mean sense time per
   page (``flash_energy.periphery_pj_per_bit`` with that time as tR), and the wordline ramp is
   shared by the pages read per block opening (``hold``). The bitline, cell and sense-amplifier
   parts do not change. HBFound models no energy; both rules are this module's assumptions.

2. **Joint expert count and precision per token** (Lee, Kim, Han, arXiv 2612.31103): each token
   and MoE layer picks how many experts and which bit width each gets, under an average bit
   budget B (bits summed over the token's experts, scales not counted). Qwen3-30B-A3B, top-8 at
   4 bits would cost 32; at B = 10 the runtime used 3.31 experts on average (their Table 1).
   Routed-expert bytes sensed scale by (B + 0.5 K) / (8 x 4.5), with K2's 0.5 bit of scale per
   weight. Applied first order (flash time by bytes sensed), as ``llm_nand`` does; the DRAM side
   of the expert cache is left unchanged. It replaces PR #13's gate-score precision (both choose
   each expert's precision), so the two are compared, not stacked. Accuracy is the paper's, on
   Qwen3-30B-A3B; not checked on K2.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from pathlib import Path

from .compute_energy import energy_J, per_position
from .explore import configure, simulate
from .flash_energy import MID_V_BL
from .llm_nand import BITPLANE_AGGR, BITPLANE_REAL, END_LABEL, ENDS, per_bit
from .phone_package import (DRAM_PJ_PER_BIT, LOCALITY_BASE, PHONE_DRAM_GBPS, PHONE_IO_GBPS,
                            Case, bytes_breakdown, hold_pages, power_floor_s)
from .periphery_bitline import ALL_BITLINE, PERIPHERY
from .phone_target import PRESET
from .placeholders import UNCALIBRATED

BASES = {"fav": LOCALITY_BASE, "plain": Case("ro3", True, "none", 32)}
BASE_LABEL = {"fav": "投机解码 + Zipf 路由 + 8 GB 缓存（中间档基准）", "plain": "无投机、均匀路由、无缓存"}

ST = {"read_timing": "state"}


def _mac(t_blk_us: float = 0.35, t_cmd_us: float = 0.31, beta_p: float = 0.5) -> float:
    return beta_p * (t_blk_us + t_cmd_us)


# (key, label, config changes)
READS = [
    ("fixed", "固定 tR（旧模型）", {}),
    ("id", "按状态计时，按专家编号摆放", {**ST, "state_layout": "id"}),
    ("half", "按状态计时，一半共同激活同块", {**ST, "state_layout": "coact_half"}),
    ("coact", "按状态计时，共同激活全部同块（上限）", {**ST, "state_layout": "coact"}),
    ("id_dp", "按编号摆放 + 数据通路配快读", {**ST, "state_layout": "id", "t_mac_us": _mac()}),
    ("half_dp", "一半同块 + 数据通路配快读", {**ST, "state_layout": "coact_half", "t_mac_us": _mac()}),
    ("coact_dp", "全部同块 + 数据通路配快读", {**ST, "state_layout": "coact", "t_mac_us": _mac()}),
    ("coact_dp_slow", "全部同块 + 数据通路，快读慢一倍（500 / 700 ns）",
     {**ST, "state_layout": "coact", "t_wl_us": 0.5, "t_blk_us": 0.7, "t_mac_us": _mac(0.7)}),
    ("coact_dp_b64", "全部同块 + 数据通路，每块只有 64 页",
     {**ST, "state_layout": "coact", "pages_per_block": 64, "t_mac_us": _mac()}),
]
REDUCED_READS = ("fixed", "id", "coact_dp")


@dataclass(frozen=True)
class Joint:
    key: str
    label: str
    routed_x: float
    note: str


def _joint_x(budget: float, k: float, scale_bits: float = 0.5) -> float:
    return (budget + scale_bits * k) / (8 * (4 + scale_bits))


JOINTS = [
    Joint("none", "不改", 1.0, ""),
    Joint("count6", "每 token 只算前 6 个专家（8 个里留 2/3），不降位宽（减专家，不用）", 6 / 8,
          "Steimle 等 2026（arXiv 2609.25809）：12 个细粒度 MoE 上留 ⌈2K/3⌉ 个专家平均保住 98.8% 的分数，"
          "Qwen3-30B-A3B 从 67.49 到 66.79；再少掉得快（8 留 3 时数学和代码只剩 73.6%）。K2 上没验证"),
    Joint("count331", "每 token 平均 3.31 个专家，不降位宽（减专家，不用）", 3.31 / 8,
          "3.31 是按 token 选个数和位宽那篇在预算 10 bit 下的个数；不降位宽时精度没有出处，按上一条看会掉很多"),
    Joint("bitplane_real", "门控分数降精度，可达（PR #13，HOBBIT；降位宽，不用）", BITPLANE_REAL,
          "30% 专家 2 bit、3% 跳过"),
    Joint("bitplane_aggr", "门控分数降精度，激进（PR #13，MatMoE；降位宽，不用）", BITPLANE_AGGR, "平均 2.75 bit"),
    Joint("joint10", "按 token 选个数和位宽，预算 10 bit（降位宽，不用）", _joint_x(10, 3.31),
          "论文表 1：平均 3.31 个专家；比 BF16 掉 1.3 到 3.0 个百分点（论文的整体范围）"),
    Joint("joint8", "按 token 选个数和位宽，预算 8 bit（降位宽，不用）", _joint_x(8, 3.31 * 0.8),
          "专家个数按预算比例假设为 2.65（占位）"),
]
REDUCED_JOINTS = ("none", "count6", "joint10")

SOURCES = {
    "HBFound (Xu, Li, Xie, arXiv 2612.39128, 2026-12-23)": "https://arxiv.org/abs/2612.39128",
    "VLSI Korea summary of HBFound (latencies, setup 290 ns + 20 ns)": "https://www.vlsi.kr/en/hbfound-hbf-en/",
    "Haque & Mossa, on-chip charge pump design for 3D NAND (Integration 2023)": "https://www.sciencedirect.com/science/article/abs/pii/S0167926023001359",
    "Makino & Tanzawa, 30% power reduction by 1.2 V I/O supply to BL path (PrimeAsia 2022)": "https://shizuoka.repo.nii.ac.jp/record/14281/files/221114001.pdf",
    "Danesh & Heydari, analysis of charge-pump multi-stage DC-DC converters": "https://par.nsf.gov/servlets/purl/10295589",
    "Kioxia UFS 4.0/4.1 product page (VCC, VCCQ)": "https://www.kioxia.com/en-jp/business/memory/mlc-nand/ufs4.html",
    "Tanzawa & Makino, low-power BL path from 1.2 V VDDQ (JLPEA 2024)": "https://www.mdpi.com/2079-9268/14/1/12",
    "Tanzawa, NAND flash design for 30% power reduction (FMS 2024)": "https://files.futurememorystorage.com/proceedings/2024/20240807_SUST-202-1_Tanzawa.pdf",
    "On-chip charge pump design for 3D NAND, industry perspective (Integration 2023; power shares)": "https://www.sciencedirect.com/science/article/abs/pii/S0167926023001359",
    "Micron, sensing for all bit line architecture (US8169830; BL clamped at 0.5 V below 400 nA)": "https://uspto.report/patent/grant/8,169,830",
    "Adaptive bitline voltage countermeasure for neighbor wordline interference in 3D NAND (Sensors 2023; Vbl 0.5 V in read)": "https://pmc.ncbi.nlm.nih.gov/articles/PMC10051062/",
    "SanDisk, dynamic bit line voltage and sensing time enhanced read (US10741257)": "https://patents.google.com/patent/US10741257",
    "FlashPower (Mohan et al., TCAD 2013; V_BL 0.7 V)": "https://cseweb.ucsd.edu/~swanson/papers/TransOnCAD2013.pdf",
    "Kim et al., embedded NAND flash CIM in logic process (JSSC 2021; BL 0.8 V, not real NAND)": "https://people.ece.umn.edu/groups/VLSIresearch/papers/2021/JSSC21_NAND.pdf",
    "Lee, Kim, Han, joint expert count and precision (arXiv 2612.31103, 2026-12-18)": "https://arxiv.org/abs/2612.31103",
}
NOT_FOUND = [
    "HBFound 原文 PDF 没读到（抓取服务限流），时延取自摘要和 VLSI Korea 的转述；转述说是论文引用的 200 层以上 SLC 模式实测，没说出自哪颗芯片",
    "每条字线几个串、每块多少页：没找到 XL-FLASH 的数，占位 4 和 256（另跑 64 页）",
    "位线 0.5 V 对感测裕量和误码率（RBER）的定量代价：没找到；商用 3D NAND 数据手册不给读时位线电平",
    "K2 的专家共同激活统计：没有，按编号摆放和全部同块是两端",
    "按 token 选个数和位宽：只有预算 10 bit 的平均专家数（3.31）；预算 8 bit 的个数是按比例假设的",
]


def _cfg(c: Case, **kw):
    lev = replace(c.scenario.levers(c.n_dies), io_GBps=PHONE_IO_GBPS)
    cfg = configure(PRESET, lev, c.scenario.model).with_(dram_GBps=PHONE_DRAM_GBPS, **kw)
    return cfg, lev


def run_read(base_key: str, read_key: str, moe_layers: int | None = 6,
             m: int | None = None, context: int | None = None, alpha: float | None = None) -> dict:
    """``m`` (draft positions per pass), ``context`` and ``alpha`` (acceptance per draft token)
    override the base case when given."""
    c = BASES[base_key]
    kw = dict(next(r[2] for r in READS if r[0] == read_key))
    if context is not None:
        kw["context"] = context
    cfg, lev = _cfg(c, **kw)
    if m is not None:
        lev = replace(lev, m=m)
    if alpha is not None:
        lev = replace(lev, alpha=alpha)
    r = simulate(cfg, lev, moe_layers)
    tau = r["tau"] if r["tau"] > 0 else 1.0
    shared = bytes_breakdown()["shared_GB"] * 1e9 / tau
    moe = r["moe_bytes_sensed_per_token"]
    if cfg.read_timing == "state":
        hold = 1.0 / max(r["open_share"], 1e-9)
        t_eff = r["mean_sense_us"]
    else:
        hold, t_eff = hold_pages(cfg, c.n_dies), cfg.tR_us
    pos = lev.m / tau  # positions computed per token kept
    cp = {k: v * pos for k, v in per_position(cfg).items()}
    return {"base": base_key, "read": read_key, "T_sim": r["T_token_s"],
            "flash_s": r["moe_flash_s"] + r["attn_flash_s"] + r["other_flash_s"],
            "routed": moe - shared, "shared": shared,
            "rest": r["flash_bytes_sensed_per_token"] - moe, "dram": r["dram_bytes_per_token"],
            "planes": cfg.planes, "page": cfg.page_bytes, "tR_us": cfg.tR_us, "hold": hold,
            "t_eff_us": t_eff, "open_share": r["open_share"], "same_wl_share": r["same_wl_share"],
            "t_mac_us": cfg.t_mac_us or cfg.beta_p * cfg.tR_us, "n_dies": c.n_dies, **cp}


@dataclass(frozen=True)
class Lever:
    """A change that cuts read energy: array parameters lowered (``llm_nand.per_bit``), a
    factor on the periphery energy, and extra time per sensed page (``switch_ns``, the supply
    switch before sensing). ``source``: 有出处 / 占位 / 无出处."""
    key: str
    label: str
    array: dict
    periph_x: float = 1.0
    switch_ns: float = 0.0
    source: str = "占位"


_PER = {lab: f for lab, f, _ in PERIPHERY}
_P12, _PADV = "外围逻辑和偏置改由 1.2 V（VCCQ）供电", "先进工艺键合 CMOS：0.8 V，电流减半"
# Periphery supply. The datasheet fit is at VCC 3.3 V; phone NAND runs VCC 2.4-2.7 V (Kioxia UFS 4.1),
# so x2.55/3.3 with the same current (an assumption). Moving the whole periphery to 1.2 V has no
# source: Makino & Tanzawa (2022) keep VDD at 3 V because it feeds the charge pumps and 3 V logic,
# and an N-stage Dickson pump draws (N+1) x Iout from VDD (Danesh & Heydari), so for a given output
# its input power does not fall with VDD. Kept only as a reference.
# Breakdown (Haque & Mossa, Integration 2023, industry NAND; not split by read and write): charge
# pumps ~40%, controller 22%, sensing regulator 13%, ADC/reference generator 9%, the rest ~16%.
# Pumps keep their input power when VCC drops; the others draw their current from VCC.
PUMP, CTRL_REF, SENSE_REG, REST = 0.40, 0.22 + 0.09, 0.13, 0.16
_V25 = 2.55 / 3.3
PER25 = PUMP + (CTRL_REF + SENSE_REG + REST) * _V25
# Controller and reference from VCCQ 1.2 V as well (the breakdown is sourced; the move is not).
PER25_CTL12 = PUMP + (SENSE_REG + REST) * _V25 + CTRL_REF * 1.2 / 3.3
# Tanzawa & Makino (JLPEA 2024; FMS 2024): bitline charged to about 0.5 V from VDDQ 1.2 V instead
# of a 3 V supply; bitline path -55% (SPICE) to -59% (180 nm test chip, estimated); an N-well
# switch of about 100 ns before sensing (+2% on a 5 us bitline access); area about 0.1%. Sense
# margin is kept by boosting the sense node to 2 V (no number); no bit-error data.
PRE_SWITCH_NS = 100.0
_PRE = {"v_dd": 1.2, "v_bl": 0.7}
_PRE05 = {"v_dd": 1.2, "v_bl": 0.5}
LEVERS = [
    Lever("none", f"不改（位线 {MID_V_BL:g} V，模型默认值）", {}, source="—"),
    Lever("bl07", "位线电平 0.7 V（FlashPower 的值，旧默认）", {"v_bl": 0.7}, source="只有 FlashPower 2013"),
    Lever("pre12", "位线预充取自 1.2 V，位线 0.7 V，每次读多 100 ns 切换", _PRE,
          switch_ns=PRE_SWITCH_NS, source="预充有出处；0.7 V 位线没有 3D NAND 出处"),
    Lever("pre12_bl05", "位线预充取自 1.2 V，位线 0.5 V（论文的电平），每次读多 100 ns 切换", _PRE05,
          switch_ns=PRE_SWITCH_NS, source="有出处（Tanzawa 2024；0.5 V 是常规读电平）"),
    Lever("swing05", "位线电平 0.5 V（常规读电平）", {"v_bl": 0.5},
          source="有出处（四处一致：常规读电平）"),
    Lever("swing03", "位线摆幅 0.3 V（只作对照）", {"v_bl": 0.3}, source="无出处"),
    Lever("bl_all", "位线手段全用（预充 1.2 V、摆幅 0.3 V、分段、少挂串、感测放大器省电）", ALL_BITLINE,
          switch_ns=PRE_SWITCH_NS, source="大半占位"),
    Lever("per25", "外围用手机 NAND 的 2.5 V 供电（电荷泵不省）", {}, PER25,
          source="供电和分解有出处，非泵部分电流不变是假设"),
    Lever("per25_ctl12", "外围 2.5 V + 控制器和参考电路改由 1.2 V 供电", {}, PER25_CTL12,
          source="分解有出处，改 1.2 V 是占位"),
    Lever("per12", "外围全改 1.2 V 供电（只作对照）", {}, _PER[_P12], source="无出处"),
    Lever("per_adv", "外围用先进工艺键合 CMOS（0.8 V、电流减半）", {}, _PER[_PADV], source="占位"),
    Lever("pre12_per25", "位线预充 1.2 V（位线 0.7 V）+ 外围 2.5 V", _PRE, PER25, PRE_SWITCH_NS,
          "预充和外围分解有出处"),
    Lever("pre12_bl05_per25", "位线预充 1.2 V（位线 0.5 V）+ 外围 2.5 V", _PRE05, PER25, PRE_SWITCH_NS,
          "预充和外围分解有出处"),
    Lever("pre12_bl05_per25_ctl12", "位线预充 1.2 V（位线 0.5 V）+ 外围 2.5 V，控制器和参考 1.2 V", _PRE05,
          PER25_CTL12, PRE_SWITCH_NS, "控制器改 1.2 V 是占位"),
    Lever("pre12_per12", "位线预充 1.2 V（位线 0.7 V）+ 外围 1.2 V（只作对照）", _PRE, _PER[_P12],
          PRE_SWITCH_NS, "外围无出处"),
    Lever("pre12_bl05_per12", "位线预充 1.2 V（位线 0.5 V）+ 外围 1.2 V（只作对照）", _PRE05, _PER[_P12],
          PRE_SWITCH_NS, "外围无出处"),
    Lever("swing05_per25", "位线摆幅 0.5 V + 外围 2.5 V", {"v_bl": 0.5}, PER25,
          source="摆幅和外围分解有出处"),
]
# The main configuration. 2026-12-31 the user: "不能降精度", so no lever that lowers bit width.
# Then "减专家也不行": every token keeps its 8 experts at 4 bits ("none"). The other joints,
# count-only and count plus bit width, stay in the joint table only as a comparison.
LEVER_READ, LEVER_JOINT = "coact_dp", "none"
LEVER_JOINTS = ("none",)


# When the die's periphery (charge pumps, regulators, references, controller) draws. Its
# current is a fixed draw while the die is active (the datasheet fit in ``flash_energy``), so its
# energy is that power times the time it stays on. "sense": only while a page is being sensed
# (lower bound). "flash": while the die's planes are in the flash part of each layer, gaps
# included, because a fast read needs the wordline and block bias held (the main rule). "die":
# for the whole die-only time, I/O and main-chip waits included (upper bound).
PERIPH_RULES = ("sense", "flash", "die")
PERIPH_LABEL = {"sense": "只在感测时开", "flash": "读闪存期间一直开", "die": "整个只看 die 时间都开"}
MAIN_RULE = "flash"


def periphery_die_w(planes: int, page: int, tR_us: float) -> float:
    """Periphery power of one die with all planes reading, W."""
    e = per_bit("mid_wl", planes, page, tR_us, 1.0)
    return e["periphery"] * 1e-12 * planes * page * 8 / (tR_us * 1e-6)


def evaluate(s: dict, j: Joint, lv: Lever = LEVERS[0]) -> dict:
    if lv.switch_ns:
        # Every sensed page waits for the supply switch: the flash part stretches by the ratio
        # of sense times (an upper bound where the datapath, not sensing, sets the pace).
        f = (s["t_eff_us"] + lv.switch_ns * 1e-3) / s["t_eff_us"]
        s = {**s, "T_sim": s["T_sim"] + s["flash_s"] * (f - 1), "flash_s": s["flash_s"] * f}
    sensed0 = s["routed"] + s["shared"] + s["rest"]
    sensed = s["routed"] * j.routed_x + s["shared"] + s["rest"]
    flash = s["flash_s"] * sensed / sensed0
    T_die = s["T_sim"] - s["flash_s"] + flash
    p_die = periphery_die_w(s["planes"], s["page"], s["tR_us"]) * lv.periph_x
    row = {"base": s["base"], "read": s["read"], "joint": j.key, "lever": lv.key, "sensed_GB": sensed / 1e9,
           "dram_GB": s["dram"] / 1e9, "T_die_ms": T_die * 1e3, "flash_ms": flash * 1e3,
           "t_eff_us": s["t_eff_us"], "hold": s["hold"], "open_share": s["open_share"],
           "same_wl_share": s["same_wl_share"], "t_mac_us": s["t_mac_us"],
           "periph_die_W": p_die}
    for end, (ak, pw) in ENDS.items():
        e = per_bit(ak, s["planes"], s["page"], s["t_eff_us"], s["hold"], lv.array)
        arr = e["total"] - e["periphery"]
        e_mac = energy_J(s.get("macs_routed", 0.0) * j.routed_x + s.get("macs_other", 0.0),
                         s.get("main_ops", 0.0), end, s.get("mac_pj"))  # 0 for a hand-built s
        e_rest = 8 * (sensed * arr + s["dram"] * DRAM_PJ_PER_BIT) * 1e-12 + e_mac
        per = {"sense": 8 * sensed * e["periphery"] * lv.periph_x * 1e-12,
               "flash": s["n_dies"] * p_die * flash,
               "die": s["n_dies"] * p_die * T_die}
        for rule in PERIPH_RULES:
            T = max(T_die, (e_rest + per[rule]) / pw)
            sfx = "" if rule == MAIN_RULE else f"_{rule}"
            row[f"T_{end}{sfx}_ms"] = T * 1e3
        row[f"pj_{end}"] = arr + per[MAIN_RULE] / (8 * sensed) * 1e12
        row[f"periph_{end}"] = per[MAIN_RULE] / (8 * sensed) * 1e12
        row[f"E_{end}_mJ"] = (e_rest + per[MAIN_RULE]) * 1e3
        row[f"E_mac_{end}_mJ"] = e_mac * 1e3
    return row


def run(reduced: bool = False, moe_layers: int | None = 6) -> list[dict]:
    bases = ("fav",) if reduced else ("fav", "plain")
    reads = [r[0] for r in READS if not reduced or r[0] in REDUCED_READS]
    joints = [j for j in JOINTS if not reduced or j.key in REDUCED_JOINTS]
    rows = []
    for b in bases:
        for rk in reads:
            s = run_read(b, rk, moe_layers)
            for j in joints:
                rows.append(evaluate(s, j))
                if rk == LEVER_READ and j.key in LEVER_JOINTS:
                    rows += [evaluate(s, j, lv) for lv in LEVERS[1:]]
    return rows


def _ms(r: dict) -> str:
    return " / ".join(f"{r[f'T_{e}_ms']:.0f}" for e in ENDS)


def report(rows: list[dict]) -> str:
    rl = {k: l for k, l, _ in READS}
    jl = {j.key: j.label for j in JOINTS}
    L = ["# 按字线和块状态计时，加按 token 选专家个数和位宽（探索性，未校准）", "",
         "由 `python -m hbf_sim state-read` 生成。基线是手机 32 颗读优化 die（tR 3 µs、每颗 16 个 plane、"
         "4 KiB 页）、标准 1T K2、P2。token 时间取模拟器的时间（只看 die）和功耗下限（读能耗 ÷ 持续功耗）"
         "中较大的；乐观 = 阵列低端 + 6 W，中间 = 阵列中间 + 3.5 W，悲观 = 阵列高端 + 2.2 W，"
         "都带字线优化（和 `llm-nand` 同一套三端）。", "",
         "## 术语", "",
         "- 字线（wordline）：一层存储单元共用的栅极线；读一页要把它升到读电压。",
         "- 块（block）：一起擦除的一组页；读时块里其余字线都要升到导通电压（pass voltage）。",
         "- 串（string）：沿位线（bitline）竖直串起的一列单元；同一条字线横跨几个串，每个串一页。",
         "- 状态相关读延迟（state-dependent read latency）：plane 记得上一次读的字线和块，"
         "读同一字线的另一页约 250 ns，同块另一字线约 350 ns，换块要整个 tR（HBFound）。快读另加 310 ns 命令开销。",
         "- 开块（block opening）：换到另一块的读，按整个 tR 计；“开块占比”是这种读占全部读的比例。",
         "- 共同激活（co-activation）：同一 token 同一层一起被选中的专家；把它们摆进同一块，"
         "读完一个接着读下一个就不用换块。",
         "- 数据通路（datapath）：键合 CMOS 上每个 plane 的乘加单元；原来按每页 0.5 × tR = 1.5 µs 配，"
         "读变快后它成了瓶颈，“配快读”指把它按 0.5 × 660 ns = 0.33 µs 一页配。",
         "- 外围（periphery）：die 上电荷泵、稳压器、参考电压、控制器等。它们按固定电流耗电，"
         "所以能耗等于功率乘开着的时间（每颗 die 全部 plane 在读时约 0.18 W）。",
         "- 外围耗电规则：主结果按“读闪存期间一直开”算（快读要保持字线和块的偏置电压，读的间隙也开着；"
         "层与层之间要换块，可以关）。下界“只在感测时开”，上界“整个只看 die 时间都开”（包括等 IO 和主芯片）。"
         "固定 tR 的旧模型也按同一规则算，并且算了乘加能耗，所以它的中间档和 `llm-nand` 里的不一样。",
         "- 位线预充（bitline precharge）：感测前把位线充到一个电压；位线摆幅（bitline swing）：感测时位线电压的变化幅度。"
         "位线电容大，这两项决定位线能耗。",
         "- 比特预算（bit budget）：一个 token 在一层里所有被选专家位宽之和的平均上限；"
         "原来 top-8 × 4 bit 是 32。",
         "- 乘加能耗（MAC energy）：每 token 的能耗包括键合 CMOS 上的乘加（乐观 / 中间 / 悲观每次 "
         "0.31 / 1.09 / 1.5 pJ：FIGNA 15 nm 综合、KVNAND 键合 CMOS 20 nm、Horowitz 45 nm FP16）和主芯片的注意力、路由运算"
         "（每次运算 0.235 / 0.235 / 0.47 pJ，三星 4 nm 手机 NPU 的 FP16 实测，悲观档翻倍是猜的），"
         "自 2027-01-01 起算进去，2027-01-02 换了出处（`compute_energy`）。", ""]
    for b in dict.fromkeys(r["base"] for r in rows):
        br = [r for r in rows if r["base"] == b and r["lever"] == "none"]
        L += [f"## {BASE_LABEL[b]}", "",
              "### 读延迟按状态计时（模型不动）", "",
              "| 读模型 | 平均感测 µs/页 | 开块占比 | 只看 die ms | 每 bit pJ（中间档） | "
              "token 时间 ms（乐观 / 中间 / 悲观） | 中间档 token/s | 中间档范围 ms（下界 – 上界） |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for r in br:
            if r["joint"] != "none":
                continue
            L.append(f"| {rl[r['read']]} | {r['t_eff_us']:.2f} | {r['open_share'] * 100:.0f}% | "
                     f"{r['T_die_ms']:.1f} | {r['pj_mid']:.2f} | {_ms(r)} | {1e3 / r['T_mid_ms']:.1f} | "
                     f"{r['T_mid_sense_ms']:.0f} – {r['T_mid_die_ms']:.0f} |")
        L += ["", "### 加按 token 选个数和位宽（和 PR #13 的门控分数降精度对比）", "",
              "| 读模型 | 专家精度 | 感测 GB/token | 只看 die ms | token 时间 ms（乐观 / 中间 / 悲观） | 中间档 token/s | "
              "中间档范围 ms |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
        for r in br:
            if r["read"] not in ("fixed", "coact_dp", "id"):
                continue
            L.append(f"| {rl[r['read']]} | {jl[r['joint']]} | {r['sensed_GB']:.2f} | "
                     f"{r['T_die_ms']:.1f} | {_ms(r)} | {1e3 / r['T_mid_ms']:.1f} | "
                     f"{r['T_mid_sense_ms']:.0f} – {r['T_mid_die_ms']:.0f} |")
        heads = {"none": "每 token 固定 8 个专家、4 bit（不降精度、不减专家）", "count6": "只减专家个数：每 token 算前 6 个，4 bit 不变",
                 "joint10": "按 token 选个数和位宽，预算 10 bit（降位宽，旧主配置，只作对照）"}
        for jk in LEVER_JOINTS:
            lr = [r for r in rows if r["base"] == b and r["read"] == LEVER_READ and r["joint"] == jk]
            if len(lr) <= 1:
                continue
            lab = {lv.key: lv.label for lv in LEVERS}
            L += ["", f"### 省读能耗的手段（全部同块 + 数据通路配快读；{heads[jk]}）", "",
                  "中间档卡在功耗（只看 die 远小于 token 时间），所以要到 20 ms 得降每 token 的读能耗：3.5 W 下是 70 mJ。",
                  "", "| 手段 | 数的来源 | 每 bit pJ（中间档） | 每 token mJ（中间档） | 只看 die ms | "
                  "token 时间 ms（乐观 / 中间 / 悲观） | 中间档范围 ms（下界 – 上界） |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
            src = {lv.key: lv.source for lv in LEVERS}
            for r in lr:
                L.append(f"| {lab[r['lever']]} | {src[r['lever']]} | {r['pj_mid']:.2f} | {r['E_mid_mJ']:.0f} | "
                         f"{r['T_die_ms']:.1f} | {_ms(r)} | "
                         f"{r['T_mid_sense_ms']:.1f} – {r['T_mid_die_ms']:.1f} |")
        L.append("")
    L += ["## 每条的出处和说明", ""]
    L += [f"- {j.label}：路由专家字节 × {j.routed_x:.3f}。{j.note}" for j in JOINTS if j.key != "none"]
    L += ["- 换块的读用 die 自己的 tR（3 µs，XL-FLASH 第 3 代），不是 HBFound 的 5 µs；"
          "同字线和同块的 250 / 350 ns 是 200 层以上普通 SLC 模式的数，用在 XL-FLASH 上没验证，所以另跑了慢一倍的一档。",
          "- 外围能耗按开着的时间算、字线斜坡按每次开块读的页数分摊，这两条是本模块的假设，HBFound 没算能耗。"
          "外围按时间耗电的依据：数据手册给的是读忙时的电流（mA）；业界综述说电荷泵约占 NAND 总功耗 40%，"
          "控制器 22%，感测稳压 13%，参考电压 9%，都是偏置型电路。没找到按“只在感测时”和“整个读期间”拆分的数，"
          "三种规则是按电路原理定的上下界。",
          "- 位线预充取自 1.2 V：Tanzawa 与 Makino（JLPEA 2024，FMS 2024）把位线从 1.2 V 的 I/O 电源（VDDQ）充到约 0.5 V，"
          "原来取自 3 V。位线路径能耗省 55%（仿真）到 59%（180 nm 测试芯片，按实测推算），整颗 die 估计省 20% 到 40%；"
          "感测前要切一次电源，约 100 ns（按 5 µs 的位线访问时间约多 2%），面积约多 0.1%。感测裕量（sense margin）"
          "靠把感测节点升到 2 V 保住，没给数字，也没给误码率；测试芯片的位线和存储单元是电阻、电容和普通晶体管搭的，"
          "不是真 NAND。本模块按每页多 100 ns 算，闪存部分按感测时间等比拉长（数据通路是瓶颈时偏保守）。",
          "- 位线电平（读时位线被钳住的电压）：0.5 V 是常规读电平，不是降出来的。四处出处一致：Tanzawa 与 Makino（2024）"
          "“常规做法是从 3 V 的 VDD 给位线约 0.5 V”；Makino 与 Tanzawa（2022）表 I 位线 0.5 V / 0.4 V、单元电流 100 nA；"
          "Micron 全位线感测专利 US8169830 对 400 nA 以下的单元把位线钳在 0.5 V；3D NAND 邻近字线干扰的 TCAD 研究"
          "（Sensors 2023）读时位线 0.5 V。Tanzawa 给的上下限：太低单元电流进线性区（电流变小、位线访问变慢），"
          "太高易热载流子注入改变阈值电压。模型中间档的 0.7 V 来自 FlashPower（2013，平面 NAND 时代的功耗模型），"
          "Kim 等（JSSC 2021）的 0.8 V 是逻辑工艺搭的仿 3D NAND 测试芯片，都不是商用 3D NAND 的读电平。"
          "代价方面只找到方向：SanDisk 专利 US10741257 在低温单元电流不够时把位线每次升 50 mV（最多 300 mV）"
          "并把感测时间加长作数据恢复，说明位线低会让弱单元电流不够；但 0.5 V 本身是默认电平，没找到它对感测裕量"
          "或误码率（RBER）的定量代价。0.3 V 没有出处，只作对照。",
          "- 外围供电：模型的外围电流是 3.3 V 数据手册拟合的；手机 NAND 的核心电源 VCC 是 2.4 到 2.7 V（Kioxia UFS 4.1 规格），"
          "外围分解按 Haque 与 Mossa（Integration 2023，一款工业 NAND，不分读写）：电荷泵约 40%、控制器 22%、感测稳压器 13%、"
          "ADC 和参考电压 9%，其余约 16%。电荷泵输入功率不随 VCC 降，其余按电流不变随 VCC 降，所以 2.5 V 是 "
          "0.40 + 0.60 × 2.55 / 3.3 ≈ 0.86。控制器和参考改由 1.2 V 供电是占位。外围全改 1.2 V 没找到出处：Makino 与 Tanzawa（2022）特意把 VDD 留在 3 V，因为它给电荷泵"
          "（charge pump，把低电压升成读字线要的高电压）和 3 V 逻辑供电；N 级 Dickson 电荷泵从电源取 (N+1) 倍输出电流"
          "（Danesh 与 Heydari），输出电压一定时输入功率不随电源电压降，电源越低还要更多级、损耗更大。所以 1.2 V 只作对照。",
          "- 先进工艺键合 CMOS 是占位，数沿用 `periphery-bitline`。",
          "- 读变快后，专家缓存把更多命中留给闪存读（缓存按时间平衡，不看能耗），所以感测字节比固定 tR 时多 6% 到 10%。",
          f"- 位线读电平是配置项：configs/defaults.toml 的 mid_v_bl（现在 {MID_V_BL:g} V），单次运行可用环境变量 HBF_MID_V_BL 覆盖；"
          "0.7 V 是 FlashPower 的旧值，约 0.5 V 是常规读电平（D93）。",
          "- 2026-12-31 用户说“不能降精度”：主配置改成专家全部 4 bit、top-8；降位宽的手段（PR #13 门控分数降精度、"
          "按 token 选位宽）只留作对照。用户又说“减专家也不行”：每 token 固定 8 个专家，减专家个数也只留作对照。",
          "- 按 token 选个数和位宽：精度掉多少是论文在 Qwen3-30B-A3B 上的结果，K2 上没验证；"
          "它和门控分数降精度都在决定每个专家的位宽，所以只比较不叠加；专家缓存的 DRAM 读没跟着减（保守）。", ""]
    L += ["## 没找到的", ""] + [f"- {x}" for x in NOT_FOUND]
    L += ["", "## 出处链接", ""] + [f"- {k}: {v}" for k, v in SOURCES.items()]
    L += ["", f"状态：{UNCALIBRATED}。", ""]
    return "\n".join(L)


def state_read(out_dir: str | Path, reduced: bool = False, moe_layers: int | None = 6) -> list[dict]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = run(reduced, moe_layers)
    with open(out_dir / "state_read.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out_dir / "state_read.md").write_text(report(rows))
    return rows
