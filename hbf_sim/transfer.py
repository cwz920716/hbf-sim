"""Transfer baseline (plan section 2.9): the 2026-11-10 prefetch model at the edge.

The active experts of each MoE layer are read page by page from the same pSLC dies,
with at most Q reads sensing at once, then cross the device's external flash
interface. Through DRAM (the default), they are written to a DRAM buffer and read
back by the main chip; with stream-through, the main chip computes on them as they
arrive and DRAM never sees them. Prefetch with depth d lets the fetch of a layer run
ahead into one of d + 1 buffers once its routing is known; the baseline's best case
knows routing one layer ahead without error.

DRAM is one first-come, first-served server shared by the main chip's reads and the
fetched experts' writes, both in chunks of 1 MiB. A read holds its slot only while it
senses; the page then waits in the die for the interface (``transfer_slots`` in
``placeholders.NEW_ASSUMPTIONS``). With stream-through, a page crosses the interface
only once the main chip has finished the layer's attention and can consume it.
"""

from __future__ import annotations

import heapq
import math
import statistics
from dataclasses import dataclass, field
from itertools import count

import numpy as np

from .config import RunConfig
from .flash import sample_tr
from .formulas import all_in_dram, expert_parts
from .mainchip import layer_parts, lm_head

CHUNK = 1 << 20

ATT_START, RDONE, PART_DONE, WRITE, LANDED, IFACE_FREE, COMP_DONE = range(7)


@dataclass
class TransferResult:
    cfg: RunConfig
    tokens: int
    token_times: list[float] = field(default_factory=list)
    q_slots: int = 0

    @property
    def mean_token(self) -> float:
        return statistics.fmean(self.token_times)

    def row(self) -> dict:
        cfg = self.cfg
        row = cfg.as_row()
        row.update({
            "tokens": self.tokens,
            "xfer_T_token_s": self.mean_token,
            "xfer_tokens_per_s": 1.0 / self.mean_token,
            "xfer_p99_s": float(np.percentile(self.token_times, 99))
            if len(self.token_times) > 1 else math.nan,
            "xfer_iface_GBps_used": cfg.iface_GBps,
            "xfer_Q": self.q_slots,
            "all_in_dram_s": all_in_dram(cfg),
        })
        return row


def q_slots(cfg: RunConfig) -> int:
    B = cfg.iface_GBps * 1e9
    base = math.ceil(B * cfg.tR / cfg.page_bytes - 1e-9) if cfg.tR > 0 else 1
    return max(1, int(round(cfg.xfer_q_scale * max(base, 1))))


def run_transfer(cfg: RunConfig, tokens: int = 1) -> TransferResult:
    m = cfg.shape
    bw = cfg.dram_GBps * 1e9
    peak = cfg.main_chip_TOPS * 1e12
    B = cfg.iface_GBps * 1e9
    page = cfg.page_bytes
    tau = page / B
    Q = q_slots(cfg)
    rng = np.random.default_rng(np.random.SeedSequence(cfg.seed).spawn(5)[4])
    eb, eops = expert_parts(cfg)
    n_pages = math.ceil(eb / page - 1e-9)
    ppc = max(1, CHUNK // page)
    stream = cfg.xfer_stream_through
    d = cfg.xfer_prefetch
    ahead = cfg.xfer_routing_ahead
    nL = m.n_layers
    is_moe = [i >= m.n_dense for i in range(nL)]
    # Each layer's main part: its own reads and operations (attention, router, dense FFN)
    main_bytes = [sum(p.dram_bytes for p in layer_parts(cfg, i)) for i in range(nL)]
    main_ops = [sum(p.ops for p in layer_parts(cfg, i)) for i in range(nL)]
    head = lm_head(cfg)
    res = TransferResult(cfg, tokens, q_slots=Q)

    for _ in range(tokens):
        heap: list = []
        cnt = count()
        st = {"dram": 0.0, "iface": 0.0, "fetch_busy": False, "nf": m.n_dense, "end": None}
        att_start = [None] * nL
        att_end = [None] * nL
        comp_end = [None] * nL
        landed = [False] * nL
        waiting = [False] * nL  # main chip waits for the fetch to land
        sensed = [None] * nL  # stream-through: sense ends waiting for the consumer

        def dram(t: float, nbytes: float) -> float:
            s = st["dram"] if st["dram"] > t else t
            st["dram"] = s + nbytes / bw
            return st["dram"]

        def push(t, typ, layer, arg=0):
            heapq.heappush(heap, (t, next(cnt), typ, layer, arg))

        def start_reads(t, layer, part, nbytes, ops):
            # part: 0 main part, 1 expert compute, 2 LM head; arg packs remaining bytes
            st[("rem", layer, part)] = nbytes
            st[("t0", layer, part)] = t
            st[("ops", layer, part)] = ops
            first = min(CHUNK, nbytes)
            st[("rem", layer, part)] -= first
            push(dram(t, first), RDONE, layer, part)

        def sense_ends(t0: float) -> np.ndarray:
            trs = sample_tr(rng, cfg.tR, cfg.tR_cv, n_pages)
            if Q >= n_pages:
                ends = t0 + trs
            else:
                slots = [t0] * Q
                out = []
                hp, hpush = heapq.heappop, heapq.heappush
                for tr_i in trs.tolist():
                    e = hp(slots) + tr_i
                    out.append(e)
                    hpush(slots, e)
                ends = np.array(out)
            ends.sort()
            return ends

        def transfers(ends: np.ndarray, free: float) -> np.ndarray:
            j = np.arange(len(ends))
            return np.maximum.accumulate(np.maximum(ends - j * tau, free)) + (j + 1) * tau

        def routing_known(layer: int) -> float | None:
            if ahead >= 1 and layer - 1 >= 0:
                return att_start[layer - 1]
            return att_end[layer]

        def try_fetch(t: float) -> None:
            if st["fetch_busy"]:
                return
            nf = st["nf"]
            if nf >= nL:
                return
            if d == 0:
                ready = att_end[nf]  # on demand: after the layer's attention
            else:
                ready = routing_known(nf)
                if ready is not None and not stream:
                    prev = nf - d - 1  # d + 1 buffers
                    if prev >= m.n_dense:
                        if comp_end[prev] is None:
                            return
                        ready = max(ready, comp_end[prev])
            if ready is None or ready > t:
                return
            st["fetch_busy"] = True
            st["nf"] = nf + 1
            t0 = max(t, st["iface"])
            ends = sense_ends(t0)
            if stream:
                sensed[nf] = ends
                if att_end[nf] is not None:
                    stream_layer(nf, t)
                return
            x = transfers(ends, st["iface"])
            st["iface"] = float(x[-1])
            push(float(x[-1]), IFACE_FREE, nf)
            n_chunks = math.ceil(n_pages / ppc)
            for c in range(n_chunks):
                last = min((c + 1) * ppc, n_pages) - 1
                pages = last + 1 - c * ppc
                push(float(x[last]), WRITE, nf, (pages * page, c == n_chunks - 1))

        def stream_layer(layer: int, t: float) -> None:
            ends = sensed[layer]
            sensed[layer] = None
            x = transfers(ends, max(st["iface"], att_end[layer]))
            st["iface"] = float(x[-1])
            push(float(x[-1]), IFACE_FREE, layer)
            push(max(float(x[-1]), att_end[layer] + eops / peak), COMP_DONE, layer)

        def start_layer(layer: int, t: float) -> None:
            att_start[layer] = t
            start_reads(t, layer, 0, main_bytes[layer], main_ops[layer])
            try_fetch(t)

        t_start = cfg.embed_read_us * 1e-6
        push(t_start, ATT_START, 0)
        while heap:
            t, _, typ, layer, arg = heapq.heappop(heap)
            if typ == ATT_START:
                start_layer(layer, t)
            elif typ == RDONE:
                part = arg
                key = ("rem", layer, part)
                if st[key] > 0:
                    nxt = min(CHUNK, st[key])
                    st[key] -= nxt
                    push(dram(t, nxt), RDONE, layer, part)
                else:
                    done = max(t, st[("t0", layer, part)] + st[("ops", layer, part)] / peak)
                    push(done, PART_DONE, layer, part)
            elif typ == PART_DONE:
                part = arg
                if part == 2:
                    st["end"] = t
                elif part == 1:
                    push(t, COMP_DONE, layer)
                else:  # the main part (attention) is done
                    att_end[layer] = t
                    if not is_moe[layer]:
                        push(t, COMP_DONE, layer)
                    elif stream:
                        if sensed[layer] is not None:
                            stream_layer(layer, t)
                        else:
                            try_fetch(t)
                    elif landed[layer]:
                        start_reads(t, layer, 1, eb, eops)
                    else:
                        waiting[layer] = True
                        try_fetch(t)
            elif typ == WRITE:
                nbytes, last = arg
                done = dram(t, nbytes)
                if last:
                    push(done, LANDED, layer)
            elif typ == LANDED:
                landed[layer] = True
                if waiting[layer]:
                    waiting[layer] = False
                    start_reads(t, layer, 1, eb, eops)
            elif typ == IFACE_FREE:
                st["fetch_busy"] = False
                try_fetch(t)
            elif typ == COMP_DONE:
                comp_end[layer] = t
                if layer + 1 < nL:
                    push(t, ATT_START, layer + 1)
                else:
                    start_reads(t, nL, 2, head.dram_bytes, head.ops)
                try_fetch(t)
        res.token_times.append(st["end"])
    return res
