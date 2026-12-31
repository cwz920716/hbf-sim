"""Exploratory: new sources for the die periphery, and what each bitline lever saves.

Asked for on 2026-12-27 ("一起查外围和位线"). The read energy of the middle end is about
2.5 pJ per sensed bit on the 3 µs die, and two parts make up four fifths of it: bitline
precharge (about 1.0) and the die's periphery (about 1.0, fitted to an old rad-hard
datasheet at 3.3 V). This module looks at both on the phone case of the 12-27 rerun (the 3 µs
die, P2, all levers, 32 dies, from ``results/phone_package.csv``) and says whether that case is
limited by power or by the dies.

The simulated time does not depend on the read energy, so every row here is
max(simulated time, energy per token / power) with the CSV's sensed and DRAM bytes.
Nothing here is a measurement of this design.
"""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

from .flash_energy import MID_V_BL, array_breakdown, periphery_pj_per_bit, with_wordline
from .phone_package import DRAM_PJ_PER_BIT, POWER_W, energy_per_token_J, power_floor_s, pj_needed
from .placeholders import UNCALIBRATED

BASE = {"die": "ro3", "p2": "True", "levers": "opt", "n_dies": "32"}
PLANES, PAGE_BYTES, TR_US, HOLD = 16, 4096, 3.0, 6.0

# Periphery: the datasheet fit's current, drawn at another supply, or a share of it.
# (label, factor on the fitted periphery energy, source)
PERIPHERY = [
    ("数据手册拟合（3.3 V，64 层，2022 年数据手册）", 1.0,
     "Frontgrade UT81NDQ512G8T：1 / 2 / 4 plane 读电流 35 / 51 / 66 mA，VCC 3.3 V"),
    ("同样电流，手机 NAND 的 2.5 V 供电", 2.55 / 3.3,
     "Kioxia UFS 4.1 规格：VCC 2.4–2.7 V、VCCQ 1.14–1.26 V；电流不变是我的假设"),
    ("外围逻辑和偏置改由 1.2 V（VCCQ）供电", 1.2 / 3.3,
     "Makino 与 Tanzawa 2022、Tanzawa FMS 2024 把位线预充从 3 V 换到 1.2 V；外围也整体换到 1.2 V 是占位"),
    ("先进工艺键合 CMOS：0.8 V，电流减半", 0.8 / 3.3 * 0.5,
     "占位：没找到 CBA / Xtacking 外围的读电流；Kioxia 只说 CBA 让电路更紧凑"),
]

# Bitline levers, each alone from the middle end with wordline optimisation (mid_wl).
# (label, change, ArrayParams fields, source)
BITLINE = [
    ("预充取自 1.2 V（VDDQ precharge）", "预充电源 1.8 V 降到 1.2 V", {"v_dd": 1.2},
     "Makino 与 Tanzawa 2022（65 nm 估算）、Tanzawa FMS 2024（180 nm 实测）：位线路径省约 60%，整片读功耗省约 30%"),
    ("位线摆幅 0.5 V（bitline swing）", f"{MID_V_BL:g} V 降到 0.5 V", {"v_bl": 0.5},
     "同上两篇用 0.5 V"),
    ("位线摆幅 0.3 V", f"{MID_V_BL:g} V 降到 0.3 V", {"v_bl": 0.3},
     "Toshiba 专利 US9190156：预充 1.5 V、源线 1.2 V"),
    ("位线分段（divided bitline）", "位线长 3 mm 降到 1.5 mm", {"bl_len_mm": 1.5},
     "Address-Dependent Divided-Bit-Line NAND（TechRxiv 2024）只看到标题，原文打不开；减半是占位"),
    ("挂的串少（fewer strings per bitline）", "漏极电容 0.35 降到 0.1 pF", {"c_drains_pF": 0.1},
     "占位"),
    ("感测放大器省电（sense amp）", "325 降到 100 fJ", {"e_sa_fJ": 100}, "取范围低端，占位"),
]
ALL_BITLINE = {"v_dd": 1.2, "v_bl": 0.3, "bl_len_mm": 1.5, "c_drains_pF": 0.1, "e_sa_fJ": 100}

FOUND = [
    ("Kioxia BiCS10（ISSCC 2025，Yanagidaira 等）", "读能效提高 29%、tR 少 4 µs；手段主要是读完后未选字线只放到中间电压（字线摆幅），"
     "另有 I/O 均衡器减半；没给读电流和各部分占比。我们的字线优化已经包含同类手段。"),
    ("片上电荷泵综述（Integration 2023）", "引用的一款 NAND 里电荷泵约占总功耗 40%（不分读写）。"),
    ("Kioxia UFS 4.1 规格", "VCC 2.4–2.7 V、VCCQ 1.14–1.26 V，没给功耗。"),
]
NOT_FOUND = ["商用 3D NAND（含 CBA / Xtacking）公开的分 plane 读电流",
             "键合 CMOS 外围的工艺节点和功耗", "位线分段的实测能耗"]


def base_row(results: str | Path) -> dict:
    for r in csv.DictReader(open(Path(results) / "phone_package.csv")):
        if all(r[k] == v for k, v in BASE.items()):
            return {"T_sim_s": float(r["T_sim_s"]), "sensed": float(r["sensed_GB"]) * 1e9,
                    "dram": float(r["dram_GB"]) * 1e9}
    raise ValueError("base case not in phone_package.csv")


def rows(results: str | Path) -> list[dict]:
    b = base_row(results)
    per = periphery_pj_per_bit(PLANES, PAGE_BYTES, TR_US)["periphery"]
    p0 = with_wordline("mid", HOLD)
    out = []

    def add(kind, label, change, p, pscale, src):
        a = array_breakdown(p)
        pj = a["array"] + per * pscale
        row = {"kind": kind, "label": label, "change": change, "bitline_pj": a["bitline"],
               "array_pj": a["array"], "periphery_pj": per * pscale, "total_pj": pj,
               "E_token_J": energy_per_token_J(b["sensed"], b["dram"], pj), "source": src,
               "status": UNCALIBRATED}
        for pk in ("mid", "high"):
            row[f"T_{pk}_s"] = max(b["T_sim_s"], power_floor_s(b["sensed"], b["dram"], pj, POWER_W[pk]))
            row[f"bound_{pk}"] = "功耗" if row[f"T_{pk}_s"] > b["T_sim_s"] * 1.0001 else "die"
        out.append(row)

    add("base", "中间端加字线优化（现状）", "—", p0, 1.0, "")
    for label, change, kw, src in BITLINE:
        add("bitline", label, change, replace(p0, **kw), 1.0, src)
    add("bitline", "位线手段全用", "以上同时用", replace(p0, **ALL_BITLINE), 1.0, "")
    for label, f, src in PERIPHERY[1:]:
        add("periphery", label, f"外围 × {f:.2f}", p0, f, src)
    for label, f, _ in PERIPHERY[1:]:
        add("both", f"位线全用 + {label}", "", replace(p0, **ALL_BITLINE), f, "")
    return out


def report(results: str | Path) -> str:
    b = base_row(results)
    rs = rows(results)
    need = {pk: pj_needed(b["sensed"], b["dram"], POWER_W[pk], b["T_sim_s"]) for pk in ("mid", "high")}
    dram_floor = 8 * b["dram"] * DRAM_PJ_PER_BIT * 1e-12 / POWER_W["mid"]
    L = ["# 外围电流与位线优化（2026-12-27）", "",
         "探索性结果，未校准（UNCALIBRATED）。基准：3 µs die、P2、全部手段、32 die，中间端加字线优化"
         f"（mid_wl）。每 token 感测 {b['sensed'] / 1e9:.1f} GB、过 DRAM {b['dram'] / 1e9:.2f} GB；"
         f"只看 die（die bandwidth）{b['T_sim_s'] * 1e3:.0f} ms。",
         "",
         f"要让功耗不再是瓶颈、回到只看 die 的 {b['T_sim_s'] * 1e3:.0f} ms，闪存读能耗要降到 "
         f"{need['mid']:.2f} pJ/bit（{POWER_W['mid']} W）或 {need['high']:.2f} pJ/bit（{POWER_W['high']} W）。"
         f"光 DRAM 一项在 {POWER_W['mid']} W 下就要 {dram_floor * 1e3:.0f} ms。", "",
         "| 手段 | 改动 | 位线 pJ/bit | 外围 pJ/bit | 合计 pJ/bit | "
         f"{POWER_W['mid']} W (ms) | 瓶颈 | {POWER_W['high']} W (ms) | 瓶颈 |",
         "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rs:
        L.append(f"| {r['label']} | {r['change']} | {r['bitline_pj']:.2f} | {r['periphery_pj']:.2f} | "
                 f"{r['total_pj']:.2f} | {r['T_mid_s'] * 1e3:.0f} | {r['bound_mid']} | "
                 f"{r['T_high_s'] * 1e3:.0f} | {r['bound_high']} |")
    L += ["", "## 每个数的来源", ""]
    L += [f"- {r['label']}：{r['source']}" for r in rs if r["source"]]
    L += ["", "## 找到的外围资料", ""]
    L += [f"- {k}：{v}" for k, v in FOUND]
    L += ["", "没找到：" + "；".join(NOT_FOUND) + "。", ""]
    return "\n".join(L)


def periphery_bitline(results: str | Path = "results", out: str | Path = "results") -> list[dict]:
    rs = rows(results)
    from .sweep import write_csv
    write_csv(rs, Path(out) / "periphery_bitline.csv")
    (Path(out) / "periphery_bitline.md").write_text(report(results))
    return rs
