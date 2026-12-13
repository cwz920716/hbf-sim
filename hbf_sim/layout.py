"""Which pages each plane senses in one MoE layer (plan section 2.5).

L1 stripes every expert across all planes, split by output: a plane holds whole
rows. L2 stripes it split by input: a plane holds a slice of every row, and partial
sums are added across planes. L3 keeps each routed expert whole on one die, dealt to
dies round-robin by popularity rank. The shared expert is striped over all planes in
every layout.

A plane's share of one expert in one phase starts on a page boundary and is packed
densely from there (a row may run on into the plane's next page). Each phase of an
expert therefore takes a whole number of pages on every plane it touches. The rows
are split so that every plane gets ``K`` or ``K + 1`` pages, with as few pages in
total as the rows allow, and the planes that get the extra page follow on from one
expert to the next in one continuous round-robin. Page granularity shows up as the
spread between those page counts and as the space a page cannot fill.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .models import FlashSizes


@dataclass
class LayerPlan:
    n_planes: int
    planes_per_die: int
    experts: list[int]  # expert ids in sensing order; the shared expert is -1
    pages_a: np.ndarray  # (n_active, n_planes) pages of phase A (gate and up)
    pages_b: np.ndarray  # (n_active, n_planes) pages of phase B (down)
    gather_die: bool  # partial sums or h slices sent per die (L2 with on-die sums)
    slice_a: list[float]  # bytes each gather unit sends after phase A
    slice_b: list[float]  # bytes each gather unit sends after phase B
    x_bytes: float
    h_bytes: float
    active_bytes: float  # exact active expert bytes of the layer
    # Exploration only (hbf_sim.explore, multi-token passes): a page of entry s takes
    # t_mac * mac_scale[s] in the datapath. None, the default, keeps one t_mac per page.
    mac_scale: list[float] | None = None

    @property
    def nA(self) -> list[int]:
        return self.pages_a.sum(axis=0).tolist()

    @property
    def nB(self) -> list[int]:
        return self.pages_b.sum(axis=0).tolist()

    def npre(self, prediction: bool) -> list[int]:
        """Pages a plane may sense before routing arrives: the shared expert leads phase A."""
        if prediction:
            return (self.pages_a.sum(axis=0) + self.pages_b.sum(axis=0)).tolist()
        shared = [i for i, e in enumerate(self.experts) if e < 0]
        return self.pages_a[shared].sum(axis=0).tolist()

    @property
    def eta(self) -> float:
        tot = self.pages_a.sum(axis=0) + self.pages_b.sum(axis=0)
        return float(tot.max() / tot.mean())


def popularity(n_experts: int, routing: str, s: float) -> np.ndarray | None:
    """Expert popularity by rank (expert id = rank). None means uniform."""
    if routing == "uniform" or s == 0:
        return None
    if routing != "zipf":
        raise ValueError(f"unknown routing {routing!r}")
    w = 1.0 / np.arange(1, n_experts + 1) ** s
    return w / w.sum()


def choose_experts(rng: np.random.Generator, n_experts: int, k: int,
                   pop: np.ndarray | None) -> list[int]:
    return rng.choice(n_experts, size=k, replace=False, p=pop).tolist()


@lru_cache(maxsize=None)
def page_split(n_rows: int, row_bytes: float, page: int, units: int) -> tuple[int, int]:
    """(K, r): r units get K + 1 pages and the rest K, with the fewest pages in total
    that hold n_rows whole rows when each unit packs its rows densely into its pages."""

    def fits(k: int) -> int:
        return int(k * page / row_bytes + 1e-9)

    total = int(np.ceil(n_rows * row_bytes / page - 1e-9))
    while True:
        k, r = divmod(total, units)
        if r * fits(k + 1) + (units - r) * fits(k) >= n_rows:
            return k, r
        total += 1


def _dealt_pages(n_rows: int, row_bytes: float, page: int, units: int, offset: int) -> np.ndarray:
    """Pages per unit for one phase of one expert; the r units with an extra page
    start at unit `offset`."""
    k, r = page_split(n_rows, row_bytes, page, units)
    extra = ((np.arange(units) - offset) % units) < r
    return (k + extra).astype(np.int64)


def _offset(index: int, n_rows: int, row_bytes: float, page: int, units: int) -> int:
    """Where expert number `index` starts its extra pages: right after the previous one's."""
    _, r = page_split(n_rows, row_bytes, page, units)
    return (index * r) % units


def build_plan(sizes: FlashSizes, n_dies: int, planes_per_die: int, page: int, layout: str,
               chosen: list[int], l2_on_die_sums: bool = True,
               l2_partial_bytes: int = 4) -> LayerPlan:
    m = sizes.model
    n_planes = n_dies * planes_per_die
    experts = [-1] + list(chosen)
    n_act = len(experts)
    pa = np.zeros((n_act, n_planes), dtype=np.int64)
    pb = np.zeros((n_act, n_planes), dtype=np.int64)
    ra, rb_ = sizes.expert_rows_a, sizes.expert_rows_b
    bra, brb = sizes.expert_row_bytes_a, sizes.expert_row_bytes_b
    sra, srb = sizes.shared_rows_a, sizes.shared_rows_b
    sbra, sbrb = sizes.shared_row_bytes_a, sizes.shared_row_bytes_b

    # The shared expert: striped by output over all planes in L1 and L3, by input in L2.
    if layout == "L2":
        pa[0, :] = int(np.ceil(sra * sbra / n_planes / page - 1e-9))
        pb[0, :] = int(np.ceil(srb * sbrb / n_planes / page - 1e-9))
    else:
        # it follows the routed experts in the round-robin of extra pages
        pa[0] = _dealt_pages(sra, sbra, page, n_planes,
                             _offset(m.n_experts, ra, bra, page, n_planes))
        pb[0] = _dealt_pages(srb, sbrb, page, n_planes,
                             _offset(m.n_experts, rb_, brb, page, n_planes))

    for i, e in enumerate(chosen, start=1):
        if layout == "L1":
            pa[i] = _dealt_pages(ra, bra, page, n_planes, _offset(e, ra, bra, page, n_planes))
            pb[i] = _dealt_pages(rb_, brb, page, n_planes, _offset(e, rb_, brb, page, n_planes))
        elif layout == "L2":
            pa[i, :] = int(np.ceil(ra * bra / n_planes / page - 1e-9))
            pb[i, :] = int(np.ceil(rb_ * brb / n_planes / page - 1e-9))
        elif layout == "L3":
            die, slot = e % n_dies, e // n_dies
            lo = die * planes_per_die
            hi = lo + planes_per_die
            pa[i, lo:hi] = _dealt_pages(ra, bra, page, planes_per_die,
                                        _offset(slot, ra, bra, page, planes_per_die))
            pb[i, lo:hi] = _dealt_pages(rb_, brb, page, planes_per_die,
                                        _offset(slot, rb_, brb, page, planes_per_die))
        else:
            raise ValueError(f"unknown layout {layout!r}")

    gather_die = layout == "L2" and l2_on_die_sums
    if layout == "L2":
        units = n_dies if gather_die else n_planes
        slice_a = [float(sizes.gate_up_values * l2_partial_bytes)] * units
        slice_b = [float(sizes.out_values * l2_partial_bytes)] * units
    else:
        na = pa.sum(axis=0)
        nb = pb.sum(axis=0)
        slice_a = (sizes.h_bytes * na / na.sum()).tolist()
        slice_b = (sizes.out_bytes * nb / nb.sum()).tolist()
    return LayerPlan(n_planes, planes_per_die, experts, pa, pb, gather_die, slice_a, slice_b,
                     float(sizes.x_bytes), float(sizes.h_bytes), sizes.active_bytes_per_layer)
