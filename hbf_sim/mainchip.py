"""The main chip's part of each layer, read from DRAM (placement P1, plan section 2.3).

Each part takes the larger of its DRAM bytes over the DRAM bandwidth and its
operations over the main chip's peak (the roofline of gate 4). Weights kept in DRAM
are INT8 by default; the KV cache is BF16; K3's KDA state is read and written once
per token.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import RunConfig
from .models import ACT_BYTES


@dataclass(frozen=True)
class Part:
    name: str
    dram_bytes: float
    ops: float

    def time(self, dram_bw: float, peak_ops: float) -> float:
        return max(self.dram_bytes / dram_bw, self.ops / peak_ops if peak_ops > 0 else 0.0)


def layer_parts(cfg: RunConfig, layer: int) -> list[Part]:
    """What the main chip reads and computes for one layer, before the flash part."""
    m = cfg.shape
    bpp = cfg.dram_format_bytes
    a = m.attn[layer]
    ctx = cfg.context
    state = (a.state_elems * cfg.kda_state_bytes + a.conv_elems * ACT_BYTES) * 2  # read, write
    parts = [Part("attention", a.params * bpp + a.kv_bytes_per_ctx * ctx + state,
                  2 * a.params + a.ops_per_ctx * ctx + 4 * a.state_elems)]
    if layer < m.n_dense:
        parts.append(Part("dense-ffn", m.dense_ffn_params * bpp, 2 * m.dense_ffn_params))
    else:
        extra = m.router_params + m.latent_proj_params
        parts.append(Part("router+latent", extra * bpp, 2 * extra))
    return parts


def lm_head(cfg: RunConfig) -> Part:
    p = cfg.shape.embed_params
    return Part("lm-head", p * cfg.dram_format_bytes, 2 * p)


def layer_time(cfg: RunConfig, layer: int) -> float:
    bw, peak = cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12
    return sum(p.time(bw, peak) for p in layer_parts(cfg, layer))


def main_times(cfg: RunConfig) -> list[float]:
    return [layer_time(cfg, i) for i in range(cfg.shape.n_layers)]


def lm_head_time(cfg: RunConfig) -> float:
    return lm_head(cfg).time(cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12)


def dram_bytes_per_token(cfg: RunConfig) -> float:
    total = sum(p.dram_bytes for i in range(cfg.shape.n_layers) for p in layer_parts(cfg, i))
    return total + lm_head(cfg).dram_bytes
