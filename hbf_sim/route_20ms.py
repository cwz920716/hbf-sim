"""Exploratory: every change found so far toward a 20 ms token at the mid end, stacked.

Asked for on 2027-01-02 ("继续追 20 ms"), after MAC energy was re-sourced (PR #29): the mid end
(3.5 W) needs 70 mJ per token and the best sourced case is 218 mJ. Rules kept: fixed 8 experts
per token, weights 4 bit, KV cache and activations BF16, standard 1T K2.

Each row adds one change to the row above. Flash changes are ``read_energy_stack.STEPS``; the
others are:

- draft length m = 3 instead of 4 (speculative decoding, acceptance 0.8 per draft token kept):
  fewer positions computed per kept token, a few more flash reads. A setting, scanned here.
- integer datapath for FP16 x INT4 (FIGNA, HPCA 2024: same numerical accuracy as an FP16 FPU,
  2.19x TOPS/W in the FP16-INT4 case): bonded-CMOS MAC energy / 2.19. The ratio is FIGNA's; that
  it carries over to KVNAND's per-plane FMACs is a guess.
- average context 4096 instead of 8192 tokens: a workload assumption, not a design change;
  attention work and KV-cache reads halve.

Nothing here is a measurement of this design.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .read_energy_stack import STEPS as FLASH_STEPS, periph
from .state_read import JOINTS, PRE_SWITCH_NS, Lever, evaluate, run_read

TARGET_MJ = 70.0  # 20 ms at 3.5 W
FIGNA_X = 1 / 2.19


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    kind: str  # 有出处 / 推测 / 设置 / 工作负载
    source: str
    flash: str  # key of the flash step in force
    m: int
    mac_x: float
    context: int


def _rows() -> list[Row]:
    f = {s.key: s for s in FLASH_STEPS}
    out = [Row("base", f["base"].label, "有出处", f["base"].source, "base", 4, 1.0, 8192),
           Row("tier", f["tier"].label, "有出处", f["tier"].source, "tier", 4, 1.0, 8192),
           Row("m3", "+ 投机解码每轮猜 3 个 token（原来 4 个）", "设置",
               "本模型扫 m = 1 到 8，3 最省；每个猜测 token 被接受的概率仍按 0.8", "tier", 3, 1.0, 8192),
           Row("figna", "+ 键合 CMOS 改用整数乘加单元做 FP16 × INT4（FIGNA）", "推测",
               "FIGNA（HPCA 2024）：和 FP16 浮点单元数值精度一样，FP16 × INT4 时每瓦性能 2.19 倍；"
               "把这个比例套到 KVNAND 的浮点乘加上是推测", "tier", 3, FIGNA_X, 8192)]
    for k in ("bl08", "seg", "sa", "vpp", "ctl12"):
        out.append(Row(k, f[k].label, "推测", f[k].source, k, 3, FIGNA_X, 8192))
    out.append(Row("ctx4k", "+ 平均上下文 4096 个 token（原来 8192）", "工作负载",
                   "不是电路改动，是对使用场景的假设：注意力运算和 KV 缓存读取减半", "ctl12", 3, FIGNA_X, 4096))
    return out


def rows() -> list[dict]:
    j = next(x for x in JOINTS if x.key == "none")
    fs = {s.key: s for s in FLASH_STEPS}
    cache: dict = {}
    out = []
    for r in _rows():
        key = (r.m, r.context)
        if key not in cache:
            cache[key] = run_read("fav", "coact_dp", 6, m=r.m, context=r.context)
        s = dict(cache[key])
        s["macs_routed"] *= r.mac_x
        s["macs_other"] *= r.mac_x
        st = fs[r.flash]
        e = evaluate(s, j, Lever(st.key, st.label, st.array, periph(st.pump_x, st.ctl12), PRE_SWITCH_NS, st.source))
        out.append({"key": r.key, "label": r.label, "kind": r.kind, "source": r.source, "m": r.m,
                    "context": r.context, "E_mid_mJ": e["E_mid_mJ"], "E_mac_mid_mJ": e["E_mac_mid_mJ"],
                    "T_mid_ms": e["T_mid_ms"], "T_opt_ms": e["T_opt_ms"], "T_die_ms": e["T_die_ms"]})
    return out


def report(rs: list[dict]) -> str:
    L = ["# 追 20 ms：目前找到的手段叠加（探索性，未校准）", "",
         "中间档 3.5 W，20 ms 要每 token 70 mJ。规则：每 token 固定 8 个专家，权重 4 bit，KV 缓存和激活 BF16，标准 1T K2。"
         "每行在上一行基础上再加一项。“有出处”指数字来自论文或规格书；“推测”指方向有出处、这里用的数是猜的；"
         "“设置”是本模型可调的参数；“工作负载”是对使用场景的假设。", "",
         "| 手段（累加） | 依据 | 每 token 能耗 mJ | 其中乘加 mJ | 中间档 ms | 乐观档 ms |",
         "| --- | --- | --- | --- | --- | --- |"]
    for r in rs:
        L.append(f"| {r['label']} | {r['kind']} | {r['E_mid_mJ']:.1f} | {r['E_mac_mid_mJ']:.1f} | "
                 f"{r['T_mid_ms']:.1f} | {r['T_opt_ms']:.1f} |")
    last = rs[-1]
    L += ["", f"全加后中间档每 token {last['E_mid_mJ']:.1f} mJ，离 {TARGET_MJ:.0f} mJ 还差 "
          f"{last['E_mid_mJ'] - TARGET_MJ:.1f} mJ；只看 die 的时间是 {last['T_die_ms']:.1f} ms。", "",
          "## 每项的依据", ""]
    L += [f"- {r['label']}：{r['source']}" for r in rs]
    return "\n".join(L) + "\n"


def route_20ms(out: str | Path = "results") -> list[dict]:
    rs = rows()
    from .sweep import write_csv
    write_csv(rs, Path(out) / "route_20ms.csv")
    (Path(out) / "route_20ms.md").write_text(report(rs))
    return rs
