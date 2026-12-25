"""Model shapes of plan section 2.2, and the sizes derived from them.

K2 and K3 were checked against their published ``config.json`` on 2026-12-12.
K2-phone's depth (15 layers) is a proposal and an open item of plan section 7,
so it is marked as a placeholder.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from .placeholders import mark

ACT_BYTES = 2  # activations are BF16 (plan section 2.2)


@dataclass(frozen=True)
class WeightFormat:
    """A weight format stored in flash: a code per weight and a scale per group."""

    name: str
    code_bits: int
    group: int  # weights sharing one scale; 0 means no scale
    scale_bits: int

    @property
    def bits(self) -> float:
        return self.code_bits + (self.scale_bits / self.group if self.group else 0.0)


# K2 Thinking's release: INT4, symmetric, group 32. The scale's width is not in
# the config; 16 bits is assumed (plan section 2.2), so 4.5 bits per weight.
INT4_G32 = WeightFormat("int4-g32", 4, 32, 16)
# K3's release: MXFP4, 4-bit floats with an 8-bit power-of-two scale per 32.
MXFP4 = WeightFormat("mxfp4", 4, 32, 8)
BF16 = WeightFormat("bf16", 16, 0, 0)
FORMATS = {f.name: f for f in (INT4_G32, MXFP4, BF16)}


@dataclass(frozen=True)
class AttnKind:
    """One kind of attention layer, computed on the main chip from DRAM."""

    name: str
    params: int  # weights per layer
    kv_bytes_per_ctx: int  # KV-cache bytes read per token of context
    ops_per_ctx: int  # main-chip ops per token of context (scores and values)
    state_elems: int  # fixed-size recurrent state, read and written per token
    conv_elems: int  # short-convolution state, read and written per token (BF16)


def _mla(hidden: int, heads: int, q_rank: int, kv_rank: int, nope: int, rope: int,
         v_dim: int, out_gate: bool) -> AttnKind:
    params = (hidden * q_rank + q_rank * heads * (nope + rope) + hidden * (kv_rank + rope)
              + kv_rank * heads * (nope + v_dim) + heads * v_dim * hidden)
    if out_gate:  # K3's gated MLA: a full-rank output gate
        params += hidden * heads * v_dim
    # Absorbed MLA decode: scores over kv_rank + rope per head, values over kv_rank.
    ops = 2 * heads * ((kv_rank + rope) + kv_rank)
    return AttnKind("gated-mla" if out_gate else "mla", params, (kv_rank + rope) * ACT_BYTES,
                    ops, 0, 0)


def _kda(hidden: int, heads: int, head_dim: int, conv: int) -> AttnKind:
    width = heads * head_dim
    params = (3 * hidden * width  # q, k, v
              + hidden * head_dim + head_dim * width  # decay, low rank
              + hidden * heads  # beta
              + hidden * width  # full-rank output gate
              + width * hidden  # output
              + 3 * width * conv)  # short convolutions
    return AttnKind("kda", params, 0, 0, heads * head_dim * head_dim, 3 * width * (conv - 1))


@dataclass(frozen=True)
class ModelShape:
    name: str
    status: str
    n_layers: int
    n_dense: int  # the first n_dense layers have a dense FFN instead of experts
    hidden: int
    vocab: int
    dense_ffn: int
    n_experts: int
    top_k: int
    expert_in: int  # input width of a routed expert (K3: the 3,584-wide latent)
    expert_hidden: int
    shared_in: int
    shared_hidden: int  # hidden width of the shared expert(s), taken as one MLP
    n_shared: int
    latent_proj_params: int  # per MoE layer, on the main chip under P1 (K3 only)
    attn: tuple[AttnKind, ...]  # one per layer
    routed_format: WeightFormat
    placeholder: str | None = None  # key into placeholders.OPEN_ITEMS

    # -- counts -------------------------------------------------------------
    @property
    def n_moe(self) -> int:
        return self.n_layers - self.n_dense

    @property
    def expert_params(self) -> int:
        return 3 * self.expert_in * self.expert_hidden

    @property
    def shared_params(self) -> int:
        return 3 * self.shared_in * self.shared_hidden

    @property
    def router_params(self) -> int:
        return self.n_experts * self.hidden

    @property
    def dense_ffn_params(self) -> int:
        return 3 * self.hidden * self.dense_ffn

    @property
    def embed_params(self) -> int:
        return self.vocab * self.hidden

    @cached_property
    def attn_params(self) -> int:
        return sum(a.params for a in self.attn)

    @cached_property
    def total_params(self) -> int:
        return (self.n_moe * (self.n_experts * self.expert_params + self.shared_params
                              + self.router_params + self.latent_proj_params)
                + self.n_dense * self.dense_ffn_params + self.attn_params + 2 * self.embed_params)

    @cached_property
    def active_params(self) -> int:
        return (self.n_moe * (self.top_k * self.expert_params + self.shared_params
                              + self.router_params + self.latent_proj_params)
                + self.n_dense * self.dense_ffn_params + self.attn_params + self.embed_params)


def k2_shape(n_layers: int = 61, name: str = "k2", status: str = "verified",
             placeholder: str | None = None) -> ModelShape:
    """Kimi K2 (config.json of Kimi-K2-Instruct and Kimi-K2-Thinking)."""
    mla = _mla(7168, 64, 1536, 512, 128, 64, 128, out_gate=False)
    return ModelShape(
        name=name, status=status, n_layers=n_layers, n_dense=1, hidden=7168, vocab=163840,
        dense_ffn=18432, n_experts=384, top_k=8, expert_in=7168, expert_hidden=2048,
        shared_in=7168, shared_hidden=2048, n_shared=1, latent_proj_params=0,
        attn=(mla,) * n_layers, routed_format=INT4_G32, placeholder=placeholder)


def k3_shape() -> ModelShape:
    """Kimi K3 (config.json, model card and model code on Hugging Face, revision 0352df4)."""
    hidden, latent = 7168, 3584
    kda = _kda(hidden, 96, 128, 4)
    mla = _mla(hidden, 96, 1536, 512, 128, 64, 128, out_gate=True)
    # Full-attention (gated MLA) layers, 1-indexed in the config: every fourth, plus the last.
    full = set(range(4, 93, 4)) | {93}
    attn = tuple(mla if (i + 1) in full else kda for i in range(93))
    return ModelShape(
        name="k3", status="verified", n_layers=93, n_dense=1, hidden=hidden, vocab=163840,
        dense_ffn=33792, n_experts=896, top_k=16, expert_in=latent, expert_hidden=3072,
        shared_in=hidden, shared_hidden=2 * 3072, n_shared=2,
        latent_proj_params=2 * hidden * latent, attn=attn, routed_format=MXFP4)


MODELS: dict[str, ModelShape] = {
    "k2": k2_shape(),
    # Depth is my proposal (plan section 7, still open): a placeholder.
    "k2-phone": k2_shape(15, name="k2-phone", status=mark("k2_phone_depth"),
                         placeholder="k2_phone_depth"),
    "k3": k3_shape(),
}


@dataclass(frozen=True)
class FlashSizes:
    """What one model puts in flash, in a given format (plan sections 2.2 and 2.3)."""

    model: ModelShape
    shared_format: WeightFormat

    @property
    def routed_format(self) -> WeightFormat:
        return self.model.routed_format

    # One "row" of phase A is a gate row and an up row for the same index of h;
    # one row of phase B is a down-projection row, one per output value.
    @property
    def expert_rows_a(self) -> int:
        return self.model.expert_hidden

    @property
    def expert_row_bytes_a(self) -> float:
        return 2 * self.model.expert_in * self.routed_format.bits / 8

    @property
    def expert_rows_b(self) -> int:
        return self.model.expert_in

    @property
    def expert_row_bytes_b(self) -> float:
        return self.model.expert_hidden * self.routed_format.bits / 8

    @property
    def shared_rows_a(self) -> int:
        return self.model.shared_hidden

    @property
    def shared_row_bytes_a(self) -> float:
        return 2 * self.model.shared_in * self.shared_format.bits / 8

    @property
    def shared_rows_b(self) -> int:
        return self.model.shared_in

    @property
    def shared_row_bytes_b(self) -> float:
        return self.model.shared_hidden * self.shared_format.bits / 8

    @property
    def expert_bytes(self) -> float:
        return self.model.expert_params * self.routed_format.bits / 8

    @property
    def shared_bytes(self) -> float:
        return self.model.shared_params * self.shared_format.bits / 8

    @property
    def total_bytes(self) -> float:
        m = self.model
        return m.n_moe * (m.n_experts * self.expert_bytes + self.shared_bytes)

    @property
    def active_bytes_per_layer(self) -> float:
        return self.model.top_k * self.expert_bytes + self.shared_bytes

    @property
    def active_bytes_per_token(self) -> float:
        return self.model.n_moe * self.active_bytes_per_layer

    @property
    def f_active(self) -> float:
        return self.active_bytes_per_token / self.total_bytes

    @property
    def active_weights_per_token(self) -> int:
        m = self.model
        return m.n_moe * (m.top_k * m.expert_params + m.shared_params)

    # Vectors that cross the flash I/O in one MoE layer (plan section 2.6).
    @property
    def x_bytes(self) -> int:
        m = self.model
        width = m.expert_in + (m.shared_in if m.shared_in != m.expert_in else 0)
        return width * ACT_BYTES

    @property
    def h_bytes(self) -> int:
        m = self.model
        return (m.top_k * m.expert_hidden + m.shared_hidden) * ACT_BYTES

    @property
    def out_bytes(self) -> int:
        return self.x_bytes

    @property
    def gate_up_values(self) -> int:
        """Pre-activation values of phase A: what layout L2 must sum across planes."""
        m = self.model
        return 2 * (m.top_k * m.expert_hidden + m.shared_hidden)

    @property
    def out_values(self) -> int:
        return self.out_bytes // ACT_BYTES


def flash_sizes(model: ModelShape, shared_format: str = "routed") -> FlashSizes:
    fmt = model.routed_format if shared_format == "routed" else FORMATS[shared_format]
    return FlashSizes(model, fmt)
