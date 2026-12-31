"""Exploratory: a NAND die built only for LLM inference, change by change.

Asked for on 2026-12-27 ("能不能按llm的计算特性优化nand架构和功耗"; "这不是general purpose
flash"). The die here only serves weights to the bonded CMOS for decoding one token at a time:
it is written once and rewritten at night, read in an order known one layer ahead, its readers
tolerate a few bit errors, its weights are low precision, and no weight leaves the die. This
module takes the phone rows of ``phone_package`` as the baseline and applies each design change
as a first-order factor on what it moves:

- **bytes sensed per token**, split into routed experts, shared experts and the P2 rest
  (attention, layer-0 dense FFN, LM head);
- **energy per bit sensed**, rebuilt from ``flash_energy`` with the changed tR, planes per die or
  array parameters (the periphery part scales with tR and is shared by the die's planes);
- **flash time**: the simulator's flash part of the token time scales with the bytes each plane
  senses and with tR over planes; the rest of the token time is kept.

The token time is the larger of that time and the power floor (``phone_package.power_floor_s``).
Two changes are also re-run in the simulator itself (a shorter tR, more planes per die), and the
report shows both, as a check on the scaling.

Not counted here, because another piece of work covers them (task "手机 20 ms 组合扫描", 2026-12-27):
the periphery current itself, bitline swing and segmentation, read retry, ECC decoders. Where a
change here depends on them, the report says so. Every value carries a source or is marked as a
placeholder in ``CHANGES``; accuracy of the model-side changes was not checked on K2.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from .flash_energy import BITLINE_KNOBS, array_breakdown, array_params, periphery_pj_per_bit
from .phone_package import (DRAM_PJ_PER_BIT, Case, bytes_breakdown, hold_pages,
                            power_floor_s)
from .explore import configure, simulate
from .phone_target import PRESET
from .phone_package import PHONE_DRAM_GBPS, PHONE_IO_GBPS
from .placeholders import UNCALIBRATED

# Ends: (array end with the wordline levers, sustained power W). Same as phone_package's _wl ends.
ENDS = {"opt": ("low_wl", 6.0), "mid": ("mid_wl", 3.5), "pess": ("high_wl", 2.2)}
END_LABEL = {"opt": "乐观", "mid": "中间", "pess": "悲观"}

# Baselines: 32 read-optimised 3 us dies, P2. "fav": speculative decoding (free draft) and Zipf
# routing with an 8 GB expert cache; "plain": no speculation, uniform routing, no cache.
BASES = {"fav": Case("ro3", True, "opt", 32), "plain": Case("ro3", True, "none", 32)}
BASE_LABEL = {"fav": "投机解码 + Zipf 路由 + 8 GB 缓存", "plain": "无投机、均匀路由、无缓存"}


@dataclass(frozen=True)
class Change:
    key: str
    name: str  # Chinese + English
    trait: str  # the LLM property it rests on
    level: str  # "real" (reachable as far as the sources show) or "aggr" (far end)
    routed_x: float = 1.0  # factor on routed-expert bytes sensed
    shared_x: float = 1.0  # factor on shared-expert bytes sensed
    rest_x: float = 1.0  # factor on the P2 rest
    tR_x: float = 1.0  # factor on tR (periphery energy and flash time)
    planes_x: float = 1.0  # factor on planes per die (die-fixed periphery shared, bandwidth)
    array: dict = field(default_factory=dict)  # array parameters replaced
    time_x: float = 1.0  # extra factor on flash time only (no energy change)
    note: str = ""


# Nested (bit-plane) precision: high-score experts read 4 bits, low-score ones only the top 2
# bit planes, a few skipped; scales (0.5 bit per weight) read in full.
def _bits_factor(low_share: float, low_bits: float, skip: float, high_bits: float = 4.0,
                 scale_bits: float = 0.5) -> float:
    avg = (1 - low_share) * high_bits + low_share * low_bits
    return (avg + scale_bits) / (high_bits + scale_bits) * (1 - skip)


BITPLANE_REAL = _bits_factor(0.30, 2.0, 0.03)  # HOBBIT on Mixtral: 67% high, 30% low, 3% skipped
BITPLANE_AGGR = (2.75 + 0.5) / 4.5  # MatMoE: routed experts at 2.75 bits on average
# Activation sparsity on the down projection's input: one intermediate neuron's column
# (7168 x 4.5 bit = 4032 B) fills one 4 KiB page, so a zero input skips one page of phase B,
# which is a third of an expert. TEAL: 25% near lossless, 40% about 1 point on Llama-3-70B.
SPARSE_REAL, SPARSE_AGGR = 1 - 0.25 / 3, 1 - 0.40 / 3

CHANGES = [
    Change("bitplane", "位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision）",
           "低精度、可分位；门控分数（gate score）告诉我们每个专家有多重要", "real",
           routed_x=BITPLANE_REAL,
           note="HOBBIT：Mixtral 上 30% 专家用低精度、3% 跳过，GSM8K 和 TruthfulQA 掉不到 1%"),
    Change("bitplane", "位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision）",
           "同上", "aggr", routed_x=BITPLANE_AGGR,
           note="MatMoE：路由专家平均 2.75 bit，高位切片（MSB slicing）"),
    Change("jointkb", "按 token 选专家个数和位宽（joint expert count and precision）",
           "每个 token 每层按比特预算同时定专家个数和每个专家的位宽", "real",
           routed_x=(10 + 0.5 * 3.31) / 36,
           note="Lee 等 arXiv 2612.31103：Qwen3-30B-A3B，预算 10 bit 平均 3.31 个专家，比 BF16 掉 1.3 到 3.0 个百分点；"
                "和门控分数降精度不叠加"),
    Change("jointkb", "按 token 选专家个数和位宽（joint expert count and precision）", "同上", "aggr",
           routed_x=(8 + 0.5 * 2.65) / 36, note="预算 8 bit，专家个数按比例假设 2.65（占位）"),
    Change("sparse", "按激活稀疏跳页（activation-sparsity page skipping）",
           "阶段 A 算完就知道 down 投影的哪些输入接近 0", "real",
           routed_x=SPARSE_REAL, shared_x=SPARSE_REAL, note="TEAL 25% 稀疏，只跳阶段 B"),
    Change("sparse", "按激活稀疏跳页（activation-sparsity page skipping）", "同上", "aggr",
           routed_x=SPARSE_AGGR, shared_x=SPARSE_AGGR, note="TEAL 40% 稀疏，只跳阶段 B"),
    Change("timing", "放宽感测时序（relaxed sensing timing）",
           "能容忍少量错误；数据每晚重写，保持时间只要一天", "real", tR_x=0.75,
           note="Park 等 ASPLOS 2021：预充电（tPRE）减 40%，tR 减 25%（12 个月保持、2K 次写擦的最坏情况）"),
    Change("timing", "放宽感测时序（relaxed sensing timing）", "同上", "aggr", tR_x=0.66,
           note="同一篇：tPRE 最多减 54%，按 tPRE 占 tR 62.5% 折算 tR 减 34%"),
    Change("planes", "每颗 die 更多 plane（more planes per die）",
           "所有 plane 每个 token 都同时在读，固定外围（periphery）由更多 plane 分摊", "real",
           planes_x=2.0, note="16 到 32 个 plane；XL-FLASH 是 16 个 plane、4 KB 页"),
    Change("planes", "每颗 die 更多 plane（more planes per die）", "同上", "aggr", planes_x=4.0,
           note="16 到 64 个 plane，占位"),
    Change("sa", "简化感测放大器（simpler sense amplifier）",
           "SLC 只有一个判决阈值；能容忍少量错误", "real", array={"e_sa_fJ": 200.0},
           note="325 降到 200 fJ，占位"),
    Change("sa", "简化感测放大器（simpler sense amplifier）", "同上", "aggr",
           array={"e_sa_fJ": 100.0}, note="降到 100 fJ，占位"),
    Change("vpass", "降低导通电压（lower pass voltage）",
           "数据每晚重写，保持时间不到 4 天，阈值分布窄", "real", array={"v_pass": 3.36},
           note="Cai 等 DSN 2015：保持时间不到 4 天时 V_pass 可降约 4%（3.5 V 降到 3.36 V）"),
    Change("vpass", "降低导通电压（lower pass voltage）", "同上", "aggr",
           array={"v_pass": 3.0}, note="降到 3.0 V，占位"),
    Change("overlap", "预充电和计算重叠（precharge overlapped with compute）",
           "每层要读哪些页，路由一出来就确定", "real", time_x=0.85,
           note="占位：下一页预充电和这一页的感测或 MAC 重叠，flash 时间省 15%，不省能耗"),
    Change("overlap", "预充电和计算重叠（precharge overlapped with compute）", "同上", "aggr",
           time_x=0.75, note="占位：省 25%"),
]
COMBOS = {
    "real": ["bitplane", "sparse", "timing", "planes", "sa", "vpass", "overlap"],
    "energy_only": ["timing", "planes", "sa", "vpass"],  # die changes only, model untouched
    # joint count and precision in place of gate-score precision (both pick the bit widths)
    "real_joint": ["jointkb", "sparse", "timing", "planes", "sa", "vpass", "overlap"],
}
COMBO_LABEL = {"real": "全部（模型侧 + 芯片侧）", "energy_only": "只改芯片（模型不动）",
               "real_joint": "全部，降精度换成按 token 选个数和位宽"}
# A pointer, not this module's work: the bitline far end of PR #9 (``flash_energy.BITLINE_KNOBS``:
# 1 mm segments, 0.3 V swing, 1.0 V supply, 100 fJ sense amplifier) on top of every change here.
# The bitline levers are being worked out properly elsewhere (task "手机 20 ms 组合扫描").
BITLINE_POINTER = Change("bitline", "加 PR #9 位线远端（另一项工作在细算）", "", "", array=dict(BITLINE_KNOBS))

SOURCES = {
    "HOBBIT (Tang et al. 2024), mixed-precision expert offloading": "https://arxiv.org/abs/2411.01433",
    "MatMoE (2026), Matryoshka MoE, bit-plane nested experts": "https://arxiv.org/abs/2611.01704",
    "Matryoshka Quantization (Nair et al. 2025), MSB slicing int8/int4/int2": "https://arxiv.org/abs/2502.06786",
    "Any-Precision LLM (Park et al. ICML 2024), bit-plane layout": "https://arxiv.org/abs/2402.10517",
    "Lee, Kim, Han (arXiv 2612.31103), joint expert count and precision per token": "https://arxiv.org/abs/2612.31103",
    "TEAL (Liu et al. ICLR 2025), training-free activation sparsity": "https://arxiv.org/abs/2408.14690",
    "LLM in a flash (Alizadeh et al. 2023), sparsity to read less from flash": "https://arxiv.org/abs/2312.11514",
    "Park et al. ASPLOS 2021, read timing reduction (tPRE -40%, tR -25%)": "https://arxiv.org/abs/2104.09611",
    "Cai et al. DSN 2015, V_pass tuning (-4% at <4 days retention)": "https://arxiv.org/abs/1805.03283",
    "TechInsights on Kioxia XL-FLASH (16 planes, 4 KB pages)": "https://www.techinsights.com/blog/memory/kioxias-new-xl-flash-ultra-low-latency-nand-application",
}


def per_bit(end: str, planes: int, page_bytes: int, tR_us: float, hold: float,
            array: dict | None = None) -> dict:
    """``flash_energy.per_bit`` with array parameters lowered (a change never makes an end
    worse: a value above the end's own is ignored; not for the knobs end). The bitline level
    ``v_bl`` of the middle end is the exception: it is a setting (``mid_v_bl``), so a lever that
    names it sets it exactly, and the old 0.7 V stays comparable when the default is 0.5 V."""
    p0 = array_params(end, hold)
    p = replace(p0, **{k: v if k == "v_bl" and end.startswith("mid") else min(v, getattr(p0, k)) for k, v in (array or {}).items()})
    a = array_breakdown(p)
    per = periphery_pj_per_bit(planes, page_bytes, tR_us)
    out = {**a, "die_fixed": per["die_fixed"], "plane_bias": per["plane_bias"]}
    out["periphery"] = out["die_fixed"] + out["plane_bias"]
    out["total"] = out["array"] + out["periphery"]
    return out


@dataclass
class Base:
    key: str
    T_sim: float  # s, simulator
    flash_s: float  # flash part of the simulated time
    routed: float  # bytes sensed per token
    shared: float
    rest: float
    dram: float
    planes: int
    page_bytes: int
    tR_us: float
    hold: float


def _run(c: Case, **lev_kw):
    lev = replace(c.scenario.levers(c.n_dies), io_GBps=PHONE_IO_GBPS, **lev_kw)
    cfg = configure(PRESET, lev, c.scenario.model).with_(dram_GBps=PHONE_DRAM_GBPS)
    return simulate(cfg, lev, 6), cfg


def base(key: str) -> Base:
    c = BASES[key]
    r, cfg = _run(c)
    tau = r["tau"] if r["tau"] > 0 else 1.0
    shared = bytes_breakdown()["shared_GB"] * 1e9 / tau
    moe = r["moe_bytes_sensed_per_token"]
    return Base(key, r["T_token_s"], r["moe_flash_s"] + r["attn_flash_s"] + r["other_flash_s"],
                moe - shared, shared, r["flash_bytes_sensed_per_token"] - moe,
                r["dram_bytes_per_token"], cfg.planes, cfg.page_bytes, cfg.tR_us,
                hold_pages(cfg, c.n_dies))


def combine(changes: list[Change]) -> Change:
    out = Change("combo", "", "", "")
    for ch in changes:
        out = replace(out, routed_x=out.routed_x * ch.routed_x,
                      shared_x=out.shared_x * ch.shared_x, rest_x=out.rest_x * ch.rest_x,
                      tR_x=out.tR_x * ch.tR_x, planes_x=out.planes_x * ch.planes_x,
                      array={**out.array, **ch.array}, time_x=out.time_x * ch.time_x)
    return out


def evaluate(b: Base, ch: Change | None) -> dict:
    ch = ch or Change("none", "", "", "")
    sensed0 = b.routed + b.shared + b.rest
    sensed = b.routed * ch.routed_x + b.shared * ch.shared_x + b.rest * ch.rest_x
    planes = int(round(b.planes * ch.planes_x))
    tR = b.tR_us * ch.tR_x
    flash_s = b.flash_s * (sensed / sensed0) * ch.tR_x / ch.planes_x * ch.time_x
    T_die = b.T_sim - b.flash_s + flash_s
    row = {"sensed_GB": sensed / 1e9, "T_die_s": T_die}
    for end, (ak, pw) in ENDS.items():
        e = per_bit(ak, planes, b.page_bytes, tR, b.hold, ch.array)
        row[f"pj_{end}"] = e["total"]
        row[f"parts_{end}"] = e
        row[f"T_{end}_s"] = max(T_die, power_floor_s(sensed, b.dram, e["total"], pw))
        row[f"E_{end}_mJ"] = 8 * (sensed * e["total"] + b.dram * DRAM_PJ_PER_BIT) * 1e-9
    return row


def check_rows(key: str = "fav") -> list[tuple[str, float, float]]:
    """(change, scaled die time ms, simulated die time ms) for the two changes the simulator
    itself can take: a shorter tR, and twice the planes per die."""
    b = base(key)
    c = BASES[key]
    out = []
    for label, ch, kw in [("tR × 0.75", Change("t", "", "", "", tR_x=0.75), {"tR_us": b.tR_us * 0.75}),
                          ("plane × 2", Change("p", "", "", "", planes_x=2.0), {"planes_x": 2})]:
        r, _ = _run(c, **kw)
        out.append((label, evaluate(b, ch)["T_die_s"] * 1e3, r["T_token_s"] * 1e3))
    return out


def run(keys=("fav", "plain")) -> dict:
    res = {}
    for k in keys:
        b = base(k)
        rows = [("基线（baseline）", "", evaluate(b, None))]
        for ch in CHANGES:
            rows.append((ch.name, ch.level, evaluate(b, ch), ch))
        for ck, names in COMBOS.items():
            for lvl in ("real", "aggr"):
                chs = [c for c in CHANGES if c.key in names and c.level == lvl]
                rows.append((COMBO_LABEL[ck], lvl, evaluate(b, combine(chs))))
        chs = [c for c in CHANGES if c.key in COMBOS["real"] and c.level == "real"]
        rows.append(("全部可达 + " + BITLINE_POINTER.name, "real",
                     evaluate(b, combine(chs + [BITLINE_POINTER]))))
        res[k] = (b, rows)
    return res


LEVEL = {"real": "可达", "aggr": "激进", "": ""}


def report(res: dict, checks: list | None = None) -> str:
    L = ["# 专用 NAND：按 LLM 推理特性逐条改（探索性，未校准）", "",
         "由 `python -m hbf_sim llm-nand` 生成。不按 plan 第 4 节评判。基线是手机 32 颗读优化 die"
         "（tR 3 µs、每颗 16 个 plane、4 KiB 页）、P2、字线四条优化（`phone_package` 的“加字线”三端）。"
         "每条改动按一阶比例作用在感测字节、每 bit 能耗和闪存时间上，token 时间取模拟时间和功耗下限"
         "（读能耗 ÷ 持续功耗）中较大的。乐观 = 阵列低端 + 6 W，中间 = 阵列中间 + 3.5 W，"
         "悲观 = 阵列高端 + 2.2 W。外围电流、位线、读重试、ECC 由另一项工作在算，这里不动。", ""]
    if checks:
        L += ["## 一阶比例和模拟器对照（只看 die 的时间，ms）", "",
              "| 改动 | 按比例 | 模拟器重跑 |", "| --- | --- | --- |"]
        L += [f"| {a} | {s:.1f} | {m:.1f} |" for a, s, m in checks]
        L.append("")
    for k, (b, rows) in res.items():
        r0 = rows[0][2]
        L += [f"## {BASE_LABEL[k]}", "",
              f"每 token 感测：路由专家 {b.routed / 1e9:.2f} GB、共享专家 {b.shared / 1e9:.2f} GB、"
              f"P2 其余 {b.rest / 1e9:.2f} GB；DRAM {b.dram / 1e9:.2f} GB；只看 die "
              f"{b.T_sim * 1e3:.1f} ms（其中闪存部分 {b.flash_s * 1e3:.1f} ms）；连读页数 {b.hold:.0f}。",
              "", "| 改动 | 档 | 感测 GB/token | 只看 die（ms） | 每 bit 能耗 pJ（乐观 / 中间 / 悲观） | "
              "token 时间 ms（乐观 / 中间 / 悲观） | 中间档 token/s |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
        for row in rows:
            name, lvl, r = row[0], row[1], row[2]
            L.append(f"| {name} | {LEVEL[lvl]} | {r['sensed_GB']:.2f} | {r['T_die_s'] * 1e3:.1f} | "
                     f"{r['pj_opt']:.2f} / {r['pj_mid']:.2f} / {r['pj_pess']:.2f} | "
                     f"{r['T_opt_s'] * 1e3:.0f} / {r['T_mid_s'] * 1e3:.0f} / {r['T_pess_s'] * 1e3:.0f} | "
                     f"{1 / r['T_mid_s']:.1f} |")
        p = r0["parts_mid"]
        L += ["", f"基线中间档每 bit：位线 {p['bitline']:.2f}、单元电流 {p['cell_current']:.2f}、"
              f"字线 {p['wordline']:.3f}、感测放大器 {p['sense_amp']:.2f}、固定外围 {p['die_fixed']:.2f}、"
              f"plane 偏置 {p['plane_bias']:.2f}，合计 {p['total']:.2f} pJ。", ""]
    L += ["## 每条的说明和出处", ""]
    L += [f"- {c.name}（{LEVEL[c.level]}）：{c.note}" for c in CHANGES]
    L += ["", "## 出处链接", ""] + [f"- {k}: {v}" for k, v in SOURCES.items()]
    L += ["", f"状态：{UNCALIBRATED}。模型侧改动（降精度、激活稀疏）没在 K2 上验证精度。", ""]
    return "\n".join(L)


def llm_nand(out_dir: str | Path, reduced: bool = False) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    res = run(("fav",) if reduced else ("fav", "plain"))
    checks = None if reduced else check_rows("fav")
    (out_dir / "llm_nand.md").write_text(report(res, checks))
    return res
