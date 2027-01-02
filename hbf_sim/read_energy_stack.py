"""Exploratory: how far the read energy per token can fall without lowering precision.

Asked for on 2026-12-31 ("查怎么降读能耗"): fixed 8 experts per token at 4 bit (nothing below
4 bit, no expert reduction), mid end at 3.5 W. A 20 ms token there needs 70 mJ; the best case so
far (``pre12_bl05_per25`` in ``state_read``) is 149 mJ, 42.6 ms. This module starts from that
case, adds one circuit change at a time, and marks each as sourced or a guess.

Every row is the ``state_read`` main config (``fav`` + ``coact_dp``) and its ``evaluate``; only
the array parameters and the periphery factor change. MAC energy on the bonded CMOS and the
flash-to-SoC link: the MACs are in ``state_read``'s energy since 2027-01-01
(``compute_energy``); the link is not (see ``MAC_NOTE``). Nothing here is a measurement of this
design.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .llm_nand import per_bit
from .state_read import (CTRL_REF, DRAM_PJ_PER_BIT, JOINTS, PRE_SWITCH_NS, PUMP, REST, SENSE_REG,
                         Lever, _V25, evaluate, periphery_die_w, run_read)

TARGET_MJ = 70.0  # 20 ms at 3.5 W


def periph(pump_x: float = 1.0, ctl12: bool = False) -> float:
    """Periphery factor on the 3.3 V datasheet fit: phone VCC 2.55 V, pumps scaled by pump_x."""
    ctl = CTRL_REF * (1.2 / 3.3) if ctl12 else CTRL_REF * _V25
    return PUMP * pump_x + ctl + (SENSE_REG + REST) * _V25


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    array: dict  # the full array change of this row (cumulative)
    pump_x: float
    ctl12: bool
    sourced: bool
    source: str


_BASE = {"v_dd": 1.2, "v_bl": 0.5}
_BL08 = {**_BASE, "v_dd": 0.8}
_SEG = {**_BL08, "bl_len_mm": 1.5, "c_drains_pF": 0.175}
_SA = {**_SEG, "e_sa_fJ": 100}
TIER = 1 / 1.3
VPP = 0.47

STEPS = [
    Step("base", "基线：位线预充取自 1.2 V（位线 0.5 V）+ 外围 2.5 V", _BASE, 1.0, False, True,
         "Makino 与 Tanzawa，JLPEA 2024（位线通路 -55% 到 -59%，每次读多约 100 ns）；Kioxia UFS 4.1 VCC 2.4–2.7 V"),
    Step("tier", "+ 电荷泵用多层堆叠电容（tier capacitor）", _BASE, TIER, False, True,
         "Tanzawa 等，A-SSCC 2016（Micron）：32 层做泵电容，20 V 写入泵功耗 ÷1.3、面积 ÷4.8；"
         "读用的 5–6 V 泵照搬是推"),
    Step("bl08", "+ 位线专用 0.8 V 电源", _BL08, TIER, False, False,
         "Makino 与 Tanzawa 2024 在文末提出的方向，没有电路和数据"),
    Step("seg", "+ 位线分段，电容减半（0.8 → 0.4 pF）", _SEG, TIER, False, False,
         "分段位线（divided bitline）有论文和专利（地址相关分段位线 NAND；US9613704 分层位线），"
         "没读到能耗数；减半是猜的"),
    Step("sa", "+ 感测放大器和页缓冲 325 → 100 fJ/位线", _SA, TIER, False, False,
         "没找到 3D NAND 的实测。325 fJ 是 Ko 等 2026 用 350 nm 工艺库做的 SPICE 仿真（电流感测）；"
         "Makino 与 Tanzawa 2024 的 180 nm 测试电路感测节点 0.1 pF 从 3 V 充到 2 V，约 0.6 pJ/位线；"
         "100 fJ 是按感测节点约 20 fF、2 V、2.5 V 供电推的，20 fF 是猜的"),
    Step("vpp", "+ 电荷泵改由手机电源芯片外部升压供（VPP），泵耗 × 0.47", _SA, VPP, False, False,
         "外部 VPP 有专利（US9928918：5 V 升 20 V 只要 10 级泵，3.3 V 要 24 级，效率更高，没给数）；"
         "× 0.47 是泵效率 0.4 对升压转换器约 0.85 的猜测，手机要多一路电源"),
    Step("ctl12", "+ 控制器和参考电路改 1.2 V 供电", _SA, VPP, True, False,
         "外围分解有出处（Haque 与 Mossa 2023），改 1.2 V 没有出处（D92）"),
]

MAC_NOTE = ("乘加（MAC）能耗已算进每行：键合 CMOS 每次乘加 1.09 pJ（KVNAND，20 nm），主芯片每次运算 0.235 pJ"
            "（三星 4 nm 手机 NPU 的 FP16 实测），出处见 compute_energy。"
            "每 token 约 427 亿次键合 CMOS 乘加，加上主芯片 947 亿次运算（8192 长上下文的注意力和路由），"
            "推测解码每保留一个 token 要算 4/2.95 个位置。没算的是闪存到 SoC 的数据传输，只有激活，很小。")


def rows() -> list[dict]:
    s = run_read("fav", "coact_dp", 6)
    j = next(x for x in JOINTS if x.key == "none")
    f = (s["t_eff_us"] + PRE_SWITCH_NS * 1e-3) / s["t_eff_us"]
    flash = s["flash_s"] * f
    sensed = s["routed"] + s["shared"] + s["rest"]
    p_die0 = periphery_die_w(s["planes"], s["page"], s["tR_us"])
    out = []
    for st in STEPS:
        px = periph(st.pump_x, st.ctl12)
        r = evaluate(s, j, Lever(st.key, st.label, st.array, px, PRE_SWITCH_NS, st.source))
        e = per_bit("mid_wl", s["planes"], s["page"], s["t_eff_us"], s["hold"], st.array)
        part = {k: 8 * sensed * e[k] * 1e-9 for k in ("bitline", "sense_amp", "cell_current", "wordline")}
        part["periphery"] = s["n_dies"] * p_die0 * px * flash * 1e3
        part["dram"] = 8 * s["dram"] * DRAM_PJ_PER_BIT * 1e-9
        part["mac"] = r["E_mac_mid_mJ"]
        out.append({"key": st.key, "label": st.label, "sourced": st.sourced, "source": st.source,
                    "E_mid_mJ": r["E_mid_mJ"], "T_mid_ms": r["T_mid_ms"], "T_die_ms": r["T_die_ms"],
                    **{f"{k}_mJ": v for k, v in part.items()}})
    return out


def report(rs: list[dict]) -> str:
    L = ["# 读能耗还能降多少（探索性，未校准）", "",
         "中间档 3.5 W，每 token 固定 8 个专家、4 bit。20 ms 要每 token 70 mJ。每行在上一行基础上再加一项。"
         "“有出处”指数字来自论文或规格书；“推测”指方向有人提过或做过，但这里用的数是猜的。", "",
         "| 手段（累加） | 依据 | 位线 | 感测放大器 | 外围 | 乘加 | 其余 | 每 token 能耗 mJ | 中间档 ms |",
         "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rs:
        rest = r["cell_current_mJ"] + r["wordline_mJ"] + r["dram_mJ"]
        L.append(f"| {r['label']} | {'有出处' if r['sourced'] else '推测'} | {r['bitline_mJ']:.1f} | "
                 f"{r['sense_amp_mJ']:.1f} | {r['periphery_mJ']:.1f} | {r['mac_mJ']:.1f} | {rest:.1f} | {r['E_mid_mJ']:.1f} | "
                 f"{r['T_mid_ms']:.1f} |")
    L += ["", f"其余 = 单元电流 + 字线 + DRAM（DRAM 固定 {rs[0]['dram_mJ']:.1f} mJ）。只看 die 的时间是 "
          f"{rs[-1]['T_die_ms']:.1f} ms。", "", MAC_NOTE, "", "## 每项的依据", ""]
    L += [f"- {r['label']}：{r['source']}" for r in rs]
    return "\n".join(L) + "\n"


def read_energy_stack(out: str | Path = "results") -> list[dict]:
    rs = rows()
    from .sweep import write_csv
    write_csv(rs, Path(out) / "read_energy_stack.csv")
    (Path(out) / "read_energy_stack.md").write_text(report(rs))
    return rs
