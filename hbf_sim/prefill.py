"""Exploratory: prefill (the whole prompt before the first output token) and time to first token.

Asked for on 2026-12-29 (the user: "加上 prefill 模拟"). Version one and every phone result so far
simulate decode at batch 1 only (writeup section 9). Like ``hbf_sim.explore`` this is
exploration, not judging (plan section 4); every value it adds is an uncalibrated placeholder
(``PREFILL_PLACEHOLDERS``). Only the 1T K2 model is supported (``explore._check_k2``).

How a prompt of ``P`` tokens is run:

- **Chunks.** The prompt goes through the model in chunks of ``C`` positions (chunked prefill).
  A chunk is a pass over ``n = C`` positions, as ``explore`` models speculative decoding: in
  each MoE layer the planes sense the union of the chunk's experts once, and a sensed page that
  ``k`` positions use takes ``ceil(k / width) * t_mac`` in the datapath. Dense passes in flash
  (placement P2: attention projections, the layer-0 FFN) take ``ceil(n / width) * t_mac`` per
  page. Vectors over the flash I/O (x, h, outputs) scale with ``n``.
- **Main chip.** Per layer it runs the attention core with causal masking: the ``j``-th position
  of a chunk that starts at offset ``o`` attends to ``o + j + 1`` keys. It reads the KV cache of
  the earlier chunks from DRAM and writes the chunk's own. Two forms (``attn``):
  ``"mha"`` (default) decompresses every key and value with K2's ``kv_b`` matrix on the main
  chip, from DRAM, and then runs ordinary multi-head attention, which is how MLA is usually
  prefilled; ``"absorbed"`` keeps decode's absorbed form (scores over the 576-wide latent;
  under P2 its two extra passes, ``attn-uk`` and ``attn-uv``, run in flash). Routers run on the
  main chip; under P1 the attention projections and the layer-0 FFN do too, reading their
  weights once per chunk. Each part is a roofline: the larger of its DRAM bytes over the DRAM
  bandwidth and its operations over the main chip's peak, as ``mainchip`` does.
- **The first token.** The LM head runs once, for the last position only.
- **Time.** ``T_serial`` adds each layer's main-chip part, vector I/O and flash part, chunk after
  chunk, as decode does. ``T_overlap`` is a lower bound for a prefill that overlaps them fully
  (sub-chunks pipelined): per chunk, the largest of the main chip's time, the planes' busy time
  and the vector link's bytes over its bandwidth.
- **Power.** Energy adds the bytes sensed and the DRAM bytes (as ``phone_package``) and, new
  here, the multiply-accumulates in the bonded datapath and the main chip's operations
  (``MAC_PJ``). The die periphery draws while the die is in the flash part, as
  ``state_read``'s main rule (``state_read.periphery_die_w``); the bounds "only while sensing"
  and "all die time" are kept beside it. The power-limited time is the larger of the time and
  the energy over the sustained power, at the three ends ``llm_nand.ENDS`` uses.

The phone base matches the decode results: 32 read-optimised 3 us dies, P2, INT4 weights in
DRAM, Zipf 1 routing, the checked DRAM bandwidth and UFS 4.1 vector link, and a datapath 4
positions wide (the width decode's speculative passes of 4 already assume). The expert cache is
off: a prefill chunk uses nearly every expert of a layer, and the 8 GB cache holds about 5 of
385 per layer.
"""

from __future__ import annotations

import math
import os
import pickle
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .explore import (DensePass, Levers, _check_k2, configure, dense_plan, ffn_plan, mla_passes,
                      moe_plan)
from .flash import simulate_layer
from .layout import LayerPlan, popularity
from .llm_nand import END_LABEL, ENDS, per_bit
from .mainchip import Part, lm_head
from .models import ACT_BYTES
from .phone_package import DRAM_PJ_PER_BIT, PHONE_DRAM_GBPS, PHONE_IO_GBPS, hold_pages
from .state_read import periphery_die_w
from .phone_target import PRESET
from .placeholders import UNCALIBRATED
from .token import flash_params, rng_streams

# K2's MLA (config.json; the same numbers as ``models.k2_shape`` and ``explore.mla_passes``).
K2_MLA = {"hidden": 7168, "heads": 64, "q_rank": 1536, "kv_rank": 512, "nope": 128, "rope": 64,
          "v_dim": 128}

PROMPTS = (256, 1024, 4096, 8192)  # tokens; 8192 is the context decode assumes
CHUNKS = (64, 256, 1024, 4096)
LEVER_CHUNK = 1024
UFS5_GBPS = 10.8  # UFS 5.0 specification's data rate (not yet in phones; phone_package NOT_FOUND)
WIDE_LINK_GBPS = 32.0  # placeholder: a link to the SoC four times UFS 4.1's, no part cited

# Energy per MAC (bonded datapath) and per main-chip operation: compute_energy (FIGFLEX/FIGNA 15 nm,
# KVNAND 20 nm, Horowitz 45 nm; Samsung 4 nm NPU for the main chip).
from .compute_energy import MAC_PJ, MAIN_OP_PJ  # noqa: E402

PREFILL_PLACEHOLDERS: dict[str, str] = {
    "chunk": "Chunk sizes are swept; holding a chunk's vectors on each die (x and h, "
             "``buffer_MB_per_die``) needs on-die SRAM that no part is cited for.",
    "width": "The datapath computes `width` positions of a sensed page in t_mac (4, as decode's "
             "speculative passes already assume; 16 and 64 swept). Area and power of the wider "
             "datapath are not modelled beyond MAC energy.",
    "mha": "MLA prefilled in multi-head form: kv_b (8.4M weights a layer, INT4) read from DRAM "
           "once per chunk and every earlier key decompressed again per chunk.",
    "mac_pj": "0.31 / 1.09 / 1.5 pJ per MAC in the datapath (FIGNA FP16 x INT4 at 15 nm, KVNAND "
              "bonded-CMOS logic at 20 nm, Horowitz 45 nm FP16), 0.235 / 0.235 / 0.47 pJ per "
              "main-chip operation (Samsung 4 nm phone NPU, 4.26 TFLOPS/W FP16 measured; pess "
              "doubled, a guess); no measurement of this design.",
    "overlap": "T_overlap assumes main chip, planes and vector link overlap perfectly across "
               "sub-chunks; the simulator itself runs them one after another within a layer.",
    "power_burst": "Sustained power is applied to the whole prefill; a phone can draw more for a "
                   "few seconds, so short prompts may beat the power-limited time.",
    "periphery": "Periphery power drawn for the whole flash part of each chunk (state_read's main "
                 "rule); a prefill keeps every die reading, so 32 dies x ~0.18 W stay on.",
    "embed": "Prompt embedding rows read over the vector link after one embedding read latency.",
    "main_chip_TOPS": "The phone preset's 40 TOPS for every main-chip operation, BF16 attention "
                      "included (the preset's own placeholder, main_chip_ops).",
}

READS = {
    "fixed": {},
    # HBFound state-dependent read timing, experts placed by id (every expert opens a block),
    # with the datapath sized to the fast read, as state_read's "id_dp".
    "state_dp": {"read_timing": "state", "state_layout": "id", "t_mac_us": 0.5 * (0.35 + 0.31)},
}


@dataclass(frozen=True)
class PrefillCase:
    chunk: int = LEVER_CHUNK
    width: int = 4
    p2: bool = True
    attn: str = "mha"  # "mha" or "absorbed"
    read: str = "fixed"  # key of READS
    io_GBps: float = PHONE_IO_GBPS
    zipf: float = 1.0
    n_dies: int = 32

    def lever(self) -> str:
        base = PrefillCase(chunk=self.chunk)
        parts = []
        if self.width != base.width:
            parts.append(f"数据通路 {self.width} 宽")
        if self.read != base.read:
            parts.append("按状态计时 + 数据通路配快读")
        if self.io_GBps != base.io_GBps:
            parts.append(f"向量链路 {self.io_GBps:g} GB/s")
        if self.p2 != base.p2:
            parts.append("P2" if self.p2 else "P1（注意力投影在主芯片）")
        if self.attn != base.attn:
            parts.append("吸收式注意力" if self.attn == "absorbed" else "多头形式注意力")
        if self.zipf != base.zipf:
            parts.append(f"Zipf {self.zipf:g}" if self.zipf else "均匀路由")
        if self.n_dies != base.n_dies:
            parts.append(f"{self.n_dies} 颗 die")
        return " + ".join(parts) or "基准"


def config(case: PrefillCase):
    routing = "zipf" if case.zipf else "uniform"
    lev = Levers(tR_us=3.0, die_point="ro", dram_int4=True, p2=case.p2, routing=routing,
                 zipf_s=case.zipf, n_dies=case.n_dies, io_GBps=case.io_GBps)
    cfg = configure(PRESET, lev, "k2").with_(dram_GBps=PHONE_DRAM_GBPS, **READS[case.read])
    _check_k2(cfg)
    return cfg


def attn_passes(attn: str) -> list[DensePass]:
    """P2's dense passes per layer: the absorbed form keeps decode's five; the multi-head form
    drops attn-uk and attn-uv (kv_b runs on the main chip instead)."""
    ps = mla_passes()
    if attn == "mha":
        ps = [p for p in ps if p.name not in ("attn-uk", "attn-uv")]
    elif attn != "absorbed":
        raise ValueError(f"attn {attn!r}")
    return ps


def kv_b_params() -> int:
    d = K2_MLA
    return d["kv_rank"] * d["heads"] * (d["nope"] + d["v_dim"])


def pairs(o: int, n: int) -> float:
    """Query-key pairs of a chunk of n positions at offset o, causal."""
    return n * o + n * (n + 1) / 2


# -- main chip -------------------------------------------------------------------------------

def layer_parts(cfg, case: PrefillCase, layer: int, o: int, n: int) -> list[Part]:
    """What the main chip reads and computes in one layer for a chunk of n positions at o."""
    s = cfg.shape
    d = K2_MLA
    a = s.attn[layer]
    bpp = cfg.dram_format_bytes
    kvb = kv_b_params()
    kv = a.kv_bytes_per_ctx * (o + n)  # earlier chunks' KV read, this chunk's written
    if case.attn == "mha":
        core_ops = (2 * kvb * (o + n)
                    + pairs(o, n) * 2 * d["heads"] * (d["nope"] + d["rope"] + d["v_dim"]))
        core_w = kvb  # read from DRAM by the main chip in both placements
        proj = a.params - kvb
    else:
        core_ops = pairs(o, n) * a.ops_per_ctx
        core_w = 0
        proj = a.params
    if case.p2:
        parts = [Part("attn-core", core_w * bpp + kv, core_ops)]
    else:
        parts = [Part("attention", (proj + core_w) * bpp + kv, 2 * proj * n + core_ops)]
    if layer < s.n_dense:
        if not case.p2:
            parts.append(Part("dense-ffn", s.dense_ffn_params * bpp, 2 * s.dense_ffn_params * n))
    else:
        parts.append(Part("router", s.router_params * bpp, 2 * s.router_params * n))
    return parts


def main_chunk(cfg, case: PrefillCase, o: int, n: int) -> dict:
    bw, peak = cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12
    t = cfg.embed_read_us * 1e-6 + n * cfg.shape.hidden * ACT_BYTES / (cfg.io_GBps * 1e9)
    dram = ops = 0.0
    for i in range(cfg.shape.n_layers):
        for p in layer_parts(cfg, case, i, o, n):
            t += p.time(bw, peak)
            dram += p.dram_bytes
            ops += p.ops
    return {"main_s": t, "dram_bytes": dram, "main_ops": ops}


# -- flash -----------------------------------------------------------------------------------

def plane_macs_per_token(cfg, case: PrefillCase) -> float:
    """Weights each position multiplies in the bonded datapaths (MoE layers, plus P2's passes)."""
    s = cfg.shape
    macs = s.n_moe * (s.top_k * s.expert_params + s.shared_params)
    if case.p2:
        macs += s.n_layers * sum(p.params for p in attn_passes(case.attn))
        macs += s.n_dense * s.dense_ffn_params
    return float(macs)


def _mac_page_s(plan: LayerPlan, t_mac: float) -> float:
    """Datapath time summed over all pages of a plan (each page's t_mac times its scale)."""
    tot = plan.pages_a.sum(axis=1) + plan.pages_b.sum(axis=1)
    if plan.mac_scale is None:
        return float(tot.sum()) * t_mac
    return float(sum(int(c) * sc for c, sc in zip(tot, plan.mac_scale))) * t_mac


def _io_bytes(plan: LayerPlan) -> float:
    return plan.x_bytes + sum(plan.slice_a) + plan.h_bytes + sum(plan.slice_b)


def flash_chunk(case: PrefillCase, n: int, moe_layers: int = 2, seed: int = 1) -> dict:
    """The flash side of one chunk of n positions, summed over all layers. MoE layers are
    simulated ``moe_layers`` at a time and scaled; P2's passes are the same in every layer, so
    one layer of them is simulated and scaled."""
    cfg = config(case).with_(seed=seed)
    s = cfg.shape
    fp = flash_params(cfg)
    rt, re_, rf, rr = rng_streams(cfg.seed)
    pop = popularity(s.n_experts, cfg.routing, cfg.zipf_s)
    w = case.width
    mult = math.ceil(n / w)
    bits = s.routed_format.bits
    t_mac = fp.t_mac
    acc = {"flash_s": 0.0, "io_s": 0.0, "plane_s": 0.0, "link_bytes": 0.0, "pages": 0.0,
           "sense_s": 0.0, "mac_s": 0.0, "opens": 0.0, "reads": 0.0}

    def add(plan: LayerPlan, dense: bool, scale: float) -> None:
        lr = simulate_layer(plan, fp, 0.0, rt, re_, rf)
        if dense:  # outputs gathered after phase A; the empty h transfer is not counted
            fl = lr.t_a - lr.t_x
            io = (lr.t_x - lr.t_main) + (lr.t_h - fp.io_lat - lr.t_a)
            busy = fl
        else:
            fl, io = lr.flash, lr.io
            busy = fl - (lr.t_h - lr.t_a)  # the h round trip leaves the planes waiting
        acc["flash_s"] += fl * scale
        acc["io_s"] += io * scale
        acc["plane_s"] += busy * scale
        acc["link_bytes"] += _io_bytes(plan) * scale
        acc["pages"] += lr.pages * scale
        acc["sense_s"] += lr.sense_s * scale
        acc["mac_s"] += _mac_page_s(plan, t_mac) * scale
        acc["opens"] += lr.opens * scale
        acc["reads"] += (lr.opens + lr.same_blk + lr.same_wl) * scale

    if case.p2:
        for p in attn_passes(case.attn):
            add(dense_plan(cfg, p, bits, n, mult), True, float(s.n_layers))
        for _ in range(s.n_dense):
            add(ffn_plan(cfg, bits, n, mult), False, 1.0)
    union = []
    for _ in range(moe_layers):
        plan = moe_plan(cfg, rr, pop, n, w)
        union.append(len(plan.experts) - 1)
        add(plan, False, s.n_moe / moe_layers)
    acc["union_experts"] = sum(union) / len(union)
    acc["tokens_per_expert"] = n * s.top_k / acc["union_experts"]
    acc["mac_busy_s"] = acc["mac_s"] / cfg.n_planes
    acc["sense_busy_s"] = acc["sense_s"] / cfg.n_planes
    acc["n"] = n
    return acc


def lm_head_first_token(cfg, case: PrefillCase) -> dict:
    """The LM head for the last position: on the main chip under P1, one dense pass under P2."""
    if not case.p2:
        p = lm_head(cfg)
        return {"time_s": p.time(cfg.dram_GBps * 1e9, cfg.main_chip_TOPS * 1e12),
                "dram_bytes": p.dram_bytes, "main_ops": p.ops, "pages": 0.0, "macs": 0.0}
    s = cfg.shape
    fp = flash_params(cfg)
    rt, re_, rf, _ = rng_streams(cfg.seed)
    head = DensePass("lm-head", ((s.vocab, s.hidden),), s.hidden, s.vocab)
    lr = simulate_layer(dense_plan(cfg, head, s.routed_format.bits, 1, 1), fp, 0.0, rt, re_, rf)
    t = (lr.t_a - lr.t_x) + (lr.t_x - lr.t_main) + (lr.t_h - fp.io_lat - lr.t_a)
    return {"time_s": t, "dram_bytes": 0.0, "main_ops": 0.0, "pages": float(lr.pages),
            "macs": float(head.params)}


# -- one prompt ------------------------------------------------------------------------------

def chunk_sizes(prompt: int, chunk: int) -> list[int]:
    full, rest = divmod(prompt, chunk)
    return [chunk] * full + ([rest] if rest else [])


def needed(case: PrefillCase, prompts) -> set[int]:
    return {n for p in prompts for n in chunk_sizes(p, case.chunk)}


def buffer_bytes_per_die(cfg, n: int) -> float:
    """Vectors each die holds for a chunk under layout L1 (every die holds rows of every
    active expert): x of every position, and h of every position's experts."""
    sz = cfg.sizes
    return n * (sz.x_bytes + sz.h_bytes)


def flash_energy(cfg, case: PrefillCase, fl: list[dict], end: str, sensed: float,
                 flash_s: float, t_die: float) -> dict:
    """Flash read energy, J. Array energy per bit as llm_nand; the periphery as state_read's main
    rule: a fixed draw while the die is in the flash part (``flash_s``), with the lower bound
    (only while sensing) and upper bound (all die time, ``t_die``) beside it."""
    ak, _ = ENDS[end]
    if cfg.read_timing == "state":
        reads = sum(f["reads"] for f in fl)
        opens = sum(f["opens"] for f in fl)
        hold = reads / max(opens, 1e-9)
        t_eff = sum(f["sense_s"] for f in fl) / max(sum(f["pages"] for f in fl), 1e-9) * 1e6
    else:
        hold, t_eff = hold_pages(cfg, case.n_dies), cfg.tR_us
    e = per_bit(ak, cfg.planes, cfg.page_bytes, t_eff, hold)
    p_die = periphery_die_w(cfg.planes, cfg.page_bytes, cfg.tR_us)
    arr = 8e-12 * sensed * (e["total"] - e["periphery"])
    return {"array": arr, "sense": 8e-12 * sensed * e["periphery"],
            "flash": case.n_dies * p_die * flash_s, "die": case.n_dies * p_die * t_die}


def evaluate(case: PrefillCase, prompt: int, flash_by_n: dict[int, dict],
             head: dict | None = None) -> dict:
    cfg = config(case)
    head = head or lm_head_first_token(cfg, case)
    sizes = chunk_sizes(prompt, case.chunk)
    o = 0
    t_serial = t_overlap = 0.0
    main_s = flash_s = io_s = plane_s = link_s = mac_busy = sense_busy = 0.0
    dram = ops = pages = 0.0
    fl = []
    for n in sizes:
        m = main_chunk(cfg, case, o, n)
        f = flash_by_n[n]
        fl.append(f)
        lk = f["link_bytes"] / (cfg.io_GBps * 1e9)
        t_serial += m["main_s"] + f["flash_s"] + f["io_s"]
        t_overlap += max(m["main_s"], f["plane_s"], lk)
        main_s += m["main_s"]
        flash_s += f["flash_s"]
        io_s += f["io_s"]
        plane_s += f["plane_s"]
        link_s += lk
        mac_busy += f["mac_busy_s"]
        sense_busy += f["sense_busy_s"]
        dram += m["dram_bytes"]
        ops += m["main_ops"]
        pages += f["pages"]
        o += n
    t_serial += head["time_s"]
    t_overlap += head["time_s"]
    dram += head["dram_bytes"]
    ops += head["main_ops"]
    pages += head["pages"]
    sensed = pages * cfg.page_bytes
    macs = prompt * plane_macs_per_token(cfg, case) + head["macs"]
    row = {**asdict(case), "lever": case.lever(), "prompt": prompt, "chunks": len(sizes),
           "dies": cfg.dies, "planes": cfg.n_planes, "tR_us": cfg.tR_us,
           "t_mac_us": fp_t_mac_us(cfg), "dram_GBps": cfg.dram_GBps, "main_chip_TOPS": cfg.main_chip_TOPS,
           "union_experts": sum(f["union_experts"] for f in fl) / len(fl),
           "tokens_per_expert": sum(f["tokens_per_expert"] for f in fl) / len(fl),
           "T_serial_s": t_serial, "T_overlap_s": t_overlap,
           "main_s": main_s, "flash_s": flash_s, "io_s": io_s, "plane_busy_s": plane_s,
           "link_busy_s": link_s, "mac_busy_s": mac_busy, "sense_busy_s": sense_busy,
           "lm_head_s": head["time_s"],
           "sensed_GB": sensed / 1e9, "dram_GB": dram / 1e9, "plane_TMAC": macs / 1e12,
           "main_Tops": ops / 1e12,
           "buffer_MB_per_die": buffer_bytes_per_die(cfg, max(sizes)) / 1e6,
           "status": UNCALIBRATED}
    for end, (_, pw) in ENDS.items():
        fe = flash_energy(cfg, case, fl, end, sensed, flash_s, t_serial)
        e_dram = 8e-12 * dram * DRAM_PJ_PER_BIT
        e_mac = 1e-12 * (macs * MAC_PJ[end] + ops * MAIN_OP_PJ[end])
        e_read = fe["array"] + fe["flash"] + e_dram
        row[f"flash_pj_{end}"] = (fe["array"] + fe["flash"]) / (8e-12 * sensed)
        row[f"E_read_J_{end}"] = e_read
        row[f"E_periph_J_{end}"] = fe["flash"]
        row[f"E_array_J_{end}"] = fe["array"]
        row[f"E_dram_J_{end}"] = e_dram
        row[f"E_compute_J_{end}"] = e_mac
        row[f"T_{end}_s"] = max(t_serial, (e_read + e_mac) / pw)
        row[f"T_{end}_overlap_s"] = max(t_overlap, (e_read + e_mac) / pw)
        for rule in ("sense", "die"):
            e = fe["array"] + fe[rule] + e_dram + e_mac
            row[f"T_{end}_{rule}_s"] = max(t_serial, e / pw)
    row["bottleneck"] = bottleneck(row)
    row["time_bottleneck"] = time_bottleneck(row)
    return row


def fp_t_mac_us(cfg) -> float:
    return cfg.t_mac_us if cfg.t_mac_us > 0 else cfg.beta_p * cfg.tR_us


def time_bottleneck(row: dict) -> str:
    """The largest of the resource times in the overlapped picture, power left out."""
    plane = "plane 乘加" if row["mac_busy_s"] >= row["sense_busy_s"] else "plane 感测"
    cand = {"主芯片": row["main_s"], plane: row["plane_busy_s"], "向量 I/O": row["link_busy_s"]}
    return max(cand, key=cand.get)


def bottleneck(row: dict) -> str:
    """The time bottleneck, or power at the middle end when the energy over 3.5 W is longer."""
    e = row["E_read_J_mid"] + row["E_compute_J_mid"]
    if e / ENDS["mid"][1] > max(row["main_s"], row["plane_busy_s"], row["link_busy_s"]):
        return "功耗（中间档）"
    return time_bottleneck(row)


# -- the sweep -------------------------------------------------------------------------------

def lever_cases(chunk: int = LEVER_CHUNK) -> list[PrefillCase]:
    b = PrefillCase(chunk=chunk)
    return [replace(b, width=16), replace(b, width=64), replace(b, read="state_dp"),
            replace(b, io_GBps=UFS5_GBPS), replace(b, io_GBps=WIDE_LINK_GBPS),
            replace(b, p2=False), replace(b, attn="absorbed"), replace(b, zipf=0.0),
            replace(b, width=16, read="state_dp", io_GBps=UFS5_GBPS),
            replace(b, width=16, read="state_dp", io_GBps=UFS5_GBPS, p2=False)]


def plan_runs(reduced: bool = False) -> list[tuple[PrefillCase, tuple[int, ...]]]:
    if reduced:
        return [(PrefillCase(chunk=c), (256,)) for c in (64, 256)]
    runs = [(PrefillCase(chunk=c), tuple(p for p in PROMPTS)) for c in CHUNKS]
    runs += [(c, PROMPTS) for c in lever_cases()]
    return runs


def _flash_job(args) -> tuple:
    case, n, moe_layers = args
    return case, n, flash_chunk(case, n, moe_layers)


def run(reduced: bool = False, moe_layers: int = 2, workers: int | None = None,
        cache: str | Path | None = None) -> list[dict]:
    runs = plan_runs(reduced)
    # the flash side of a chunk does not depend on the chunk size it was cut with
    jobs = sorted({(replace(c, chunk=0), n, moe_layers) for c, ps in runs for n in needed(c, ps)},
                  key=lambda j: -j[1])  # biggest chunks first
    # an optional pickle of finished flash jobs, so a change to the main chip or the energy model
    # re-evaluates without simulating again (not kept in the repository)
    done = pickle.loads(Path(cache).read_bytes()) if cache and Path(cache).exists() else {}
    todo = [j for j in jobs if j not in done]
    workers = workers or max(1, os.cpu_count() or 2)
    if workers == 1:
        res = [_flash_job(j) for j in todo]
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(_flash_job, todo, chunksize=1))
    for c, n, f in res:
        done[(c, n, moe_layers)] = f
    if cache:
        Path(cache).write_bytes(pickle.dumps(done))
    flash = {(c, n): done[(c, n, moe_layers)] for c, n, _ in jobs}
    rows, heads = [], {}
    for case, ps in runs:
        key = (case.p2, case.read, case.io_GBps, case.n_dies)
        if key not in heads:
            heads[key] = lm_head_first_token(config(case), case)
        fb = {n: flash[(replace(case, chunk=0), n)] for n in needed(case, ps)}
        for p in ps:
            if p < 1:
                continue
            rows.append(evaluate(case, p, fb, heads[key]))
    return rows


# -- report ----------------------------------------------------------------------------------

def _s(v: float) -> str:
    return f"{v:.2f}" if v < 10 else f"{v:.1f}"


def report(rows: list[dict]) -> str:
    L = ["# prefill 和首 token 延迟（TTFT）（探索性，未校准）", "",
         "由 `python -m hbf_sim prefill` 生成，说明见 `docs/prefill.md`。不按 plan 第 4 节评判。"
         "手机档：32 颗读优化 die（tR 3 µs）、标准 1T K2、P2、Zipf 1 路由、DRAM 84.8 GB/s、"
         "向量链路 4.64 GB/s（UFS 4.1）、主芯片 40 TOPS，数据通路 4 宽（每页 1.5 µs 算 4 个位置）。", "",
         "列的意思：串行 = 每层主芯片、向量 I/O、闪存一段接一段（和解码同样算法）；重叠下限 = 三样完全重叠时"
         "最长的那样；中间档 = 串行时间和（读能耗 + 计算能耗）÷ 3.5 W 中较大的。所有行在中间档都卡在功耗上，"
         "所以瓶颈列给的是不算功耗时重叠下限里最长的一项。外围（periphery）按 `state-read` 的主规则耗电"
         "（die 读闪存期间一直开），范围列是下界“只在感测时开”到上界“整个只看 die 时间都开”。", "", "新加的占位：", ""]
    L += [f"- `{k}`: {v}" for k, v in PREFILL_PLACEHOLDERS.items()]
    base = [r for r in rows if r["lever"] == "基准"]
    if base:
        L += ["", "## 基准：不同提示词长度和块大小", "",
              "| 提示词 | 块 | 块数 | 每层路由专家并集（共 384） | 每个专家几个位置 | 主芯片 s | plane 忙 s（乘加 / 感测） | "
              "向量 I/O s | 串行 s | 重叠下限 s | 中间档（含功耗）s | 能耗 J（阵列 / 外围 / DRAM / 乘加，中间） | "
              "不算功耗的瓶颈 | 每 die 缓冲 MB |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for r in sorted(base, key=lambda r: (r["prompt"], r["chunk"])):
            if r["chunk"] > r["prompt"] and r["chunks"] == 1 and r["chunk"] != min(
                    x["chunk"] for x in base if x["chunk"] >= r["prompt"]):
                continue  # a chunk bigger than the prompt repeats the smallest such row
            L.append(f"| {r['prompt']} | {r['chunk']} | {r['chunks']} | {r['union_experts']:.0f} | "
                     f"{r['tokens_per_expert']:.1f} | {_s(r['main_s'])} | {_s(r['plane_busy_s'])}"
                     f"（{_s(r['mac_busy_s'])} / {_s(r['sense_busy_s'])}） | {_s(r['link_busy_s'])} | "
                     f"{_s(r['T_serial_s'])} | {_s(r['T_overlap_s'])} | {_s(r['T_mid_s'])} | "
                     f"{_s(r['E_array_J_mid'])} / {_s(r['E_periph_J_mid'])} / {_s(r['E_dram_J_mid'])} / "
                     f"{_s(r['E_compute_J_mid'])} | {r['time_bottleneck']} | "
                     f"{r['buffer_MB_per_die']:.0f} |")
    lev = [r for r in rows if r["lever"] != "基准" or r["chunk"] == LEVER_CHUNK]
    if any(r["lever"] != "基准" for r in lev):
        L += ["", f"## 各项手段（块 {LEVER_CHUNK}）", "",
              "| 手段 | 提示词 | 主芯片 s | plane 忙 s | 向量 I/O s | 串行 s | 重叠下限 s | "
              "TTFT s（乐观 / 中间 / 悲观，含功耗） | 中间档外围范围 s | 不算功耗的瓶颈 |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        order = list(dict.fromkeys(r["lever"] for r in lev))
        for r in sorted(lev, key=lambda r: (order.index(r["lever"]), r["prompt"])):
            ends = " / ".join(_s(r[f"T_{e}_s"]) for e in ENDS)
            L.append(f"| {r['lever']} | {r['prompt']} | {_s(r['main_s'])} | {_s(r['plane_busy_s'])} | "
                     f"{_s(r['link_busy_s'])} | {_s(r['T_serial_s'])} | {_s(r['T_overlap_s'])} | "
                     f"{ends} | {_s(r['T_mid_sense_s'])} – {_s(r['T_mid_die_s'])} | "
                     f"{r['time_bottleneck']} |")
    arr = {"low": "低", "mid": "中间", "high": "高"}
    L += ["", "三端：" + "，".join(f"{END_LABEL[e]} = 阵列{arr[a.split('_')[0]]}端（带字线优化）+ {p:g} W，"
                                    f"每次乘加 {MAC_PJ[e]:g} pJ" for e, (a, p) in ENDS.items()) + "。",
          "", f"状态：{UNCALIBRATED}。", ""]
    return "\n".join(L)


def prefill(out_dir: str | Path, reduced: bool = False, moe_layers: int = 2,
            workers: int | None = None, cache: str | Path | None = None) -> list[dict]:
    from .sweep import write_csv
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = run(reduced, moe_layers, workers, cache)
    write_csv(rows, out_dir / "prefill.csv")
    (out_dir / "prefill.md").write_text(report(rows))
    return rows
