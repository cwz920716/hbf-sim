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
  back to ground after the read (``hold`` reads share one ramp when they hit the same block).
  Each wordline plate's capacitance grows with the bitlines it crosses, so per bitline it is
  ``sub_blocks x c_cell``. The charge comes from a pump of efficiency ``eta``:
  ``N_WL x sub_blocks x c_cell x v_pass^2 / eta`` per bit.
- Sense amplifier and page-buffer latch: ``e_sa`` per bitline.

**Periphery (paid per die, per unit time):** fitted to the only public datasheet with read
current per plane count (``DATASHEET``). Its current is about ``22 mA + 11 mA per plane``. The
die-level part is a fixed power while a read runs. Of the per-plane part, what the array model
above does not explain is taken as bias current that runs for the whole ``tR``, so it scales
with ``tR``. Both are assumptions; a die with a shorter tR pays less of both.

Everything a pSLC read pays in this design is here: there is no off-die transfer of weights
(the MAC is on the bonded CMOS), no controller and no UFS link per bit. The MAC itself and the
ECC decoders are not counted.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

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
    hold: int  # reads sharing one wordline ramp (1: ramp every read)
    e_sa_fJ: float  # sense amplifier and latch, per bitline

    @property
    def c_bl_pF(self) -> float:
        return self.bl_len_mm * 1e3 * self.c_wire_fF_um * 1e-3 + self.c_drains_pF


def array_breakdown(p: ArrayParams) -> dict:
    """pJ per bit sensed, by part."""
    bl = p.c_bl_pF * p.v_bl * p.v_dd  # pF x V x V = pJ
    cell = 0.5 * p.i_cell_nA * 1e-9 * p.v_dd * p.t_sense_us * 1e-6 * 1e12
    wl = (p.n_wl - 1) * p.sub_blocks * p.c_cell_fF * 1e-3 * p.v_pass ** 2 / p.eta / p.hold
    sa = p.e_sa_fJ * 1e-3
    return {"bitline": bl, "cell_current": cell, "wordline": wl, "sense_amp": sa,
            "array": bl + cell + wl + sa}


# Ranges for each parameter. Sources and status are in PARAM_SOURCES.
ARRAY = {
    "low": ArrayParams(bl_len_mm=2.0, c_wire_fF_um=0.1, c_drains_pF=0.2, v_bl=0.5, v_dd=1.2,
                       i_cell_nA=10, t_sense_us=1.0, n_wl=200, sub_blocks=4, c_cell_fF=0.02,
                       v_pass=4.5, eta=0.6, hold=1, e_sa_fJ=100),
    "mid": ArrayParams(bl_len_mm=3.0, c_wire_fF_um=0.15, c_drains_pF=0.35, v_bl=0.7, v_dd=1.8,
                       i_cell_nA=50, t_sense_us=2.0, n_wl=300, sub_blocks=4, c_cell_fF=0.04,
                       v_pass=5.0, eta=0.4, hold=1, e_sa_fJ=325),
    "high": ArrayParams(bl_len_mm=4.0, c_wire_fF_um=0.2, c_drains_pF=0.5, v_bl=1.0, v_dd=2.5,
                        i_cell_nA=100, t_sense_us=5.0, n_wl=332, sub_blocks=6, c_cell_fF=0.04,
                        v_pass=6.0, eta=0.3, hold=1, e_sa_fJ=325),
}

# One set of changes that brings the total near what 20 ms in 6 W needs; each is a design
# choice with no device behind it.
KNOBS = replace(ARRAY["mid"], bl_len_mm=1.0, c_drains_pF=0.1, v_bl=0.3, v_dd=1.0, n_wl=128,
                v_pass=3.5, eta=0.5, hold=4, e_sa_fJ=100)
KNOB_LIST = [
    ("位线分段（bitline segmentation）", "bl_len_mm", 1.0, "位线长 3 mm 降到 1 mm，C_BL 约降到 1/3"),
    ("挂的串少（fewer strings per bitline）", "c_drains_pF", 0.1, "漏极电容 0.35 降到 0.1 pF"),
    ("位线摆幅小（bitline swing）", "v_bl", 0.3, "0.7 V 降到 0.3 V"),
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
    ("位线预充电压", "0.5 / 0.7 / 1.0 V", "FlashPower 默认摆幅 0.7 V；Kim 等 JSSC 2021 位线稳在 0.8 V；Toshiba 专利 US9190156 预充 1.5 V、源线 1.2 V（摆幅 0.3 V）"),
    ("预充的电源电压", "1.2 / 1.8 / 2.5 V", "占位：键合 CMOS 的低压电源到传统 VCC"),
    ("导通单元电流", "10 / 50 / 100 nA，感测 1 / 2 / 5 µs", "低端是 Ko 等 2026 的 I_on 假设；其余占位"),
    ("每串字线数（层数）", "200 / 300 / 332", "Kioxia 332 层（2025）；Samsung 400 层；本设计没定层数，占位"),
    ("每个 block 里一条位线上的串数", "4 / 4 / 6", "占位"),
    ("单元栅电容", "0.02 / 0.04 / 0.04 fF", "Ko 等 2026 的 3 fF/µm² 乘一个环栅单元的面积（孔径约 0.1 µm、层厚约 20 nm），我的推算"),
    ("读导通电压（V_pass）", "4.5 / 5 / 6 V", "FlashPower 默认 4.5 V；Ko 等 2026 用 4 和 5 V"),
    ("电荷泵效率", "0.6 / 0.4 / 0.3", "占位；没找到 3D NAND 读电压泵的公开效率"),
    ("感测放大器和锁存", "100 / 325 / 325 fJ 每条位线", "Ko 等 2026 假设 325 fJ"),
    ("外围（periphery）", "固定约 22 mA，每 plane 约 11 mA", "由 Frontgrade 数据手册 1 / 2 / 4 plane 的读电流拟合；每 plane 部分里阵列模型解释不了的，当作整个 tR 都在耗的偏置电流"),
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


def per_bit(end: str, planes: int, page_bytes: int, tR_us: float) -> dict:
    """Array plus periphery, pJ per bit sensed, for one end of the range or the knobs."""
    p = KNOBS if end == "knobs" else ARRAY[end]
    a = array_breakdown(p)
    per = periphery_pj_per_bit(planes, page_bytes, tR_us)
    scale = KNOB_PERIPH_SCALE if end == "knobs" else 1.0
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
