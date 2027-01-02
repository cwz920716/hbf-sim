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

Integer datapaths (asked for the same day: "我们只需要int4 mac和fp32 accum", "可能也要int8xint4") are
compared in a second table: INT8 x INT4 and INT4 x INT4 with FP32 accumulation, with one weight scale
per output channel or per 32 inputs. Both quantize the activations (to 8 or 4 bit), which the rules so
far keep in BF16, so they are options for the user to decide on, not part of the main route.

Nothing here is a measurement of this design.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .compute_energy import MAC_PJ, int_mac_pj
from .read_energy_stack import STEPS as FLASH_STEPS, periph
from .state_read import JOINTS, PRE_SWITCH_NS, Lever, evaluate, run_read

TARGET_MJ = 70.0  # 20 ms at 3.5 W
FIGNA_X = 1 / 2.19
# Lossless entropy coding of the 4-bit weights (Huffman / ANS). Bits per weight after coding: 3.62 is the
# entropy of Gaussian weights quantized to INT4 with one absmax scale per 32 (our calculation; Laplace-like
# weights give 3.28, one scale per 128 gives 2.9 to 3.4). EntroLLM (arXiv 2505.02380) reports 1.39 to 1.62
# bits on small models, but with its own quantization scheme. K2's real weights were not measured, and the
# decoder on the bonded CMOS is not counted, so this is a guess.
ENTROPY_BITS = 3.62

# Datapath on the bonded CMOS: label, activation format, pJ per MAC by end.
DATAPATHS = {
    "fp": ("浮点乘加（KVNAND，BF16 × INT4）", "BF16", dict(MAC_PJ)),
    "figna": ("整数乘加单元做 BF16 × INT4（FIGNA）", "BF16", {e: v * FIGNA_X for e, v in MAC_PJ.items()}),
    "w4a8_ch": ("INT8 × INT4，FP32 累加，每个输出通道一个权重比例", "INT8", int_mac_pj("w4a8", None)),
    "w4a8_g32": ("INT8 × INT4，FP32 累加，每 32 个输入一个权重比例", "INT8", int_mac_pj("w4a8", 32)),
    "w4a4_ch": ("INT4 × INT4，FP32 累加，每个输出通道一个权重比例", "INT4", int_mac_pj("w4a4", None)),
    "w4a4_g32": ("INT4 × INT4，FP32 累加，每 32 个输入一个权重比例", "INT4", int_mac_pj("w4a4", 32)),
    # The bonded CMOS node is not published; these take the N5 figure at the mid end too (a guess).
    "w4a8_ch_n5": ("INT8 × INT4，每通道比例，键合 CMOS 按 5 nm 级工艺", "INT8",
                   {**int_mac_pj("w4a8", None), "mid": int_mac_pj("w4a8", None)["opt"]}),
    "w4a4_ch_n5": ("INT4 × INT4，每通道比例，键合 CMOS 按 5 nm 级工艺", "INT4",
                   {**int_mac_pj("w4a4", None), "mid": int_mac_pj("w4a4", None)["opt"]}),
}


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    kind: str  # 有出处 / 推测 / 设置 / 工作负载
    source: str
    flash: str  # key of the flash step in force
    m: int
    dp: str
    context: int
    bits: float = 4.0


def _rows() -> list[Row]:
    f = {s.key: s for s in FLASH_STEPS}
    out = [Row("base", f["base"].label, "有出处", f["base"].source, "base", 4, "fp", 8192),
           Row("tier", f["tier"].label, "有出处", f["tier"].source, "tier", 4, "fp", 8192),
           Row("m3", "+ 投机解码每轮猜 3 个 token（原来 4 个）", "设置",
               "本模型扫 m = 1 到 8，3 最省；每个猜测 token 被接受的概率仍按 0.8", "tier", 3, "fp", 8192),
           Row("figna", "+ 键合 CMOS 改用整数乘加单元做 FP16 × INT4（FIGNA）", "推测",
               "FIGNA（HPCA 2024）：和 FP16 浮点单元数值精度一样，FP16 × INT4 时每瓦性能 2.19 倍；"
               "把这个比例套到 KVNAND 的浮点乘加上是推测", "tier", 3, "figna", 8192)]
    out.append(Row("entropy", f"+ 权重无损熵编码，每个权重平均 {ENTROPY_BITS} 位", "推测",
                   "无损，精度不变；3.62 位是高斯分布权重按每 32 个一个比例量化到 INT4 后的熵（本项目计算），"
                   "没有量过 K2 的真实权重，键合 CMOS 上的解码器能耗没算", "tier", 3, "figna", 8192, ENTROPY_BITS))
    for k in ("bl08", "seg", "sa", "vpp", "ctl12"):
        out.append(Row(k, f[k].label, "推测", f[k].source, k, 3, "figna", 8192, ENTROPY_BITS))
    out.append(Row("ctx4k", "+ 平均上下文 4096 个 token（原来 8192）", "工作负载",
                   "不是电路改动，是对使用场景的假设：注意力运算和 KV 缓存读取减半", "ctl12", 3, "figna", 4096,
                   ENTROPY_BITS))
    return out


_CACHE: dict = {}


def _eval(flash: str, m: int, dp: str, context: int, bits: float = 4.0) -> dict:
    if (m, context) not in _CACHE:
        _CACHE[(m, context)] = run_read("fav", "coact_dp", 6, m=m, context=context)
    s = {**_CACHE[(m, context)], "mac_pj": DATAPATHS[dp][2]}
    if bits != 4.0:  # fewer bits sensed: every flash byte is a weight; sensing time shrinks with it
        x = bits / 4.0
        s.update(routed=s["routed"] * x, shared=s["shared"] * x, rest=s["rest"] * x,
                 T_sim=s["T_sim"] - s["flash_s"] * (1 - x), flash_s=s["flash_s"] * x)
    st = next(x for x in FLASH_STEPS if x.key == flash)
    j = next(x for x in JOINTS if x.key == "none")
    return evaluate(s, j, Lever(st.key, st.label, st.array, periph(st.pump_x, st.ctl12), PRE_SWITCH_NS, st.source))


def _pick(e: dict) -> dict:
    return {k: e[k] for k in ("E_mid_mJ", "E_mac_mid_mJ", "T_mid_ms", "T_opt_ms", "T_die_ms")}


def rows() -> list[dict]:
    return [{"key": r.key, "label": r.label, "kind": r.kind, "source": r.source, "m": r.m, "dp": r.dp,
             "context": r.context, **_pick(_eval(r.flash, r.m, r.dp, r.context, r.bits))} for r in _rows()]


# Levels at which the datapaths are compared: sourced flash + m = 3; all flash guesses; + context 4K.
LEVELS = (("有出处 + 猜 3 个", "tier", 8192), ("+ 五项闪存推测", "ctl12", 8192), ("+ 上下文 4096", "ctl12", 4096))


def acceptance_rows() -> list[dict]:
    """The last row of the route at other acceptance rates and draft lengths. NVIDIA's EAGLE-3 draft for
    Kimi-K2.5 (model card, MT-Bench, 3 draft tokens) keeps 2.34 to 3.43 tokens per step, about 2.8 on
    average, which is 1 + a + a^2 + a^3 (our m = 4) at a of about 0.77 (0.65 to 0.9 by category)."""
    last = _rows()[-1]
    out = []
    for a in (0.7, 0.8, 0.9):
        for m in (3, 4, 5):
            s = run_read("fav", "coact_dp", 6, m=m, context=last.context, alpha=a)
            key = ("alpha", a, m, last.context)
            _CACHE[key] = s
            st = next(x for x in FLASH_STEPS if x.key == last.flash)
            j = next(x for x in JOINTS if x.key == "none")
            x = last.bits / 4.0
            s = {**s, "mac_pj": DATAPATHS[last.dp][2], "routed": s["routed"] * x, "shared": s["shared"] * x,
                 "rest": s["rest"] * x, "T_sim": s["T_sim"] - s["flash_s"] * (1 - x), "flash_s": s["flash_s"] * x}
            e = evaluate(s, j, Lever(st.key, st.label, st.array, periph(st.pump_x, st.ctl12), PRE_SWITCH_NS,
                                     st.source))
            out.append({"alpha": a, "m": m, **_pick(e)})
    return out


def datapath_rows() -> list[dict]:
    out = []
    for dp, (label, act, pj) in DATAPATHS.items():
        r = {"dp": dp, "label": label, "activation": act, "pj_opt": pj["opt"], "pj_mid": pj["mid"],
             "pj_pess": pj["pess"]}
        for i, (_, flash, ctx) in enumerate(LEVELS):
            e = _eval(flash, 3, dp, ctx)
            r[f"E_mid_mJ_{i}"], r[f"T_mid_ms_{i}"], r[f"T_opt_ms_{i}"] = e["E_mid_mJ"], e["T_mid_ms"], e["T_opt_ms"]
        out.append(r)
    return out


def report(rs: list[dict], ds: list[dict] | None = None, acc: list[dict] | None = None) -> str:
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
    if acc:
        L += ["", "## 猜中率（acceptance rate）的影响", "",
              "上面都按每个猜测 token 被接受的概率 0.8 算。本模型的“每轮猜几个”是每轮一起算的位置数 m，含验证时白得的 1 个。"
              "NVIDIA 给 Kimi-K2.5 训练的 EAGLE-3 草稿模型（模型卡，MT-Bench，草稿 3 个，即 m = 4）平均每轮留下约 2.8 个 token"
              "（人文 2.34、数学 3.43），按 1 + a + a² + a³ 折算，接受概率平均约 0.77，按类别约 0.65 到 0.9。"
              "下表是主路线最后一行在不同接受概率和 m 下的结果。", "",
              "| 接受概率 | 每轮猜几个 | 中间档 mJ | 中间档 ms |", "| --- | --- | --- | --- |"]
        L += [f"| {a['alpha']:.1f} | {a['m']} | {a['E_mid_mJ']:.1f} | {a['T_mid_ms']:.1f} |" for a in acc]
    if ds:
        L += ["", "## 键合 CMOS 乘加单元换成整数单元（要量化激活，待定）", "",
              "INT8 × INT4 要把激活量化到 INT8，INT4 × INT4 要量化到 INT4，都和“激活 BF16”的规则不同，所以不放进上面的主路线。"
              "FP32 累加（FP32 accumulation）指乘积先按整数相加，每个权重比例（weight scale）组的部分和再乘比例、按 FP32 累加；"
              "每个输出通道一个比例时这一步约每 7000 个输入才一次，忽略不计。每 token 都猜 3 个。", "",
              "| 乘加单元 | 激活 | 每次乘加 pJ（乐观 / 中间 / 悲观） | " + " | ".join(f"{n}：中间档 mJ / ms" for n, _, _ in LEVELS)
              + " | 全加后乐观档 ms |",
              "| --- | --- | --- | " + " | ".join("---" for _ in LEVELS) + " | --- |"]
        for d in ds:
            L.append(f"| {d['label']} | {d['activation']} | {d['pj_opt']:.3f} / {d['pj_mid']:.3f} / {d['pj_pess']:.3f} | "
                     + " | ".join(f"{d[f'E_mid_mJ_{i}']:.1f} / {d[f'T_mid_ms_{i}']:.1f}" for i in range(len(LEVELS)))
                     + f" | {d[f'T_opt_ms_{len(LEVELS) - 1}']:.1f} |")
        L += ["", "出处：乐观档 OzMAC（arXiv 2402.19376，TSMC N5 综合，INT8 × INT8 0.167 pJ、INT4 × INT4 0.031 pJ；"
              "INT8 × INT4 按两点线性插值，是推测）；中间档 Johnson（arXiv 1811.01721，28 nm 综合，int8/32 乘加 0.566 pJ，"
              "其中乘法 0.216 pJ；INT8 × INT4 乘法减半、INT4 × INT4 减到四分之一是推测）；悲观档整个 int8/32 乘加不打折。"
              "FP32 乘加一次：中间档 8.3 pJ、乐观档 2.5 pJ，由 Johnson 的 FP16 乘加和 Horowitz（ISSCC 2014）的 FP32/FP16 比例推出。"
              "最后两行假设键合 CMOS 用 5 nm 级工艺，中间档也用 N5 的数；键合 CMOS 用什么工艺没有公开，这是推测。"]
    return "\n".join(L) + "\n"


def route_20ms(out: str | Path = "results") -> list[dict]:
    rs, ds, acc = rows(), datapath_rows(), acceptance_rows()
    from .sweep import write_csv
    write_csv(rs, Path(out) / "route_20ms.csv")
    write_csv(ds, Path(out) / "route_20ms_datapath.csv")
    write_csv(acc, Path(out) / "route_20ms_acceptance.csv")
    (Path(out) / "route_20ms.md").write_text(report(rs, ds, acc))
    return rs
