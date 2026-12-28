"""Exploratory: the fewest dies that bring the phone to 20 ms per token (about 50 tokens/s).

Asked for on 2026-12-22 (the user: "如何在手机上达到50", then "开线程扫一下"). Like
``hbf_sim.explore`` this is exploration, not judging: nothing here feeds the exit criteria of
plan section 4. Every value it adds is an uncalibrated placeholder.

For each scenario (a model and a set of levers, ``Scenario``), it searches the smallest die
count at which a token takes at most ``TARGET_S``. The time per token is the exploration's
``simulate`` with the die count fixed (``Levers.n_dies``). It falls roughly as one over the
die count until the parts that do not scale with dies (the main chip's DRAM-bound part, the
vector I/O, the drafts) dominate, so a scenario may never reach the target.

Levers swept, beside the model (K2 1T or K2-phone, 15 layers, about 242B):

- the die: the read-optimized die at 2, 3 or 5 us (its own point is 5 us; 3 us, the middle
  since 2026-12-27, is Kioxia XL-FLASH gen 3's average), or the baseline QLC die run as pSLC
  (20 us);
- placement P2 on or off (P1: attention, dense FFN and LM head in DRAM);
- speculative decoding: none, m = 4 at acceptance 0.8 with free drafts, or with a draft model
  read from DRAM (``DRAFT_GB`` per draft token);
- routing and the expert cache: uniform or Zipf s = 1 routing, with no cache or a
  ``CACHE_GB`` cache in DRAM.

DRAM weights are INT4 throughout (the exploration's cheapest lever). The DRAM a scenario
keeps resident (``dram_resident_GB``) is estimated and checked against the preset's DRAM.
"""

from __future__ import annotations

import itertools
import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import make_config
from .explore import INT4_DRAM_BYTES, Levers, configure, p2_flash_bytes, simulate
from .placeholders import UNCALIBRATED

PRESET = "phone"
TARGET_S = 0.020
MAX_DIES = 256
CACHE_GB = 8.0  # half the phone's 16 GB of DRAM (placeholder)
DRAFT_GB = 0.5  # DRAM bytes per draft token: a ~1B draft model at INT4 (placeholder)
PACKAGE_DIES = 16  # dies a phone's storage package might hold (placeholder, not cited)

PHONE_PLACEHOLDERS: dict[str, str] = {
    "target": "20 ms per token is about 50 tokens per second.",
    "cache_GB": f"{CACHE_GB:g} GB of the phone's DRAM free for an expert cache.",
    "draft_GB": f"{DRAFT_GB:g} GB read from DRAM per draft token (a ~1B draft model at INT4).",
    "package": f"A phone's storage package holding about {PACKAGE_DIES} dies; no part cited.",
    "zipf": "Zipf s = 1 routing is synthetic; K2's real routing locality is not measured.",
}

# Read-optimized die at 2 / 3 / 5 us (optimistic / middle / pessimistic since 2026-12-27: the
# middle is Kioxia XL-FLASH gen 3's 3 us average read latency; 2 us is what FLINT and PACER
# assume; 5 us is the die point's own), and the baseline QLC die run as pSLC.
DIES = {"ro2": ("ro", 2.0), "ro3": ("ro", 3.0), "ro5": ("ro", 0.0), "qlc": ("", 0.0)}
DIE_TR_US = {"ro2": 2.0, "ro3": 3.0, "ro5": 5.0, "qlc": 20.0}
SPECS = {"none": (1, 0.0), "free": (4, 0.0), "draft": (4, DRAFT_GB)}
CACHES = {"none": (0.0, "uniform"), "cache": (CACHE_GB, "uniform"),
          "zipf": (0.0, "zipf"), "zipf+cache": (CACHE_GB, "zipf")}


@dataclass(frozen=True)
class Scenario:
    model: str
    die: str  # key of DIES
    p2: bool
    spec: str  # key of SPECS
    cache: str  # key of CACHES
    zipf: float = 1.0  # Zipf exponent when the routing is Zipf

    def levers(self, n_dies: int = 0) -> Levers:
        point, tr = DIES[self.die]
        m, draft = SPECS[self.spec]
        cache_gb, routing = CACHES[self.cache]
        return Levers(tR_us=tr, die_point=point, dram_int4=True, p2=self.p2, m=m,
                      draft_GB=draft, routing=routing, zipf_s=self.zipf if routing == "zipf" else 0.0,
                      cache_GB=cache_gb, n_dies=n_dies)

    @property
    def label(self) -> str:
        die = {"ro2": "ro 2 µs", "ro3": "ro 3 µs", "ro5": "ro 5 µs", "qlc": "QLC 20 µs"}[self.die]
        spec = {"none": "无投机", "free": "投机 m=4（草稿免费）",
                "draft": f"投机 m=4（草稿 {DRAFT_GB:g} GB）"}[self.spec]
        cache = {"none": "均匀路由", "cache": f"均匀路由 + 缓存 {CACHE_GB:g} GB",
                 "zipf": f"Zipf {self.zipf:g}",
                 "zipf+cache": f"Zipf {self.zipf:g} + 缓存 {CACHE_GB:g} GB"}[self.cache]
        return f"{self.model} · {die} · {'P2' if self.p2 else 'P1'} · {spec} · {cache}"

    def assumptions(self) -> list[str]:
        """The uncalibrated, optimistic assumptions this scenario leans on (beyond the
        simulator's own placeholders)."""
        out = []
        if self.die in ("ro2", "ro3"):
            out.append(f"tR {DIE_TR_US[self.die]:g} µs")
        if self.die in ("ro2", "ro3", "ro5"):
            out.append("读优化 die")
        if self.p2:
            out.append("P2")
        if self.spec in ("free", "draft"):
            out.append("投机解码 α=0.8")
        if self.spec == "free":
            out.append("草稿免费")
        if self.cache in ("zipf", "zipf+cache"):
            out.append("Zipf 局部性")
        if self.cache in ("cache", "zipf+cache"):
            out.append(f"{CACHE_GB:g} GB DRAM 缓存")
        if self.model == "k2-phone":
            out.append("K2-phone 质量")
        return out


def scenarios() -> list[Scenario]:
    return [Scenario(*c) for c in itertools.product(("k2", "k2-phone"), DIES, (False, True),
                                                    SPECS, CACHES)]


def min_dies(sc: Scenario) -> int:
    lev = sc.levers()
    cfg = make_config(PRESET, sc.model, **({"die_point": lev.die_point} if lev.die_point else {}))
    total = cfg.sizes.total_bytes + (p2_flash_bytes(cfg) if sc.p2 else 0.0)
    return math.ceil(total / cfg.capacity_bytes - 1e-9)


def dram_resident_GB(sc: Scenario) -> float:
    """DRAM the scenario keeps resident: weights the main chip reads (INT4), routers, the KV
    cache at the preset's context, the expert cache and the draft model."""
    cfg = make_config(PRESET, sc.model)
    s = cfg.shape
    params = s.n_moe * s.router_params
    if not sc.p2:
        params += s.attn_params + s.n_dense * s.dense_ffn_params + s.embed_params
    kv = sum(a.kv_bytes_per_ctx for a in s.attn) * cfg.context
    draft = SPECS[sc.spec][1]
    return (params * INT4_DRAM_BYTES + kv) / 1e9 + CACHES[sc.cache][0] + draft


def run_at(sc: Scenario, n_dies: int, moe_layers: int | None) -> dict:
    lev = sc.levers(n_dies)
    return simulate(configure(PRESET, lev, sc.model), lev, moe_layers)


def search(sc: Scenario, moe_layers: int | None = 6, target: float = TARGET_S,
           max_dies: int = MAX_DIES) -> dict:
    """The smallest die count reaching the target, or the best seen if none does."""
    cache: dict[int, dict] = {}

    def t(d: int) -> float:
        if d not in cache:
            cache[d] = run_at(sc, d, moe_layers)
        return cache[d]["T_token_s"]

    lo = min_dies(sc)
    reached = None
    if t(lo) <= target:
        reached = lo
    else:
        bad, d, good = lo, lo, None
        for _ in range(12):  # secant-like steps up, assuming time ~ 1 / dies
            nxt = min(max_dies, max(d + 1, math.ceil(d * t(d) / target)))
            if t(nxt) <= target:
                good = nxt
                break
            if nxt >= max_dies or (t(nxt) > 0.97 * t(d) and nxt >= 2 * d):
                break  # at the cap, or the time has stopped falling with dies
            bad, d = nxt, nxt
        if good is not None:
            while good - bad > 1:
                mid = (good + bad) // 2
                if t(mid) <= target:
                    good = mid
                else:
                    bad = mid
            reached = good
    d_best = reached if reached is not None else min(cache, key=lambda k: cache[k]["T_token_s"])
    r = dict(cache[d_best])
    r.update({f"scenario_{k}": v for k, v in asdict(sc).items()})
    r.update({
        "scenario": sc.label, "reached": reached is not None,
        "min_dies_capacity": lo, "dies_tried": len(cache),
        "T_at_min_capacity_s": cache[lo]["T_token_s"],
        "assumptions": "; ".join(sc.assumptions()), "n_assumptions": len(sc.assumptions()),
        "dram_resident_GB": dram_resident_GB(sc),
        "target_s": target, "status": UNCALIBRATED,
    })
    return r


def _job(args) -> dict:
    sc, moe_layers = args
    return search(sc, moe_layers)


def run_all(scs: list[Scenario], moe_layers: int | None = 6,
            workers: int | None = None) -> list[dict]:
    workers = workers or max(1, os.cpu_count() or 2)
    jobs = [(sc, moe_layers) for sc in scs]
    if workers == 1:
        return [_job(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_job, jobs, chunksize=1))


def _row(r: dict) -> str:
    dram_flag = " ⚠" if r["dram_resident_GB"] > 16 else ""
    dies = f"{r['dies']}" if r["reached"] else f"（{r['dies']} 时最快）"
    return (f"| {r['scenario']} | {dies} | {r['flash_TB']:.2f} | {r['T_token_s'] * 1e3:.1f} | "
            f"{r['dram_s'] * 1e3:.1f} ({r['dram_share'] * 100:.0f}%) | "
            f"{r['flash_s'] * 1e3:.1f} | {r['io_s'] * 1e3:.1f} | "
            f"{r['dram_resident_GB']:.1f}{dram_flag} | {r['assumptions']} |")


HEADER = ["| 场景 | die 数 | SLC TB | ms/token | DRAM 部分（占比） | 闪存 | I/O | "
          "DRAM 常驻 GB | 依赖的乐观假设 |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]


def report(rows: list[dict]) -> str:
    lines = ["# 手机 20 ms/token 目标：最少 die 数扫描（探索性，未校准）", "",
             "由 `python -m hbf_sim phone-target` 生成。不按 plan 第 4 节评判。每个场景搜索"
             "让每个 token ≤ 20 ms（约每秒 50 个 token）的最少 die 数。“DRAM 部分”是主芯片"
             "受 DRAM 带宽限制的时间、草稿模型读取和专家缓存（expert cache）拖慢的时间之和，"
             "括号里是它占每个 token 时间的比例。“DRAM 常驻”是估计常驻 DRAM 的 GB 数，⚠ 表示"
             "超过手机的 16 GB。新增的占位假设（placeholder）：", ""]
    for k, v in PHONE_PLACEHOLDERS.items():
        lines.append(f"- `{k}`: {v}")
    ok = sorted((r for r in rows if r["reached"]),
                key=lambda r: (r["dies"], r["n_assumptions"], r["T_token_s"]))
    no = sorted((r for r in rows if not r["reached"]), key=lambda r: r["T_token_s"])
    for model in ("k2-phone", "k2"):
        sel = [r for r in ok if r["scenario_model"] == model]
        lines += ["", f"## {model}：能到 20 ms 的场景，按 die 数排序", ""]
        lines += HEADER + [_row(r) for r in sel] if sel else ["（没有）"]
    lines += ["", f"## 在 {MAX_DIES} 个 die 以内到不了 20 ms 的场景", ""]
    lines += HEADER + [_row(r) for r in no] if no else ["（没有）"]
    return "\n".join(lines) + "\n"


def phone_target(out_dir: str | Path, moe_layers: int | None = 6, workers: int | None = None,
                 reduced: bool = False) -> list[dict]:
    out_dir = Path(out_dir)
    scs = scenarios()
    if reduced:
        scs = [Scenario("k2-phone", "ro3", True, "free", "none")]
    rows = run_all(scs, moe_layers, workers)
    from .sweep import write_csv
    write_csv(rows, out_dir / "phone_target.csv")
    (out_dir / "phone_target.md").write_text(report(rows))
    return rows
