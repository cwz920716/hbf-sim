"""Bit errors and the hard-decision BCH-class code (plan sections 2.7 and 2.8).

Errors are independent bit flips at the raw bit error rate, in data and parity alike.
The timing model tracks each error to its page and codeword; the numerical check
(``numerics.py``) tracks them to the weight and bit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

CLUSTER_FRACTION = 0.1  # clustered variant: 10x the RBER on 10% of pages
CLUSTER_FACTOR = 10.0


def bch_m(data_bits: int, t: int) -> int:
    """Smallest m with data_bits + m*t <= 2^m - 1 (a BCH code over GF(2^m))."""
    m = 3
    while data_bits + m * t > (1 << m) - 1:
        m += 1
    return m


def tail_above(n: int, p: float, t: int) -> float:
    """P(X > t) for X ~ Binomial(n, p), summed term by term from t + 1."""
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    lp, lq = math.log(p), math.log1p(-p)
    base = math.lgamma(n + 1)
    total = 0.0
    for j in range(t + 1, n + 1):
        term = math.exp(base - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * lp + (n - j) * lq)
        total += term
        if term < total * 1e-17 and j > n * p:
            break
    return min(total, 1.0)


@dataclass(frozen=True)
class CodeModel:
    codeword_bytes: int
    t: int
    page_bytes: int
    rber: float
    clustered: bool = False
    scale_fraction: float = 0.0  # share of stored bits that are scales

    @property
    def data_bits(self) -> int:
        return self.codeword_bytes * 8

    @property
    def m(self) -> int:
        return bch_m(self.data_bits, self.t)

    @property
    def n_bits(self) -> int:
        """Codeword length: data plus parity, both exposed to bit errors."""
        return self.data_bits + self.m * self.t

    @property
    def cw_per_page(self) -> int:
        return max(1, self.page_bytes // self.codeword_bytes)

    def p_err(self, rber: float | None = None) -> float:
        r = self.rber if rber is None else rber
        return -math.expm1(self.n_bits * math.log1p(-r)) if r > 0 else 0.0

    def p_unc(self, rber: float | None = None) -> float:
        r = self.rber if rber is None else rber
        return tail_above(self.n_bits, r, self.t)

    def classes(self) -> list[tuple[float, float, float]]:
        """(share of pages, P(codeword has an error), P(uncorrectable | error))."""
        out = []
        groups = [(1.0, self.rber)]
        if self.clustered:
            groups = [(1 - CLUSTER_FRACTION, self.rber),
                      (CLUSTER_FRACTION, min(self.rber * CLUSTER_FACTOR, 0.5))]
        for share, r in groups:
            pe = self.p_err(r)
            pu = self.p_unc(r) / pe if pe > 0 else 0.0
            out.append((share, pe, min(pu, 1.0)))
        return out

    @property
    def mean_p_err(self) -> float:
        return sum(s * pe for s, pe, _ in self.classes())

    def sample(self, rng: np.random.Generator, n_pages: int):
        """Erroneous codewords, uncorrectable codewords and scale codewords hit, per page."""
        cls = self.classes()
        if len(cls) == 1:
            pe = np.full(n_pages, cls[0][1])
            pu = np.full(n_pages, cls[0][2])
        else:
            bad = rng.random(n_pages) < CLUSTER_FRACTION
            pe = np.where(bad, cls[1][1], cls[0][1])
            pu = np.where(bad, cls[1][2], cls[0][2])
        k = rng.binomial(self.cw_per_page, pe)
        u = rng.binomial(k, pu)
        s = rng.binomial(k, self.scale_fraction) if self.scale_fraction > 0 else np.zeros_like(k)
        return k, u, s


def kappa(planes_per_die: int, cw_per_page: int, p_err: float, t_dec: float,
          decoders: int, tR: float) -> float:
    """Decoder load (plan section 1): the share of a die's decoder time the errors use."""
    if decoders <= 0:
        return 0.0
    return planes_per_die * cw_per_page * p_err * t_dec / (decoders * tR)
