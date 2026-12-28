"""Exploratory: what PACER's measured expert-cache hits say about K2's routing on a phone.

Asked for on 2026-12-27 (the user: "按这三条重跑模拟器"). PACER (arXiv 2612.02987, preprint)
reports that at batch size 1, 53% to 90% of the bursts a decode step reads are already in the
HBM expert cache in steady state, across five MoE models (Kimi K2 among them; the paper does
not give K2's own value). Those hits are on a B200 package (179 GiB of HBM) with a policy that
keeps frequent experts and protects experts it predicts, so they are not the phone's hit rate:
the phone's 8 GB cache holds about 1% of K2's experts, and on the phone a predicted expert still
has to be sensed.

What carries over is how skewed routing is. This module fits the Zipf exponent ``s`` that would
give PACER's hit rate with a frequency cache holding a share ``f`` of each layer's experts, then
reads off the hit rate the phone's cache would get at that ``s``. PACER does not state ``f``;
``PACER_CACHE_SHARE`` brackets it (my estimate, see ``PACER_NOTES``). Prefetch hits count in
PACER's figure and not here, so the fitted ``s`` is an upper bound on frequency skew.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

PACER_HITS = (0.53, 0.90)  # batch 1, steady state, share of bursts read already cached
PACER_CACHE_SHARE = {"low": 0.10, "mid": 0.30, "high": 0.50}  # share of experts cached (estimate)
TRIALS = 4000
SEED = 7

PACER_NOTES = [
    ("batch 1 稳态下 53% 到 90% 的读已在 HBM 专家缓存里（按 burst 计，五个模型，含 Kimi K2，未单列 K2）",
     "PACER（arXiv 2612.02987，预印本）第 5.4 节", "https://arxiv.org/abs/2612.02987"),
    ("每个 B200 封装 179 GiB HBM、8 个 HBF 堆栈各 512 GiB；缓存策略保留高频专家并保护预测到的专家",
     "PACER 表 1 和第 4 节", "https://arxiv.org/abs/2612.02987"),
    ("LRU 下相邻两步几乎不复用：上一步读过 51% 到 87% 的专家，本步缓存命中最多 4.2%（batch 16）",
     "PACER 第 3 节", "https://arxiv.org/abs/2612.02987"),
    ("缓存占专家的比例：论文没给。一个封装 179 GiB HBM 几乎全给缓存时，K2（约 560 GB 专家，INT4）约 33%，"
     "DeepSeek-V3（FP8）约 28%，Llama-4 Maverick（BF16）约 23%；取 10% / 30% / 50% 三档", "我的推算（占位）", ""),
]


def _pop(n: int, s: float) -> np.ndarray | None:
    if s <= 0:
        return None
    w = 1.0 / np.arange(1, n + 1) ** s
    return w / w.sum()


@lru_cache(maxsize=None)
def routed_hit_rate(s: float, cached: int, n_experts: int = 384, top_k: int = 8,
                    trials: int = TRIALS, seed: int = SEED) -> float:
    """Share of routed experts chosen (top_k of n_experts without replacement, Zipf ``s`` by
    rank, as ``layout.choose_experts``) that are among the ``cached`` most popular."""
    if cached <= 0:
        return 0.0
    if cached >= n_experts:
        return 1.0
    p = _pop(n_experts, s)
    if p is None:
        return cached / n_experts
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(trials):
        hits += int((rng.choice(n_experts, size=top_k, replace=False, p=p) < cached).sum())
    return hits / (trials * top_k)


def zipf_s_for_hit(target: float, cached: int, n_experts: int = 384, top_k: int = 8,
                   lo: float = 0.0, hi: float = 3.0, steps: int = 30) -> float:
    """The Zipf exponent at which ``routed_hit_rate`` is ``target`` (bisection; the hit rate
    rises with ``s``). Returns ``hi`` if even that falls short."""
    if routed_hit_rate(hi, cached, n_experts, top_k) < target:
        return hi
    for _ in range(steps):
        mid = (lo + hi) / 2
        if routed_hit_rate(round(mid, 4), cached, n_experts, top_k) < target:
            lo = mid
        else:
            hi = mid
    return round(hi, 2)


def fitted_exponents(n_experts: int = 384, top_k: int = 8) -> dict[str, tuple[float, float]]:
    """For each cache-share bracket, the Zipf exponents that give PACER's low and high hits."""
    out = {}
    for k, f in PACER_CACHE_SHARE.items():
        c = max(1, round(f * n_experts))
        out[k] = tuple(zipf_s_for_hit(h, c, n_experts, top_k) for h in PACER_HITS)
    return out
