"""Event-driven model of the flash side during one MoE layer (plan sections 2.4 to 2.7).

Each plane senses its pages in order, one at a time, into a few latches; its datapath
computes on one sensed page at a time; a cap may limit how many planes of a die sense
at once. A shared vector I/O carries x in, h out and back, and the outputs out. Per
die, a pool of decoders takes the syndromes of codewords with errors, first come,
first served. A page with an uncorrectable codeword is sensed once more and goes to the
controller's stronger decoder, which corrects the whole page in ``t_ctrl``.

ECC variants (plan section 2.7):

- ``none``: no syndromes, no decoding.
- ``inorder``: check, then compute, with the syndrome generator in the datapath's
  stream, the same hardware compute-first has. When the stream reaches a codeword with
  errors, the arithmetic stops until the decoder has corrected it.
- ``inorder_early``: check, then compute, with a separate check engine that knows a
  page's syndromes as soon as its sensing ends. The datapath waits only if a page's
  corrections are not done when it reaches the page. This is in-order checking's best
  case, and it needs a second read path from the latches.
- ``cfirst``: compute, then correct. Syndromes come out of the same pass as the
  arithmetic. A page stays latched until its codewords are cleared (rule 3). Phase A
  results leave a plane only when its corrections have landed (rule 1), and so do the
  layer outputs (rule 4).
- ``through``: as ``cfirst``, but gate and up corrections are pushed through SiLU.
  Phase B starts on uncorrected h. Corrections that land after a plane sent its slice
  of h travel as a sparse change in h; every down-projection page of that expert that
  was computed before the change arrived is sensed and computed again (a fix-up).

Times are seconds from the start of the layer's main-chip part. The planes may sense
pages whose addresses they know (the shared expert's, or all of them with routing
prediction) while the main chip works.
"""

from __future__ import annotations

import heapq
import random
from collections import deque
from dataclasses import dataclass
from itertools import count

import numpy as np

from .ecc import CodeModel
from .layout import LayerPlan

NONE, INEARLY, CFIRST, THROUGH, INSTREAM = 0, 1, 2, 3, 4
VARIANTS = {"none": NONE, "inorder": INSTREAM, "inorder_early": INEARLY, "cfirst": CFIRST,
            "through": THROUGH}

SENSE, MAC, DEC, FBSENSE, FBEND, XARR, HGATH, HARR, DH, INSYN, INRES = range(11)


@dataclass
class FlashParams:
    tR: float
    tR_cv: float
    latches: int
    cap: int  # planes of one die that may sense at once
    t_mac: float
    io_bw: float  # bytes per second; inf for none
    io_lat: float
    variant: int
    code: CodeModel | None  # None: no bit errors
    decoders: int  # per die; 0 means unlimited
    t_dec: float
    t_ctrl: float
    prediction: bool = False
    state: "StateTiming | None" = None  # None: every page takes tR (the fixed model)


@dataclass(frozen=True)
class StateTiming:
    """Read time by the plane's retained wordline and block state (HBFound, arXiv 2612.39128).

    A plane keeps the wordline and block of its last read. The next page on the same wordline
    (another string of it) takes ``t_wl``; on another wordline of the same block, ``t_blk``;
    in another block, the die's full ``tR``. The two fast cases also pay ``t_cmd`` for the
    command (HBFound: 290 ns setup + 20 ns). Pages of one run (one expert's phase on one plane)
    sit block-local, string by string along a wordline, then the next wordline. ``layout``
    says when a new run starts in another block: "id" (experts stored by id, co-activated
    experts rarely share a block: every run opens a block), "coact" (co-activated experts of a
    layer share a block: one opening per phase, more only when a phase outgrows a block), or
    "coact_half" (half of the run boundaries open a block). Times in seconds.
    """

    t_wl: float = 0.25e-6
    t_blk: float = 0.35e-6
    t_cmd: float = 0.31e-6
    strings: int = 4  # strings per wordline (pages read with the wordline kept)
    pages_per_block: int = 256
    layout: str = "id"


def state_times(plan, fp: "FlashParams", rng: np.random.Generator) -> tuple[list[list], list[int]]:
    """Sense times per plane in the order the planes sense (phase A runs, then phase B), and
    the count of block openings, same-block and same-wordline reads."""
    st = fp.state
    n_act = len(plan.experts)
    out, counts = [], [0, 0, 0]
    u = np.random.default_rng(int(rng.integers(1 << 62)))
    for p in range(plan.n_planes):
        runs = [int(plan.pages_a[s, p]) for s in range(n_act)]
        runs_b = [int(plan.pages_b[s, p]) for s in range(n_act)]
        cls: list[int] = []
        for phase in (runs, runs_b):
            pos = None  # page index within the open block; None: no block open for this phase
            for n in phase:
                if n == 0:
                    continue
                if pos is None or st.layout == "id" or (st.layout == "coact_half" and u.random() < 0.5):
                    pos = 0
                    new = True
                else:
                    new = False
                for k in range(n):
                    if pos >= st.pages_per_block:
                        pos, new = 0, True
                    if new:
                        cls.append(0)
                        new = False
                    elif pos % st.strings:
                        cls.append(2)
                    else:
                        cls.append(1)
                    pos += 1
        c = np.asarray(cls, dtype=np.int64)
        for i in range(3):
            counts[i] += int((c == i).sum())
        base = np.where(c == 0, fp.tR, np.where(c == 1, st.t_blk, st.t_wl) + st.t_cmd)
        if fp.tR_cv > 0 and len(c):
            s2 = np.log1p(fp.tR_cv ** 2)
            base = base * rng.lognormal(-s2 / 2, np.sqrt(s2), len(c))
        out.append(base.tolist())
    return out, counts


@dataclass
class LayerResult:
    t_main: float  # main-chip part done; x leaves for the dies
    t_x: float  # x and routing at the dies
    t_a: float  # last plane done with phase A
    t_h: float  # h back at the planes
    t_b: float  # last plane done with phase B: the flash part ends
    t_end: float  # outputs back at the main chip
    pages: int  # pages sensed, fix-ups included, re-senses not
    resenses: int
    fixups: int
    decodes: int
    uncorrectable: int
    scale_cw: int
    max_pages: int
    mean_pages: float
    sense_s: float = 0.0  # summed sense time of the pages sensed (fix-ups included)
    opens: int = 0  # block openings (state timing only)
    same_blk: int = 0
    same_wl: int = 0

    @property
    def flash(self) -> float:
        return self.t_b - self.t_x

    @property
    def io(self) -> float:
        return (self.t_x - self.t_main) + (self.t_end - self.t_b)


def sample_tr(rng: np.random.Generator, tR: float, cv: float, n: int) -> np.ndarray:
    """Lognormal sensing times with mean tR and coefficient of variation cv."""
    if cv <= 0 or tR <= 0:
        return np.full(n, max(tR, 0.0))
    s2 = np.log1p(cv * cv)
    return rng.lognormal(np.log(tR) - s2 / 2, np.sqrt(s2), n)


def _split(arr: np.ndarray, sizes: list[int]) -> list[list]:
    out, o = [], 0
    for n in sizes:
        out.append(arr[o:o + n].tolist())
        o += n
    return out


def simulate_layer(plan: LayerPlan, fp: FlashParams, t_main: float,
                   rng_tr: np.random.Generator, rng_err: np.random.Generator,
                   rng_fb: np.random.Generator) -> LayerResult:
    Np, P = plan.n_planes, plan.planes_per_die
    n_dies = Np // P
    nA = plan.nA
    nB = plan.nB
    nAB = [a + b for a, b in zip(nA, nB)]
    ntot = list(nAB)
    npre = plan.npre(fp.prediction)
    total = sum(ntot)
    if fp.state is None:
        tr = _split(sample_tr(rng_tr, fp.tR, fp.tR_cv, total), ntot)
        cls_counts = [total, 0, 0]
    else:
        tr, cls_counts = state_times(plan, fp, rng_tr)

    var = fp.variant
    L, cap, t_mac = fp.latches, fp.cap, fp.t_mac
    D, t_dec, t_ctrl = fp.decoders, fp.t_dec, fp.t_ctrl
    io_bw, io_lat = fp.io_bw, fp.io_lat
    errs = var != NONE and fp.code is not None and fp.code.rber > 0
    decodes = unc = scale_cw = 0
    if errs:
        k_all, u_all, s_all = fp.code.sample(rng_err, total)
        decodes, unc, scale_cw = int(k_all.sum()), int(u_all.sum()), int(s_all.sum())
        kk = _split(k_all, ntot)
        uu = _split(u_all, ntot)
        pend = [[0] * n for n in ntot]
        resq: list[list[int]] = [[] for _ in range(Np)]
    else:
        kk = uu = pend = resq = None
    dfree = [[0.0] * D for _ in range(n_dies)] if D > 0 else None
    if var == INSTREAM and errs:
        cw = fp.code.cw_per_page
        t_cw = t_mac / cw
        rnd = random.Random(int(rng_err.integers(1 << 62)))
        stream: list = [None] * Np  # [page, positions, index, done up to, uncorrectable]

    n_act = len(plan.experts)
    # Exploration only: datapath time per page from the plan's mac_scale (phase A pages
    # in entry order, then phase B pages). None, the default, keeps t_mac for every page.
    tmac = None
    if plan.mac_scale is not None:
        if var in (INSTREAM, THROUGH):
            raise NotImplementedError("mac_scale needs the variant none, inorder_early or cfirst")
        tmac = []
        for p in range(Np):
            row: list[float] = []
            for s in range(n_act):
                row.extend([t_mac * plan.mac_scale[s]] * int(plan.pages_a[s, p]))
            for s in range(n_act):
                row.extend([t_mac * plan.mac_scale[s]] * int(plan.pages_b[s, p]))
            tmac.append(row)
    # Through-SiLU bookkeeping: the expert of each phase-A page, the phase-B page range
    # of each expert on each plane, and the corrections that arrive after h left.
    if var == THROUGH and errs:
        exA, bstart = [], []
        for p in range(Np):
            ex = []
            for s in range(n_act):
                ex.extend([s] * int(plan.pages_a[s, p]))
            exA.append(ex)
            starts, o = [], nA[p]
            for s in range(n_act):
                starts.append(o)
                o += int(plan.pages_b[s, p])
            starts.append(o)
            bstart.append(starts)
        pendA: list[set[int]] = [set() for _ in range(Np)]
        lateA: list[set[int]] = [set() for _ in range(Np)]
        late_pending = [0] * n_act
        late_seen = [False] * n_act
        late_last = [0.0] * n_act
    dh_delay = 2 * (io_lat + 64.0 / io_bw)  # sparse change in h: gathered, then broadcast

    nxt_s = [0] * Np
    nxt_m = [0] * Np
    nsensed = [0] * Np
    lfree = [L] * Np
    sbusy = [False] * Np
    mbusy = [False] * Np
    a_left = list(nA)
    b_left = list(nB)
    a_sent = [False] * Np
    out_sent = [False] * Np
    dsense = [0] * n_dies
    dwait = [deque() for _ in range(n_dies)]
    inwait = [False] * Np
    capped = cap < P

    if plan.gather_die:
        unit_of = [p // P for p in range(Np)]
        unit_left_a, unit_left_b = [P] * n_dies, [P] * n_dies
    else:
        unit_of = list(range(Np))
        unit_left_a, unit_left_b = [1] * Np, [1] * Np
    slice_a, slice_b = plan.slice_a, plan.slice_b

    st = {"x": False, "h": False, "routed": fp.prediction, "units_a": len(unit_left_a),
          "units_b": len(unit_left_b), "gath_a": 0.0, "gath_b": 0.0, "t_a": 0.0, "t_h": 0.0,
          "t_b": 0.0, "dh_out": 0, "resenses": 0, "fixups": 0, "bus": 0.0}

    heap: list = []
    cnt = count()
    push = heapq.heappush

    def xfer(t: float, nbytes: float) -> float:
        s = st["bus"] if st["bus"] > t else t
        e = s + nbytes / io_bw
        st["bus"] = e
        return e + io_lat

    def wait_cap(p: int, d: int) -> None:
        if not inwait[p]:
            dwait[d].append(p)
            inwait[p] = True

    def try_sense(p: int, t: float) -> None:
        if sbusy[p]:
            return
        d = p // P
        if errs and resq[p]:
            if dsense[d] >= cap:
                wait_cap(p, d)
                return
            i = resq[p].pop()
            sbusy[p] = True
            dsense[d] += 1
            push(heap, (t + float(sample_tr(rng_fb, fp.tR, fp.tR_cv, 1)[0]), next(cnt),
                        FBSENSE, p, i))
            return
        i = nxt_s[p]
        if i >= ntot[p] or lfree[p] == 0:
            return
        if i >= npre[p] and not st["routed"]:
            return
        if dsense[d] >= cap:
            wait_cap(p, d)
            return
        sbusy[p] = True
        lfree[p] -= 1
        nxt_s[p] = i + 1
        dsense[d] += 1
        push(heap, (t + tr[p][i], next(cnt), SENSE, p, i))

    def wake(d: int, t: float) -> None:
        w = dwait[d]
        while w and dsense[d] < cap:
            q = w.popleft()
            inwait[q] = False
            try_sense(q, t)

    def try_mac(p: int, t: float) -> None:
        if mbusy[p]:
            return
        i = nxt_m[p]
        if i >= nsensed[p]:
            return
        if i < nA[p]:
            if not st["x"]:
                return
        elif i < nAB[p]:
            if not st["h"]:
                return
        if var == INEARLY and errs and pend[p][i]:
            return
        mbusy[p] = True
        nxt_m[p] = i + 1
        if var == INSTREAM and errs and kk[p][i]:
            pos = rnd.sample(range(cw), kk[p][i])
            bad = set(pos[:uu[p][i]])
            pos.sort()
            stream[p] = [i, pos, 0, 0, bad]
            push(heap, (t + (pos[0] + 1) * t_cw, next(cnt), INSYN, p, i))
            return
        push(heap, (t + (t_mac if tmac is None else tmac[p][i]), next(cnt), MAC, p, i))

    def submit_one(p: int, t: float) -> float:
        if D <= 0:
            return t + t_dec
        fr = dfree[p // P]
        s = heapq.heappop(fr)
        e = (s if s > t else t) + t_dec
        heapq.heappush(fr, e)
        return e

    def stream_resume(p: int, t: float) -> None:
        sp = stream[p]
        sp[3] = sp[1][sp[2]] + 1  # the stream has passed this codeword
        sp[2] += 1
        if sp[2] < len(sp[1]):
            push(heap, (t + (sp[1][sp[2]] + 1 - sp[3]) * t_cw, next(cnt), INSYN, p, sp[0]))
        else:
            push(heap, (t + (cw - sp[3]) * t_cw, next(cnt), MAC, p, sp[0]))

    def stream_finish(p: int, t: float) -> None:
        """After a fallback the controller has decoded the whole re-sensed page, as in the
        other variants (one more sense per page), so the stream runs to its end."""
        sp = stream[p]
        done = sp[1][sp[2]] + 1
        push(heap, (t + (cw - done) * t_cw, next(cnt), MAC, p, sp[0]))

    def submit(p: int, i: int, t: float) -> None:
        if D <= 0:
            end = t + t_dec
        else:
            fr = dfree[p // P]
            end = t
            for _ in range(kk[p][i]):
                s = heapq.heappop(fr)
                if s < t:
                    s = t
                e = s + t_dec
                heapq.heappush(fr, e)
                if e > end:
                    end = e
        pend[p][i] = 1
        push(heap, (end, next(cnt), DEC, p, i))

    def schedule_dh(e: int, t: float) -> None:
        push(heap, (max(t, late_last[e]) + dh_delay, next(cnt), DH, e, 0))

    def a_complete(p: int, t: float) -> None:
        if a_sent[p]:
            return
        a_sent[p] = True
        if var == THROUGH and errs:
            for i in pendA[p]:
                late_pending[exA[p][i]] += 1
                late_seen[exA[p][i]] = True
            lateA[p] = pendA[p]
            pendA[p] = set()
        u = unit_of[p]
        unit_left_a[u] -= 1
        if unit_left_a[u] == 0:
            arr = xfer(t, slice_a[u])
            if arr > st["gath_a"]:
                st["gath_a"] = arr
            st["units_a"] -= 1
            if st["units_a"] == 0:
                st["t_a"] = t
                push(heap, (st["gath_a"], next(cnt), HGATH, -1, 0))
                if var == THROUGH and errs:
                    for e in range(n_act):
                        if late_seen[e]:
                            st["dh_out"] += 1
                            if late_pending[e] == 0:
                                schedule_dh(e, t)

    def b_complete(p: int, t: float) -> None:
        if out_sent[p] or st["dh_out"] > 0:
            return
        out_sent[p] = True
        if t > st["t_b"]:
            st["t_b"] = t
        u = unit_of[p]
        unit_left_b[u] -= 1
        if unit_left_b[u] == 0:
            arr = xfer(t, slice_b[u])
            if arr > st["gath_b"]:
                st["gath_b"] = arr
            st["units_b"] -= 1

    def cleared(p: int, i: int, t: float) -> None:
        pend[p][i] = 0
        if var == INEARLY:
            try_mac(p, t)
            return
        lfree[p] += 1  # rule 3: the raw page is released once its codewords are cleared
        if i < nA[p]:
            if var == CFIRST:
                a_left[p] -= 1
                if a_left[p] == 0:
                    a_complete(p, t)
            elif i in lateA[p]:
                e = exA[p][i]
                late_pending[e] -= 1
                if t > late_last[e]:
                    late_last[e] = t
                if late_pending[e] == 0 and st["units_a"] == 0:
                    schedule_dh(e, t)
            else:
                pendA[p].discard(i)
        else:
            b_left[p] -= 1
            if b_left[p] == 0 and st["h"]:
                b_complete(p, t)
        try_sense(p, t)

    for p in range(Np):
        try_sense(p, 0.0)
    t_x = xfer(t_main, plan.x_bytes)
    push(heap, (t_x, next(cnt), XARR, -1, 0))

    pop = heapq.heappop
    while heap:
        t, _, typ, p, i = pop(heap)
        if typ == SENSE:
            sbusy[p] = False
            d = p // P
            dsense[d] -= 1
            nsensed[p] += 1
            if errs and var == INEARLY and kk[p][i]:
                submit(p, i, t)
            if capped:
                wake(d, t)
            try_mac(p, t)
            try_sense(p, t)
        elif typ == MAC:
            mbusy[p] = False
            if errs and (var == CFIRST or var == THROUGH) and kk[p][i]:
                submit(p, i, t)  # the page stays latched until cleared
                if var == THROUGH and i < nA[p]:
                    pendA[p].add(i)
                    a_left[p] -= 1
                    if a_left[p] == 0:
                        a_complete(p, t)
            else:
                lfree[p] += 1
                if i < nA[p]:
                    a_left[p] -= 1
                    if a_left[p] == 0:
                        a_complete(p, t)
                else:
                    b_left[p] -= 1
                    if b_left[p] == 0:
                        b_complete(p, t)
            try_mac(p, t)
            try_sense(p, t)
        elif typ == DEC:
            if uu[p][i]:
                resq[p].append(i)
                st["resenses"] += 1
                try_sense(p, t)
            else:
                cleared(p, i, t)
        elif typ == FBSENSE:
            sbusy[p] = False
            d = p // P
            dsense[d] -= 1
            push(heap, (t + t_ctrl, next(cnt), FBEND, p, i))
            if capped:
                wake(d, t)
            try_sense(p, t)
        elif typ == FBEND:
            if var == INSTREAM:
                stream_finish(p, t)
            else:
                cleared(p, i, t)
        elif typ == XARR:
            st["x"] = True
            st["routed"] = True
            for q in range(Np):
                if a_left[q] == 0:
                    a_complete(q, t)
                try_sense(q, t)
                try_mac(q, t)
        elif typ == HGATH:
            push(heap, (xfer(t, plan.h_bytes), next(cnt), HARR, -1, 0))
        elif typ == HARR:
            st["h"] = True
            st["t_h"] = t
            for q in range(Np):
                if b_left[q] == 0:
                    b_complete(q, t)
                try_mac(q, t)
        elif typ == INSYN:
            push(heap, (submit_one(p, t), next(cnt), INRES, p, i))
        elif typ == INRES:
            sp = stream[p]
            if sp[1][sp[2]] in sp[4]:  # uncorrectable: sense again, then the controller
                resq[p].append(i)
                st["resenses"] += 1
                try_sense(p, t)
            else:
                stream_resume(p, t)
        elif typ == DH:
            e = p
            for q in range(Np):
                b0, b1 = bstart[q][e], bstart[q][e + 1]
                lim = min(b1, nxt_m[q])
                n_fix = lim - b0
                if n_fix > 0:
                    tr[q].extend(sample_tr(rng_fb, fp.tR, fp.tR_cv, n_fix).tolist())
                    kk[q].extend([0] * n_fix)
                    uu[q].extend([0] * n_fix)
                    pend[q].extend([0] * n_fix)
                    ntot[q] += n_fix
                    b_left[q] += n_fix
                    st["fixups"] += n_fix
                    try_sense(q, t)
            st["dh_out"] -= 1
            if st["dh_out"] == 0:
                for q in range(Np):
                    if b_left[q] == 0:
                        b_complete(q, t)

    if st["units_b"] != 0:
        raise RuntimeError("layer did not finish: a plane never released its output")
    tot = [a + b for a, b in zip(nA, nB)]
    return LayerResult(
        t_main=t_main, t_x=t_x, t_a=st["t_a"], t_h=st["t_h"], t_b=st["t_b"],
        t_end=st["gath_b"], pages=sum(ntot), resenses=st["resenses"], fixups=st["fixups"],
        decodes=decodes, uncorrectable=unc, scale_cw=scale_cw, max_pages=max(tot),
        mean_pages=sum(tot) / Np, sense_s=float(sum(sum(x) for x in tr)),
        opens=cls_counts[0], same_blk=cls_counts[1], same_wl=cls_counts[2])
