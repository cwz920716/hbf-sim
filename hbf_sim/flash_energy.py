"""Exploratory: the energy of one pSLC page read, built up from the array's parts.

Asked for on 2026-12-23. The user found 10 pJ/bit "a lot", pointed out that reading a whole
page is no waste here (the experts fill their pages), noted that raw array sensing is said to be
only 1 to 10 pJ/bit, and asked for a recompute ("重算"). This module splits the energy per bit
sensed into what the array itself costs and what the die's periphery costs while a read runs.
It is a first-order capacitive model, not a circuit simulation.

**Array (paid per bit, per read):**

- Bitline precharge: every bitline of the page is charged to ``v_bl`` from a supply at
  ``v_dd``; the supply delivers ``C_BL x v_bl x v_dd`` per bitline. ``C_BL`` is the wire
  (``bl_len_mm x c_wire``) plus the drains of the strings on that bitline (``c_drains``).
- Cell current while sensing: about half the strings conduct ``i_cell`` for ``t_sense``.
- Wordlines: every wordline of the selected block except the one read goes to ``v_pass``, and
  back to ground after the read. Each wordline plate's capacitance grows with the bitlines it
  crosses, so per bitline it is ``sub_blocks x c_cell``. The charge comes from a source of
  efficiency ``eta`` (an on-die pump, or an outside rail): one ramp costs
  ``(N_WL - 1) x sub_blocks x c_cell x v_pass^2 / eta`` per bit, less the fraction ``recycle``
  taken back from the previous block's wordlines. ``hold`` reads in one block share one ramp;
  each read after the first still raises one wordline (the one read before) to ``v_pass``.
- Sense amplifier and page-buffer latch: ``e_sa`` per bitline.

**Periphery (paid per die, per unit time):** fitted to the only public datasheet with read
current per plane count (``DATASHEET``). Its current is about ``27.5 mA + 9.9 mA per plane``. The
die-level part is a fixed power while a read runs. Of the per-plane part, what the array model
above does not explain is taken as bias current that runs for the whole ``tR``, so it scales
with ``tR``. Both are assumptions; a die with a shorter tR pays less of both.

Everything a pSLC read pays in this design is here: there is no off-die transfer of weights
(the MAC is on the bonded CMOS), no controller and no UFS link per bit. The MAC itself and the
ECC decoders are not counted.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

from .config import CONFIG_DIR, load_toml

# Frontgrade UT81NDQ512G8T (2022), 4Tb TLC, "B17A" die (my inference: Micron 64-layer):
# ICC1 typical in SLC mode for 1, 2 and 4 planes, VCC typical, tR SLC typical, 16 KiB pages.
DATASHEET = {"icc_mA": {1: 35.0, 2: 51.0, 4: 66.0}, "vcc": 3.3, "tR_us": 57.0,
             "page_bits": 16384 * 8}


def datasheet_fit() -> tuple[float, float]:
    """Least-squares line through the datasheet's current: (fixed mA, mA per plane)."""
    pts = DATASHEET["icc_mA"]
    xs, ys = list(pts), list(pts.values())
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return my - b * mx, b


def datasheet_pj_per_bit(planes: int) -> float:
    d = DATASHEET
    return d["icc_mA"][planes] * 1e-3 * d["vcc"] * d["tR_us"] * 1e-6 / (planes * d["page_bits"]) * 1e12


@dataclass(frozen=True)
class ArrayParams:
    bl_len_mm: float  # bitline length across the plane (placeholder, from plane size)
    c_wire_fF_um: float  # bitline wire capacitance per um
    c_drains_pF: float  # string drains hanging on one bitline (placeholder)
    v_bl: float  # bitline precharge, V
    v_dd: float  # supply the precharge is drawn from, V
    i_cell_nA: float  # on-cell current while sensing
    t_sense_us: float
    n_wl: int  # wordlines per string (layers)
    sub_blocks: int  # strings per bitline in one block, sharing each wordline plate
    c_cell_fF: float  # gate capacitance of one cell
    v_pass: float  # read pass voltage on unselected wordlines, V
    eta: float  # charge-pump efficiency
    hold: float  # reads sharing one wordline ramp (1: ramp every read)
    e_sa_fJ: float  # sense amplifier and latch, per bitline
    recycle: float = 0.0  # fraction of a ramp's charge taken from the previous block's wordlines

    @property
    def c_bl_pF(self) -> float:
        return self.bl_len_mm * 1e3 * self.c_wire_fF_um * 1e-3 + self.c_drains_pF


def wordline_pj(p: ArrayParams) -> float:
    """Wordline energy per bit: one ramp of the unselected wordlines per ``hold`` reads, and one
    wordline raised for each read after the first."""
    one = p.sub_blocks * p.c_cell_fF * 1e-3 * p.v_pass ** 2 / p.eta  # pJ per bit, one wordline
    ramp = (p.n_wl - 1) * one * (1.0 - p.recycle)
    return ramp / p.hold + one * (1.0 - 1.0 / p.hold)


def array_breakdown(p: ArrayParams) -> dict:
    """pJ per bit sensed, by part."""
    bl = p.c_bl_pF * p.v_bl * p.v_dd  # pF x V x V = pJ
    cell = 0.5 * p.i_cell_nA * 1e-9 * p.v_dd * p.t_sense_us * 1e-6 * 1e12
    wl = wordline_pj(p)
    sa = p.e_sa_fJ * 1e-3
    return {"bitline": bl, "cell_current": cell, "wordline": wl, "sense_amp": sa,
            "array": bl + cell + wl + sa}


# The middle end's read bitline level is a setting: ``mid_v_bl`` in configs/defaults.toml, or the
# environment variable HBF_MID_V_BL for one run. 0.7 V is FlashPower's (2013, planar NAND); about
# 0.5 V is the conventional read level (four sources, D93).
MID_V_BL_LEGACY, MID_V_BL_CONVENTIONAL = 0.7, 0.5


def _mid_v_bl() -> float:
    env = os.environ.get("HBF_MID_V_BL")
    if env:
        return float(env)
    return float(load_toml(CONFIG_DIR / "defaults.toml")["values"].get("mid_v_bl", MID_V_BL_LEGACY))


MID_V_BL = _mid_v_bl()

# Ranges for each parameter. Sources and status are in PARAM_SOURCES.
ARRAY = {
    "low": ArrayParams(bl_len_mm=2.0, c_wire_fF_um=0.1, c_drains_pF=0.2, v_bl=0.5, v_dd=1.2,
                       i_cell_nA=10, t_sense_us=1.0, n_wl=200, sub_blocks=4, c_cell_fF=0.02,
                       v_pass=4.5, eta=0.6, hold=1, e_sa_fJ=100),
    "mid": ArrayParams(bl_len_mm=3.0, c_wire_fF_um=0.15, c_drains_pF=0.35, v_bl=MID_V_BL, v_dd=1.8,
                       i_cell_nA=50, t_sense_us=2.0, n_wl=300, sub_blocks=4, c_cell_fF=0.04,
                       v_pass=5.0, eta=0.4, hold=1, e_sa_fJ=325),
    "high": ArrayParams(bl_len_mm=4.0, c_wire_fF_um=0.2, c_drains_pF=0.5, v_bl=1.0, v_dd=2.5,
                        i_cell_nA=100, t_sense_us=5.0, n_wl=332, sub_blocks=6, c_cell_fF=0.04,
                        v_pass=6.0, eta=0.3, hold=1, e_sa_fJ=325),
}

# PR #9's set of knobs. Its 128 layers cut a die's capacity to 128/300 of the die points',
# which the phone package then cannot hold (see LAYERS_CAPACITY); kept for comparison only.
KNOBS_PR9 = replace(ARRAY["mid"], bl_len_mm=1.0, c_drains_pF=0.1, v_bl=0.3, v_dd=1.0, n_wl=128,
                    v_pass=3.5, eta=0.5, hold=4, e_sa_fJ=100)

# The wordline levers (asked for on 2026-12-23, "Wordline能不能优化"). ``hold`` is set per die
# from the layout: the pages one plane reads of one expert in a row (``phone_package``).
# WL_REAL: what looks reachable without new device physics. WL_AGGR: the far end of each.
WL_REAL = {"v_pass": 3.5, "sub_blocks": 2, "eta": 0.6, "recycle": 0.3}
WL_AGGR = {"v_pass": 2.6, "sub_blocks": 1, "eta": 0.8, "recycle": 0.5}
BITLINE_KNOBS = {"bl_len_mm": 1.0, "c_drains_pF": 0.1, "v_bl": 0.3, "v_dd": 1.0, "e_sa_fJ": 100}


def knobs(hold: float) -> ArrayParams:
    """Every knob at its far end, layers kept at the mid point's 300 so capacity holds."""
    return replace(ARRAY["mid"], hold=hold, **BITLINE_KNOBS, **WL_AGGR)


def with_wordline(end: str, hold: float, levers: dict = WL_REAL) -> ArrayParams:
    """An array end with the wordline levers applied (a lever never makes an end worse)."""
    p = ARRAY[end]
    lv = {k: (min(v, getattr(p, k)) if k in ("v_pass", "sub_blocks") else
              max(v, getattr(p, k))) for k, v in levers.items()}
    return replace(p, hold=max(hold, p.hold), **lv)


# Capacity of a die relative to the die points, if those are 300-layer dies (my placeholder):
# a shorter string with the same die area holds proportionally less.
def layers_capacity(n_wl: int, ref: int = 300) -> float:
    return n_wl / ref


# Each wordline lever on its own, from the mid point (hold in pages per expert visit).
WL_LEVERS = [
    ("连读不放电（Vpass hold）", "一个专家在一个 plane 上每阶段连读（L1：读优化 die 32 颗 6 页）", {"hold": 6}),
    ("连读不放电（Vpass hold）", "两个阶段的 block 同时保持（非标准块译码）：12 页", {"hold": 12}),
    ("连读不放电（Vpass hold）", "专家整块放一颗 die（L3：约 43 页，但时间从 29 ms 变成 74 ms）", {"hold": 43}),
    ("降低导通电压（lower V_pass）", "5 V 降到 4 V", {"v_pass": 4.0}),
    ("降低导通电压（lower V_pass）", "5 V 降到 3.5 V", {"v_pass": 3.5}),
    ("降低导通电压（lower V_pass）", "5 V 降到 2.6 V（65 nm 平面短串的演示值）", {"v_pass": 2.6}),
    ("缩短串（shorter string）", "300 层降到 200 层", {"n_wl": 200}),
    ("缩短串（shorter string）", "300 层降到 128 层", {"n_wl": 128}),
    ("小 block（fewer sub-blocks）", "每块字线板 4 个子块降到 2 个", {"sub_blocks": 2}),
    ("小 block（fewer sub-blocks）", "降到 1 个", {"sub_blocks": 1}),
    ("电荷泵（charge pump）", "效率 0.4 提到 0.6（键合 CMOS 上的泵）", {"eta": 0.6}),
    ("外部供电（outside rail）", "V_pass 直接取自手机电池或 PMIC，效率约 0.8", {"eta": 0.8}),
    ("电荷回收（charge recycling）", "上一个 block 的字线电荷倒 30% 给下一个", {"recycle": 0.3}),
    ("电荷回收（charge recycling）", "两组等电容平分电荷的上限 50%", {"recycle": 0.5}),
]


def wordline_lever_table() -> list[tuple[str, str, float, float]]:
    """(lever, change, wordline pJ/bit, array pJ/bit) for each lever alone from the mid point."""
    base = ARRAY["mid"]
    rows = [("中间值（无优化）", "300 层、V_pass 5 V、4 个子块、泵 0.4", wordline_pj(base),
             array_breakdown(base)["array"])]
    for name, change, kw in WL_LEVERS:
        p = replace(base, **kw)
        rows.append((name, change, wordline_pj(p), array_breakdown(p)["array"]))
    return rows
KNOB_LIST = [
    ("位线分段（bitline segmentation）", "bl_len_mm", 1.0, "位线长 3 mm 降到 1 mm，C_BL 约降到 1/3"),
    ("挂的串少（fewer strings per bitline）", "c_drains_pF", 0.1, "漏极电容 0.35 降到 0.1 pF"),
    ("位线摆幅小（bitline swing）", "v_bl", 0.3, f"{MID_V_BL:g} V 降到 0.3 V"),
    ("低压电源（bonded CMOS supply）", "v_dd", 1.0, "1.8 V 降到 1.0 V，键合 CMOS 直接供电"),
    ("每串层数少（layers per string）", "n_wl", 128, "300 层降到 128 层，要充的字线少"),
    ("导通电压低（pass voltage）", "v_pass", 3.5, "pSLC 只要高过一个编程态，5 V 降到 3.5 V"),
    ("电荷泵效率（pump efficiency）", "eta", 0.5, "0.4 提到 0.5"),
    ("字线保持（hold pass voltage）", "hold", 4, "同一 block 连读 4 页只充一次字线"),
    ("感测放大器（sense amp）", "e_sa_fJ", 100, "325 降到 100 fJ"),
]
KNOB_PERIPH_SCALE = 1.0 / 3.3  # periphery run from a 1.0 V bonded-CMOS rail instead of 3.3 V

PARAM_SOURCES = [
    ("每页位线数", "16 KiB 页 = 131,072 条（QLC die）；读优化 die 4 KiB", "Frontgrade 数据手册页大小；模拟器 die 参数"),
    ("位线长度", "2 / 3 / 4 mm", "占位：按 die 面积和 plane 数估（YMTC 232 层 1Tb 68 mm²、6 plane，TechInsights）"),
    ("位线导线电容", "0.1 / 0.15 / 0.2 fF/µm", "低端是 Ko 等 2026 的建模假设（40 nm 间距）；更密的间距取更高，占位"),
    ("位线上串的漏极电容", "0.2 / 0.35 / 0.5 pF", "占位：每条位线挂几千个串，每个约 0.1 fF"),
    ("位线预充电压", f"0.5 / {MID_V_BL:g} / 1.0 V", "中间档可设（configs/defaults.toml 的 mid_v_bl）；约 0.5 V 是常规读电平（D93）；FlashPower 默认摆幅 0.7 V；Kim 等 JSSC 2021 位线稳在 0.8 V；Toshiba 专利 US9190156 预充 1.5 V、源线 1.2 V（摆幅 0.3 V）"),
    ("预充的电源电压", "1.2 / 1.8 / 2.5 V", "占位：键合 CMOS 的低压电源到传统 VCC"),
    ("导通单元电流", "10 / 50 / 100 nA，感测 1 / 2 / 5 µs", "低端是 Ko 等 2026 的 I_on 假设；其余占位"),
    ("每串字线数（层数）", "200 / 300 / 332", "Kioxia 332 层（2025）；Samsung 400 层；本设计没定层数，占位"),
    ("每个 block 里一条位线上的串数", "4 / 4 / 6", "占位"),
    ("单元栅电容", "0.02 / 0.04 / 0.04 fF", "Ko 等 2026 的 3 fF/µm² 乘一个环栅单元的面积（孔径约 0.1 µm、层厚约 20 nm），我的推算"),
    ("读导通电压（V_pass）", "4.5 / 5 / 6 V", "FlashPower 默认 4.5 V；Ko 等 2026 用 4 和 5 V"),
    ("电荷泵效率", "0.6 / 0.4 / 0.3", "占位；没找到 3D NAND 读电压泵的公开效率"),
    ("感测放大器和锁存", "100 / 325 / 325 fJ 每条位线", "Ko 等 2026 假设 325 fJ"),
    ("连读页数（hold）", "按布局：读优化 3 µs die 32 颗 6 页，QLC 16 颗 8 页、32 颗 4 页", "模拟器 L1 布局（`layout.build_plan`）里一个 plane 每阶段连着读一个专家的页数；模拟器先读完所有专家的阶段 A 再读阶段 B，所以每个专家要升压两次"),
    ("字线一次升压的开关代价", "每页多充一条字线", "我的模型：连读时只有上一页选中的那条字线要升回 V_pass"),
    ("子块数降低的面积代价", "没量化", "占位：每块字线板跨的子块少了，要多挖隔离槽（slit），密度下降，没找到数"),
    ("电荷回收比例", "0.3 / 上限 0.5", "两组等电容平分电荷，最多省一半；0.3 是占位"),
    ("外部供电效率", "0.8", "占位：V_pass 不超过电池电压（约 3.4 到 4.4 V）时可直接从电池轨充，效率约 V_pass / V_bat"),
    ("外围（periphery）", "固定约 27.5 mA，每 plane 约 9.9 mA", "由 Frontgrade 数据手册 1 / 2 / 4 plane 的读电流拟合；每 plane 部分里阵列模型解释不了的，当作整个 tR 都在耗的偏置电流"),
]


def periphery_pj_per_bit(planes: int, page_bytes: int, tR_us: float,
                         array_mid_pj: float | None = None) -> dict:
    """Periphery energy per bit for a die, from the datasheet fit.

    The die-level part is the fit's fixed current at VCC for the whole tR, shared by all the
    die's planes. The per-plane part is the fit's slope at the datasheet's tR, minus what the
    mid array model explains, scaled by tR."""
    fixed_mA, per_plane_mA = datasheet_fit()
    d = DATASHEET
    if array_mid_pj is None:
        array_mid_pj = array_breakdown(ARRAY["mid"])["array"]
    bits = planes * page_bytes * 8
    die_part = fixed_mA * 1e-3 * d["vcc"] * tR_us * 1e-6 / bits * 1e12
    plane_total = per_plane_mA * 1e-3 * d["vcc"] * d["tR_us"] * 1e-6 / d["page_bits"] * 1e12
    bias = max(0.0, plane_total - array_mid_pj) * tR_us / d["tR_us"]
    return {"die_fixed": die_part, "plane_bias": bias, "periphery": die_part + bias,
            "plane_total_at_datasheet": plane_total}


def array_params(end: str, hold: float = 1.0) -> ArrayParams:
    """``low``/``mid``/``high`` as they are; ``low_wl``/``mid_wl``/``high_wl`` with WL_REAL;
    ``knobs`` with everything at its far end; ``knobs_pr9`` as in PR #9."""
    if end == "knobs":
        return knobs(hold)
    if end == "knobs_pr9":
        return KNOBS_PR9
    if end.endswith("_wl"):
        return with_wordline(end[:-3], hold)
    return ARRAY[end]


def per_bit(end: str, planes: int, page_bytes: int, tR_us: float, hold: float = 1.0) -> dict:
    """Array plus periphery, pJ per bit sensed, for one end of the range or the knobs."""
    p = array_params(end, hold)
    a = array_breakdown(p)
    per = periphery_pj_per_bit(planes, page_bytes, tR_us)
    scale = KNOB_PERIPH_SCALE if end.startswith("knobs") else 1.0
    out = {**a, "die_fixed": per["die_fixed"] * scale, "plane_bias": per["plane_bias"] * scale}
    out["periphery"] = out["die_fixed"] + out["plane_bias"]
    out["total"] = out["array"] + out["periphery"]
    return out


def knob_steps() -> list[tuple[str, str, float]]:
    """The array energy after each knob, applied one after another from the mid point."""
    p, steps = ARRAY["mid"], []
    for name, field, value, note in KNOB_LIST:
        p = replace(p, **{field: value})
        steps.append((name, note, array_breakdown(p)["array"]))
    return steps
