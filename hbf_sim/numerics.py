"""Numerical check of compute first, correct after (plan sections 2.7 and 2.8; gate 6).

Small synthetic matrices in K2's format (INT4 codes, a BF16 scale per 32 weights) or
K3's (MXFP4: E2M1 codes, an E8M0 scale per 32) are stored as bit streams. Codes and
scales sit in separate codewords (rule 2). Bits flip independently at a raw bit error
rate, in data and parity. The decoder is emulated: for a codeword with at most ``t``
errors it returns the error positions; beyond ``t`` the codeword takes the fallback,
which returns the correct data. Each error is tracked to its codeword, its weight and
its bit.

The plane's datapath computes per-group sums on the raw codes in FP32, clears the
scales before applying them, and then subtracts ``Δw · x`` for every code error the
decoder reports. The result must equal what error-free weights give, within
rounding. An MLP block checks rule 1 (corrections before the nonlinearity, or pushed
through it as a change in h) for SiLU (K2) and SiTU-GLU (K3). Negative controls show
what skipping each rule does.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ecc import bch_m

GROUP = 32
E2M1 = np.array([0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0])


def int4_value(codes: np.ndarray) -> np.ndarray:
    c = codes.astype(np.int64)
    return np.where(c < 8, c, c - 16).astype(np.float64)


def e2m1_value(codes: np.ndarray) -> np.ndarray:
    c = codes.astype(np.int64)
    mag = E2M1[c & 7]
    return np.where(c & 8, -mag, mag)


def bf16_value(bits: np.ndarray) -> np.ndarray:
    return (bits.astype(np.uint32) << 16).view(np.float32).astype(np.float64)


def e8m0_value(bits: np.ndarray) -> np.ndarray:
    with np.errstate(over="ignore"):
        v = np.exp2(bits.astype(np.float64) - 127.0)
    return np.where(bits == 255, np.nan, v)


@dataclass(frozen=True)
class NumFormat:
    name: str
    scale_bits: int

    def code_value(self, codes):
        return int4_value(codes) if self.name == "int4" else e2m1_value(codes)

    def scale_value(self, bits):
        return bf16_value(bits) if self.name == "int4" else e8m0_value(bits)


INT4 = NumFormat("int4", 16)
MXFP4 = NumFormat("mxfp4", 8)


def _to_bits(values: np.ndarray, width: int) -> np.ndarray:
    v = values.astype(np.uint64).ravel()
    return ((v[:, None] >> np.arange(width, dtype=np.uint64)) & 1).astype(np.uint8).ravel()


def _from_bits(bits: np.ndarray, width: int, shape) -> np.ndarray:
    b = bits.reshape(-1, width).astype(np.uint64)
    return (b << np.arange(width, dtype=np.uint64)).sum(axis=1).reshape(shape)


@dataclass
class StoredMatrix:
    """One weight matrix as stored: true and raw bit streams, and the decoder's view."""

    fmt: NumFormat
    rows: int
    cols: int
    codes: np.ndarray  # true codes (rows, cols)
    scale_bits: np.ndarray  # true scale bit patterns (rows, cols // GROUP)
    raw_codes: np.ndarray
    raw_scale_bits: np.ndarray
    fixed_codes: np.ndarray  # what the decoder and fallback deliver
    fixed_scale_bits: np.ndarray
    code_errors: int  # flipped code bits
    scale_errors: int  # flipped scale bits
    uncorrectable: int  # codewords that took the fallback
    codewords: int

    def weights(self, codes=None, scale_bits=None) -> np.ndarray:
        c = self.codes if codes is None else codes
        s = self.scale_bits if scale_bits is None else scale_bits
        sv = np.repeat(self.fmt.scale_value(s), GROUP, axis=1)
        return self.fmt.code_value(c) * sv


def _random_matrix(rng: np.random.Generator, fmt: NumFormat, rows: int, cols: int):
    codes = rng.integers(0, 16, size=(rows, cols))
    groups = cols // GROUP
    if fmt.name == "int4":
        # BF16 scales near 1e-2, as for weights of unit-scale activations
        sc = (rng.uniform(0.5, 2.0, size=(rows, groups)) * 1e-2).astype(np.float32)
        sbits = (sc.view(np.uint32) >> 16).astype(np.uint64)
    else:
        sbits = rng.integers(120, 128, size=(rows, groups)).astype(np.uint64)
    return codes.astype(np.uint64), sbits


def _corrupt(rng: np.random.Generator, bits: np.ndarray, cw_bits: int, t: int, rber: float):
    """Flip bits; return raw bits, delivered bits, flips, codewords that fell back."""
    n = bits.size
    flips = rng.random(n) < rber
    raw = bits ^ flips.astype(np.uint8)
    delivered = raw.copy()
    m = bch_m(cw_bits, t)
    n_cw = -(-n // cw_bits)
    fallback = 0
    for c in range(n_cw):
        lo, hi = c * cw_bits, min((c + 1) * cw_bits, n)
        pos = np.nonzero(flips[lo:hi])[0] + lo
        parity_err = rng.binomial(m * t, rber)
        if len(pos) + parity_err > t:
            fallback += 1  # sensed again, then the controller's stronger decoder
        # either way the delivered data is correct: the decoder's error positions are
        # exact up to t errors, and the fallback is assumed to succeed
        delivered[pos] = bits[pos]
    return raw, delivered, int(flips.sum()), fallback, n_cw


def stored_matrix(rng: np.random.Generator, fmt: NumFormat, rows: int, cols: int,
                  rber: float, cw_bytes: int, t: int) -> StoredMatrix:
    codes, sbits = _random_matrix(rng, fmt, rows, cols)
    cw_bits = cw_bytes * 8
    cb = _to_bits(codes, 4)
    sb = _to_bits(sbits, fmt.scale_bits)
    raw_c, fix_c, ce, fb_c, ncw_c = _corrupt(rng, cb, cw_bits, t, rber)
    raw_s, fix_s, se, fb_s, ncw_s = _corrupt(rng, sb, cw_bits, t, rber)
    shape_s = sbits.shape
    return StoredMatrix(
        fmt, rows, cols, codes, sbits,
        _from_bits(raw_c, 4, codes.shape), _from_bits(raw_s, fmt.scale_bits, shape_s),
        _from_bits(fix_c, 4, codes.shape), _from_bits(fix_s, fmt.scale_bits, shape_s),
        ce, se, fb_c + fb_s, ncw_c + ncw_s)


def matvec_compute_first(sm: StoredMatrix, x: np.ndarray, apply_corrections: bool = True,
                         clear_scales: bool = True) -> np.ndarray:
    """The plane's datapath: per-group FP32 sums on raw codes, scales cleared first,
    then Δw · x subtracted for each code error the decoder reports."""
    x32 = x.astype(np.float32)
    raw_v = sm.fmt.code_value(sm.raw_codes).astype(np.float32)
    groups = sm.cols // GROUP
    partial = (raw_v * x32[None, :]).reshape(sm.rows, groups, GROUP).sum(axis=2,
                                                                         dtype=np.float32)
    if apply_corrections:
        wrong = np.nonzero(sm.raw_codes != sm.fixed_codes)
        if len(wrong[0]):
            dv = (sm.fmt.code_value(sm.raw_codes[wrong])
                  - sm.fmt.code_value(sm.fixed_codes[wrong])).astype(np.float32)
            np.subtract.at(partial, (wrong[0], wrong[1] // GROUP),
                           (dv * x32[wrong[1]]).astype(np.float32))
    sbits = sm.fixed_scale_bits if clear_scales else sm.raw_scale_bits
    with np.errstate(over="ignore", invalid="ignore"):
        s32 = sm.fmt.scale_value(sbits).astype(np.float32)
        return (partial * s32).sum(axis=1, dtype=np.float32).astype(np.float64)


def matvec_true(sm: StoredMatrix, x: np.ndarray) -> np.ndarray:
    return sm.weights() @ x


def _silu(v):
    return v / (1.0 + np.exp(-v))


def _situ(v, beta=4.0):
    return beta * np.tanh(v / beta) / (1.0 + np.exp(-v))


def _act(fmt: NumFormat):
    """(gate activation, up activation): SiLU and identity for K2; SiTU-GLU for K3."""
    if fmt.name == "int4":
        return _silu, (lambda v: v)
    return _situ, (lambda v: 25.0 * np.tanh(v / 25.0))


def _rel(a: np.ndarray, b: np.ndarray, scale: float) -> float:
    with np.errstate(invalid="ignore"):
        d = np.abs(a - b)
    if not np.all(np.isfinite(d)):
        return float("inf")
    return float(d.max() / scale)


@dataclass
class CheckResult:
    fmt: str
    rber: float
    code_bit_errors: int
    scale_bit_errors: int
    fallback_codewords: int
    codewords: int
    scales_cleared_before_use: bool
    err_matvec: float  # compute first, then correct, against error-free weights
    err_mlp_before_act: float  # rule 1: corrections before the nonlinearity
    err_mlp_through_act: float  # corrections pushed through it as a change in h
    err_no_corrections: float  # negative control
    err_raw_scales: float  # negative control for rule 2
    err_correct_after_act: float  # negative control for rule 1: h never corrected


def check(seed: int = 0, fmt: NumFormat = INT4, rber: float = 2e-3, rows: int = 64,
          hidden: int = 128, cols: int = 256, cw_bytes: int = 64, t: int = 4) -> CheckResult:
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(cols)
    gate = stored_matrix(rng, fmt, hidden, cols, rber, cw_bytes, t)
    up = stored_matrix(rng, fmt, hidden, cols, rber, cw_bytes, t)
    down = stored_matrix(rng, fmt, rows, hidden, rber, cw_bytes, t)
    act_g, act_u = _act(fmt)

    # One matrix: compute first, then correct.
    ref = matvec_true(gate, x)
    mag = float((np.abs(gate.weights()) @ np.abs(x)).max())
    err_mv = _rel(matvec_compute_first(gate, x), ref, mag)

    # MLP reference on error-free weights.
    g_ref, u_ref = matvec_true(gate, x), matvec_true(up, x)
    h_ref = act_g(g_ref) * act_u(u_ref)
    out_ref = matvec_true(down, h_ref)
    out_mag = float((np.abs(down.weights()) @ np.abs(h_ref)).max())

    # Rule 1: gate and up corrected before the nonlinearity, then phase B.
    g, u = matvec_compute_first(gate, x), matvec_compute_first(up, x)
    h = act_g(g) * act_u(u)
    err_before = _rel(matvec_compute_first(down, h), out_ref, out_mag)

    # Variant: phase B starts on uncorrected h; the change in h follows through the
    # down matrix, which is linear (its own errors corrected as usual).
    g_raw = matvec_compute_first(gate, x, apply_corrections=False)
    u_raw = matvec_compute_first(up, x, apply_corrections=False)
    h_raw = act_g(g_raw) * act_u(u_raw)
    out_raw_h = matvec_compute_first(down, h_raw)
    dh = h - h_raw  # nonzero only where gate or up had code errors
    err_through = _rel(out_raw_h + _apply_linear(down, dh), out_ref, out_mag)

    # Negative controls.
    d_nc = matvec_compute_first(down, h_raw, apply_corrections=False)
    err_nc = _rel(d_nc, out_ref, out_mag)
    g_rs = matvec_compute_first(gate, x, clear_scales=False)
    u_rs = matvec_compute_first(up, x, clear_scales=False)
    with np.errstate(over="ignore", invalid="ignore"):
        h_rs = act_g(g_rs) * act_u(u_rs)
        err_rs = _rel(matvec_compute_first(down, h_rs, clear_scales=False), out_ref, out_mag)
    # Rule 1 broken: the nonlinearity used raw gate and up values, and nothing carries
    # their corrections on into h.
    err_after = _rel(out_raw_h, out_ref, out_mag)

    mats = (gate, up, down)
    cleared = all(np.array_equal(m.fixed_scale_bits, m.scale_bits) for m in mats)
    return CheckResult(
        fmt.name, rber, sum(m.code_errors for m in mats), sum(m.scale_errors for m in mats),
        sum(m.uncorrectable for m in mats), sum(m.codewords for m in mats), cleared,
        err_mv, err_before, err_through, err_nc, err_rs, err_after)


def _apply_linear(sm: StoredMatrix, v: np.ndarray) -> np.ndarray:
    """The down matrix applied to a change in h with corrected weights, as the planes
    do when they sense the affected pages again."""
    w = sm.fmt.code_value(sm.fixed_codes) * np.repeat(sm.fmt.scale_value(sm.fixed_scale_bits),
                                                      GROUP, axis=1)
    return (w.astype(np.float32) @ v.astype(np.float32)).astype(np.float64)
