"""The exit criteria of plan section 4, judged from the sweep CSVs.

Gates 1 to 6 are tests (``pytest``); this module judges S1 to S4 and X1 to X4 from the
results of ``configs/sweeps/*.toml``. The criteria judge the 1T K2 model; K2-phone and
K3 are reported beside them, not judged (open item ``criteria_scope``). Every number is
from uncalibrated device figures.

The readings this module has to choose are listed in ``READINGS`` and printed with the
report.

Revision 1 of the criteria (``docs/criteria-r1.md``, 2026-12-13) is judged by
``report_r1`` and shown beside section 4. It was written after the version-one results
were known and does not replace section 4.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from pathlib import Path

from .config import RunConfig, make_config
from .formulas import code_model
from .sweep import config_of, read_csv

PRESETS = ("phone", "drone", "car")
JUDGED = "k2"
ECC_FIELDS = ("ecc_variant", "rber", "decoders", "t_dec_us", "clustered", "codeword_bytes",
              "t", "t_ctrl_us")
CONFIG_FIELDS = tuple(f.name for f in fields(RunConfig))
# columns written by the runner from the configuration, not inputs
_SKIP = {"status", "placeholders"}

READINGS = [
    "S1's transfer baseline \"in its best case\" is the fastest transfer run at the preset's "
    "own interface over the transfer sweep (prefetch depth, Q, stream-through), with routing "
    "known a layer ahead.",
    "S2's eta is defined per layer, and the plan does not say which statistic over layers is "
    "judged. The verdict uses the mean per layer, which is what the busiest plane costs in time "
    "on average; the busiest layer of two whole tokens (120 layers) is reported beside it. The "
    "busiest layer grows with the number of layers looked at.",
    "sigma_ecc is the expert part with ECC over the same run with ECC off. With common random "
    "numbers the run with ECC off shares the sensing times and the routing.",
    "kappa counts decoder time only, as the plan defines it. The uncorrectable fallback (one more "
    "sense per page and the controller's time) is not in kappa.",
    "X1 compares the expert part of the two variants, as sigma_ecc does, and also gives the "
    "token time. It is judged as written (every grid point) and at each preset's baseline only "
    "(open item x1_scope), against both in-order designs; the verdict is the one as written, "
    "against in-order checking with syndromes from the stream.",
    "X4's closed form is f_active x T_sweep x max(1, kappa, beta_p).",
]

S1_RHO, S1_RATIO = 1.15, 3.0
S2_ETA = 1.05
S3_KAPPA, S3_SIGMA = 0.5, 1.05
S4_KAPPA, S4_TOL = 2.0, 0.25
X1_DIFF = 0.02
X4_TOL = 0.02


@dataclass
class Verdict:
    key: str
    title: str
    holds: bool | None  # None: not evaluated, data missing
    summary: str
    lines: list[str] = field(default_factory=list)

    def mark(self) -> str:
        if self.holds is None:
            return "not evaluated"
        if self.key.startswith("S"):
            return "holds" if self.holds else "FAILS"
        return "TRIGGERS" if self.holds else "does not trigger"


def load_results(results_dir: str | Path) -> dict[str, list[dict]]:
    d = Path(results_dir)
    return {p.stem: read_csv(p) for p in sorted(d.glob("*.csv"))}


def _close(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-4, abs_tol=1e-12)
        except (TypeError, ValueError):
            return False
    return a == b or str(a) == str(b)


def _key(row: dict, drop=()) -> tuple:
    out = []
    for f in CONFIG_FIELDS:
        if f in drop or f in _SKIP or f not in row:
            continue
        v = row[f]
        out.append((f, round(v, 9) if isinstance(v, float) else v))
    return tuple(out)


def _baseline_cfg(preset: str, model: str = JUDGED) -> RunConfig:
    return make_config(preset, model)


def is_baseline(row: dict, ignore=()) -> bool:
    """True if every configuration field of the row equals its preset's baseline."""
    base = _baseline_cfg(row["preset"], row["model"])
    for f in CONFIG_FIELDS:
        if f in ignore or f in _SKIP or f not in row:
            continue
        if not _close(row[f], getattr(base, f)):
            return False
    return True


def _sigma_table(rows: list[dict]) -> list[dict]:
    """Attach sigma_ecc to each ECC row from the matching ECC-off row."""
    off = {_key(r, ECC_FIELDS): r for r in rows if r["ecc_variant"] == "none"}
    out = []
    for r in rows:
        if r["ecc_variant"] == "none":
            continue
        ref = off.get(_key(r, ECC_FIELDS))
        if ref is None:
            continue
        r = dict(r)
        r["sigma_ecc"] = r["T_flash_s"] / ref["T_flash_s"]
        out.append(r)
    return out


def _fmt_pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def best_transfer(res: dict[str, list[dict]], preset: str, model: str = JUDGED) -> tuple[float, str]:
    """The transfer baseline's fastest token at the preset's own interface."""
    cands = []
    for name in ("transfer", "baseline"):
        for r in res.get(name, []):
            if r["preset"] != preset or r["model"] != model:
                continue
            if str(r.get("xfer_iface")) != "1x" or "xfer_T_token_s" not in r:
                continue
            if name == "baseline" and not is_baseline(r):
                continue
            t = r["xfer_T_token_s"]
            if isinstance(t, float) and math.isnan(t):
                continue
            how = (f"d={r['xfer_prefetch']}, Q x{r['xfer_q_scale']}, "
                   f"{'stream-through' if r['xfer_stream_through'] else 'through DRAM'}, "
                   f"routing {r['xfer_routing_ahead']} layer ahead")
            cands.append((t, how))
    if not cands:
        return math.nan, ""
    return min(cands)


def _baseline_rows(res, model=JUDGED) -> dict[str, dict]:
    out = {}
    for r in res.get("baseline", []):
        if r["model"] == model and is_baseline(r):
            out[r["preset"]] = r
    return out


# -- S1 -----------------------------------------------------------------------------

def judge_s1(res) -> Verdict:
    base = _baseline_rows(res)
    v = Verdict("S1", "sensing sets the time, and it pays off", None, "")
    if len(base) < len(PRESETS):
        v.summary = "baseline results missing"
        return v
    ok = True
    for p in PRESETS:
        r = base[p]
        xt, how = best_transfer(res, p)
        ratio = xt / r["T_token_s"]
        rho_ok, ratio_ok = r["rho"] <= S1_RHO, ratio >= S1_RATIO
        ok &= rho_ok and ratio_ok
        v.lines.append(
            f"{p}: rho {r['rho']:.3f} ({'<=' if rho_ok else '>'} {S1_RHO}); "
            f"{1 / r['T_token_s']:.2f} tokens/s against {1 / xt:.3f} for the transfer baseline "
            f"at its best ({how}): {ratio:.2f}x ({'>=' if ratio_ok else '<'} {S1_RATIO}x)")
    v.holds = ok
    v.summary = ("rho <= 1.15 and at least 3x the transfer baseline at every preset"
                 if ok else "fails at one or more presets")
    return v


# -- S2 -----------------------------------------------------------------------------

def judge_s2(res) -> Verdict:
    rows = [r for r in res.get("layout", []) if r["model"] == JUDGED]
    v = Verdict("S2", "L1 keeps the planes balanced, and is fastest", None, "")
    if not rows:
        v.summary = "layout results missing"
        return v
    ok = strict_ok = True
    missing: list[str] = []
    for p in PRESETS:
        l1 = [r for r in rows if r["preset"] == p and r["layout"] == "L1"]
        for r in sorted(l1, key=lambda r: (r["routing"], r["zipf_s"])):
            pop = "uniform" if r["routing"] == "uniform" else f"Zipf {r['zipf_s']}"
            good = r["eta_mean"] <= S2_ETA
            ok &= good
            strict_ok &= r["eta_max"] <= S2_ETA
            v.lines.append(f"{p}, L1, {pop}: eta {r['eta_mean']:.3f} per layer on average "
                           f"({'<=' if good else '>'} {S2_ETA}); busiest of "
                           f"{r['tokens'] * r['moe_layers_simulated']} layers {r['eta_max']:.3f}")
        uni = {(r["layout"], r["l2_on_die_sums"]): r for r in rows
               if r["preset"] == p and r["routing"] == "uniform"}
        t1 = uni.get(("L1", True)) or uni.get(("L1", False))
        others = {k: r for k, r in uni.items() if k[0] != "L1"}
        if t1 is None or not others or not l1:
            missing.append(p)
            continue
        parts = []
        for (lay, sums), r in sorted(others.items()):
            name = lay + ((" on-die sums" if sums else " no on-die sums") if lay == "L2" else "")
            faster = t1["T_token_s"] < r["T_token_s"]
            ok &= faster
            parts.append(f"{name} {r['T_token_s'] * 1e3:.0f} ms ({r['T_token_s'] / t1['T_token_s']:.2f}x)")
        v.lines.append(f"{p}, uniform: L1 {t1['T_token_s'] * 1e3:.0f} ms; " + "; ".join(parts))
    if missing:
        v.summary = "layout results missing for " + ", ".join(missing)
        return v
    v.holds = ok
    v.summary = ("holds at every preset" if ok else "fails somewhere (see lines)") + (
        "; judged on the busiest layer instead, eta exceeds 1.05 somewhere" if ok and not strict_ok
        else "")
    return v


# -- S3, S4, X1 ---------------------------------------------------------------------

def _ecc_rows(res) -> list[dict]:
    return _sigma_table([r for r in res.get("ecc", []) if r["model"] == JUDGED])


def judge_s3(res) -> Verdict:
    rows = _ecc_rows(res)
    v = Verdict("S3", "ECC is cheap where the decoders keep up", None, "")
    if not rows:
        v.summary = "ECC results missing"
        return v
    for variant in ("cfirst", "through"):
        pts = [r for r in rows if r["ecc_variant"] == variant and r["kappa"] <= S3_KAPPA]
        if not pts:
            continue
        worst = max(pts, key=lambda r: r["sigma_ecc"])
        bad = [r for r in pts if r["sigma_ecc"] > S3_SIGMA]
        if variant == "cfirst":
            v.holds = not bad
        label = "judged" if variant == "cfirst" else "reported"
        v.lines.append(
            f"{variant} ({label}): {len(pts)} points with kappa <= {S3_KAPPA}; worst sigma "
            f"{worst['sigma_ecc']:.3f} ({_where(worst)}); {len(bad)} above {S3_SIGMA}")
        if bad:
            rb = sorted({r["rber"] for r in bad})
            ok_rest = [r for r in pts if r["rber"] not in rb]
            w2 = max((r["sigma_ecc"] for r in ok_rest), default=math.nan)
            unc = max(_fallback_share(r) for r in bad)
            v.lines.append(
                f"  the points above {S3_SIGMA} are at RBER {', '.join(f'{x:g}' for x in rb)}, "
                f"where up to {unc:.1%} of pages hold an uncorrectable codeword and are sensed "
                f"again; at the other RBERs the worst sigma is {w2:.3f}")
    v.summary = ("sigma_ecc <= 1.05 wherever kappa <= 0.5" if v.holds
                 else "sigma_ecc exceeds 1.05 at some points with kappa <= 0.5")
    return v


def _where(r: dict) -> str:
    return (f"{r['preset']}, RBER {r['rber']:g}, {r['decoders']} decoders, t_dec "
            f"{r['t_dec_us']:g} us, beta_p {r['beta_p']:g}"
            + (", clustered" if r.get("clustered") else "")
            + (f", {r['codeword_bytes']} B codewords, t {r['t']}"
               if (r.get("codeword_bytes"), r.get("t")) != (1024, 16) else ""))


def _fallback_share(r: dict) -> float:
    """Share of pages sensed again because a codeword had more than t errors."""
    return r["resenses_per_token"] / r["pages_per_token"]


def _vals(rows, key) -> str:
    return ", ".join(f"{v:g}" if isinstance(v, float) else str(v)
                     for v in sorted({r[key] for r in rows}))


def judge_s4(res, judged_variants=("inorder", "cfirst")) -> Verdict:
    """Section 4 judges both variants; revision 1 passes ``("cfirst",)``."""
    rows = _ecc_rows(res)
    v = Verdict("S4", "decoder throughput sets the ECC cost", None, "")
    if not rows:
        v.summary = "ECC results missing"
        return v
    ok = True
    for variant in ("inorder", "cfirst", "inorder_early", "through"):
        pts = [r for r in rows if r["ecc_variant"] == variant and r["kappa"] >= S4_KAPPA]
        if not pts:
            continue
        devs = [r["sigma_ecc"] / r["kappa"] - 1 for r in pts]
        bad = sum(abs(d) > S4_TOL for d in devs)
        judged = variant in judged_variants
        if judged:
            ok &= bad == 0
        v.lines.append(
            f"{variant} ({'judged' if judged else 'reported'}): {len(pts)} points with kappa >= "
            f"{S4_KAPPA}; sigma/kappa - 1 from {_fmt_pct(min(devs))} to {_fmt_pct(max(devs))}; "
            f"{bad} outside +-{S4_TOL:.0%}")
        hi = [r for r, d in zip(pts, devs) if d > S4_TOL]
        lo = [r for r, d in zip(pts, devs) if d < -S4_TOL]
        hi_fb = [r for r in hi if _fallback_share(r) > 0.5]
        hi_dec = [r for r in hi if _fallback_share(r) <= 0.5]
        if hi_dec:
            v.lines.append(f"  {len(hi_dec)} above with slow decoding (t_dec {_vals(hi_dec, 't_dec_us')}"
                           f" us, {_vals(hi_dec, 'decoders')} decoders per die, RBER "
                           f"{_vals(hi_dec, 'rber')}): each codeword with errors stalls the "
                           f"datapath for a whole decode, so latency, not decoder throughput, "
                           f"sets the time")
        if hi_fb:
            v.lines.append(f"  {len(hi_fb)} above where most pages take the fallback "
                           f"({_vals(hi_fb, 'codeword_bytes')} B codewords, t {_vals(hi_fb, 't')}, "
                           f"RBER {_vals(hi_fb, 'rber')}; up to "
                           f"{max(_fallback_share(r) for r in hi_fb):.0%} of pages): the datapath "
                           f"waits out each extra sense and the controller")
        if lo:
            v.lines.append(f"  {len(lo)} below: {_vals(lo, 'codeword_bytes')} B codewords with t "
                           f"{_vals(lo, 't')}, RBER {_vals(lo, 'rber')}; up to "
                           f"{max(_fallback_share(r) for r in lo):.0%} of pages take the fallback, "
                           f"and in-order checking stops decoding a page at its first "
                           f"uncorrectable codeword, so the die's decoders do less than kappa "
                           f"counts")
    v.holds = ok
    both = len(judged_variants) > 1
    v.summary = (("sigma_ecc within 25% of kappa wherever kappa >= 2, for both variants" if both
                  else "with compute-then-correct, sigma_ecc within 25% of kappa wherever "
                       "kappa >= 2") if ok
                 else "sigma_ecc strays more than 25% from kappa somewhere")
    return v


def _pairs(rows, a: str, b: str):
    """Rows of variant a and b at the same grid point."""
    by = {}
    for r in rows:
        by.setdefault(_key(r, ("ecc_variant",)), {})[r["ecc_variant"]] = r
    return [(d[a], d[b]) for d in by.values() if a in d and b in d]


def judge_x1(res) -> Verdict:
    ecc = [r for r in res.get("ecc", []) if r["model"] == JUDGED]
    v = Verdict("X1", "computing first adds nothing", None, "")
    if not ecc:
        v.summary = "ECC results missing"
        return v
    verdicts = {}
    for other in ("inorder", "inorder_early"):
        pairs = _pairs(ecc, other, "cfirst")
        if not pairs:
            continue
        diffs = [(o["T_flash_s"] / c["T_flash_s"] - 1, o, c) for o, c in pairs]
        tok = [o["T_token_s"] / c["T_token_s"] - 1 for o, c in pairs]
        base = [d for d in diffs if is_baseline(d[2], ignore=("ecc_variant",))]
        within = sum(abs(d[0]) < X1_DIFF for d in diffs)
        top = max(diffs, key=lambda d: d[0])
        low = min(diffs, key=lambda d: d[0])
        trig_all = within == len(diffs)
        trig_base = bool(base) and all(abs(d[0]) < X1_DIFF for d in base)
        verdicts[other] = (trig_all, trig_base)
        name = "in order, syndromes from the stream" if other == "inorder" else \
            "in order, syndromes known at sense end"
        v.lines.append(
            f"against {other} ({name}): {within} of {len(diffs)} grid points within 2%; "
            f"{other} slower than cfirst by up to {top[0]:.1%} ({_where(top[1])}), "
            f"faster by up to {max(0.0, -low[0]):.1%}"
            + (f" ({_where(low[1])})" if low[0] < -X1_DIFF else "")
            + f"; on the token time, slower by up to {max(tok):.1%}")
        v.lines.append(
            f"  as written (every grid point): {'triggers' if trig_all else 'does not trigger'}; "
            f"at the presets' baselines only: "
            + ", ".join(f"{d[2]['preset']} {_fmt_pct(d[0])}" for d in base)
            + f" -> {'triggers' if trig_base else 'does not trigger'}")
    if "inorder" in verdicts:
        v.holds = verdicts["inorder"][0]
        v.summary = ("judged as written against in-order checking with syndromes from the "
                     "stream; where X1 is judged is open (x1_scope)")
    return v


# -- X2 -----------------------------------------------------------------------------

def judge_x2(res) -> Verdict:
    base = _baseline_rows(res)
    v = Verdict("X2", "flash is not the limit", None, "")
    if len(base) < len(PRESETS):
        v.summary = "baseline results missing"
        return v
    shares = {p: base[p]["dram_share"] for p in PRESETS}
    v.holds = all(s > 0.5 for s in shares.values())
    v.lines.append("DRAM share of the token: " + ", ".join(f"{p} {s:.0%}" for p, s in shares.items()))
    v.summary = "the DRAM part is under half the token at " + \
        ", ".join(p for p, s in shares.items() if s <= 0.5) if not v.holds else \
        "the DRAM part is over half the token at every preset"
    return v


# -- X3 -----------------------------------------------------------------------------

X3_RANGES = (("latches", (1, 2, 3, 5)), ("decoders", (1, 2, 4, 8)),
             ("t_dec_us", (0.5, 2.0, 10.0)))


def judge_x3(res, load=None, s3="S3", ranges=X3_RANGES) -> Verdict:
    """S1 or S3 flipping across the least-supported parameters. ``load`` is S3's load
    estimate (section 4: kappa; revision 1: kappa'), ``s3`` its name in the lines."""
    load = load or (lambda r: r["kappa"])
    rows = [r for r in res.get("x3", []) if r["model"] == JUDGED]
    v = Verdict("X3", "the conclusion rests on an unknown", None, "")
    if not rows:
        v.summary = "x3 results missing"
        return v
    sig = _sigma_table(rows)
    xbest = {p: best_transfer(res, p)[0] for p in PRESETS}
    flips = []
    k_name = "kappa" if s3 == "S3" else "kappa'"
    for param, values in ranges:
        others = [f for f in ("latches", "decoders", "t_dec_us") if f != param]
        s1, s3_by = {}, {}
        for val in values:
            def at(r):
                if not _close(r[param], val):
                    return False
                b = _baseline_cfg(r["preset"])
                return all(_close(r[f], getattr(b, f)) for f in others)
            s1_ok, s1_txt = True, []
            for p in PRESETS:
                b = _baseline_cfg(p)
                pts = [r for r in rows if at(r) and r["preset"] == p and r["ecc_variant"] == "cfirst"
                       and _close(r["rber"], b.rber)]
                if not pts:
                    continue
                r = pts[0]
                xt = xbest[p] if not math.isnan(xbest[p]) else r["xfer_T_token_s"]
                ratio = xt / r["T_token_s"]
                good = r["rho"] <= S1_RHO and ratio >= S1_RATIO
                s1_ok &= good
                s1_txt.append(f"{p} rho {r['rho']:.3f} {ratio:.1f}x")
            pts3 = [r for r in sig if at(r) and r["ecc_variant"] == "cfirst" and load(r) <= S3_KAPPA]
            s3_ok = all(r["sigma_ecc"] <= S3_SIGMA for r in pts3)
            worst = max((r["sigma_ecc"] for r in pts3), default=math.nan)
            s1[val], s3_by[val] = s1_ok, s3_ok
            v.lines.append(f"{param} = {val:g}: S1 {'holds' if s1_ok else 'fails'} ({'; '.join(s1_txt)}); "
                           f"{s3} {'holds' if s3_ok else 'fails'} (worst sigma {worst:.3f} over "
                           f"{len(pts3)} points with {k_name} <= {S3_KAPPA})")
        if len(set(s1.values())) > 1:
            flips.append(f"S1 flips across {param}")
        if len(set(s3_by.values())) > 1:
            flips.append(f"{s3} flips across {param}")
    v.holds = bool(flips)
    v.summary = "; ".join(flips) if flips else \
        f"neither S1 nor {s3} flips across the {'three parameters' if len(ranges) == 3 else 'ranges'}"
    return v


# -- X4 -----------------------------------------------------------------------------

def judge_x4(res) -> Verdict:
    v = Verdict("X4", "the simulator adds nothing", None, "")
    n = within = 0
    worst = (0.0, None)
    for name, rows in res.items():
        for r in rows:
            if r.get("model") != JUDGED or "T_flash_s" not in r:
                continue
            tf = r["T_flash_s"]
            if not isinstance(tf, float) or math.isnan(tf) or not r.get("T_flash_formula_s"):
                continue
            closed = r["T_flash_formula_s"] * max(1.0, r["kappa"], r["beta_p"])
            dev = tf / closed - 1
            n += 1
            within += abs(dev) <= X4_TOL
            if abs(dev) > abs(worst[0]):
                worst = (dev, f"{name}: {r['preset']}")
    if not n:
        v.summary = "no results"
        return v
    v.holds = within == n
    v.lines.append(f"{within} of {n} runs within 2% of f_active x T_sweep x max(1, kappa, beta_p); "
                   f"largest departure {_fmt_pct(worst[0])} ({worst[1]})")
    v.summary = "every run matches the closed forms" if v.holds else \
        "the closed forms miss by more than 2% in some runs"
    return v


# -- reported, not judged -----------------------------------------------------------

def reported(res) -> list[str]:
    lines = []
    for model, preset in (("k2-phone", "phone"), ("k3", "car")):
        rows = [r for r in res.get("baseline", []) + res.get("models", [])
                if r["model"] == model and r["preset"] == preset and "T_token_s" in r]
        seen = set()
        for r in sorted(rows, key=lambda r: (-r["fill"], r.get("kda_state_bytes", 0))):
            k = (r["fill"], r.get("kda_state_bytes") if model == "k3" else 0, r["n_dies_used"])
            if k in seen:
                continue
            seen.add(k)
            ratio = r.get("ratio_vs_transfer", math.nan)
            extra = f", KDA state {r['kda_state_bytes']} B" if model == "k3" else ""
            lines.append(
                f"{model} on the {preset}, fill {r['fill']:g} ({r['n_dies_used']} dies{extra}): "
                f"{r['T_token_s'] * 1e3:.0f} ms per token ({r['tokens_per_s']:.2f} tokens/s), "
                f"flash {r['T_flash_s'] * 1e3:.0f} ms, DRAM share {r['dram_share']:.0%}, rho "
                f"{r['rho']:.3f}, {ratio:.2f}x the transfer baseline")
    return lines


def judge_all(res) -> list[Verdict]:
    return [judge_s1(res), judge_s2(res), judge_s3(res), judge_s4(res),
            judge_x1(res), judge_x2(res), judge_x3(res), judge_x4(res)]


def report(results_dir: str | Path) -> str:
    res = load_results(results_dir)
    vs = judge_all(res)
    out = ["# Exit criteria (plan section 4), version one", "",
           "Status: **uncalibrated**. Every device figure is a placeholder or an assumption "
           "(plan sections 3 and 7), so these verdicts are about the model, not about real parts. "
           "Gates 1 to 6 are the tests (`pytest`).", ""]
    s = [v for v in vs if v.key.startswith("S")]
    x = [v for v in vs if v.key.startswith("X")]
    evaluated = all(v.holds is not None for v in s)
    supported = evaluated and all(v.holds for v in s)
    failed = [v.key for v in s if v.holds is False]
    if supported:
        claim = "supported: S1 to S4 hold"
    elif failed:
        claim = (f"refuted as worded: {', '.join(failed)} "
                 f"{'fails' if len(failed) == 1 else 'fail'} (plan section 4: any failing "
                 f"criterion with gates 1 to 5 passing refutes the claim)")
    else:
        claim = "not judged: some criteria not evaluated"
    out.append(f"**Claim:** {claim}.")
    trig = [v.key for v in x if v.holds]
    out.append(f"**Stop conditions:** {', '.join(trig) if trig else 'none'} "
               f"{'trigger' if len(trig) != 1 else 'triggers'}.")
    out.append("")
    for v in vs:
        out.append(f"## {v.key}: {v.title}: {v.mark()}")
        out.append("")
        out.append(v.summary + ".")
        out.append("")
        for line in v.lines:
            out.append(f"- {line}" if not line.startswith("  ") else f"  - {line.strip()}")
        out.append("")
    out.append("## Reported, not judged: K2-phone and K3")
    out.append("")
    out += [f"- {line}" for line in reported(res)] or ["- no results"]
    out.append("")
    out.append("## Readings")
    out.append("")
    out += [f"- {line}" for line in READINGS]
    return "\n".join(out) + "\n"


# == Revision 1 (docs/criteria-r1.md) ===============================================
#
# Written on 2026-12-13, after the version-one results were known. Plan section 4 stays
# as written, and its outcome is the recorded result; revision 1 is judged beside it.
# Changed: S3' counts the uncorrectable fallback in its load estimate, S4' judges
# compute-then-correct only, and X3' uses S3'. S1, S2, X1, X2 and X4 are unchanged.

R1_READINGS = [
    "kappa' = kappa + kappa_fb, and kappa_fb = f_fb x (1 + t_ctrl / tR) is the fallback's time "
    "per page in units of tR: a page with an uncorrectable codeword is sensed once more and then "
    "waits t_ctrl for the controller (plan section 3), counted as if neither were hidden.",
    "f_fb = 1 - (1 - P_unc)^(codewords per page) is the share of pages holding an uncorrectable "
    "codeword, from the code model (P_unc = P(more than t errors in a codeword)). With clustered "
    "errors the two classes of pages (90% at the RBER, 10% at 10x) are mixed. Like kappa it is a "
    "closed form, known before a run; the share measured in the runs is shown beside it.",
    "S4' keeps kappa (decoder time only) as its reference. With compute-then-correct the "
    "decoders and the fallback are separate resources, so the time follows the larger load, "
    "not their sum.",
    "Both versions read S2 on the mean per layer (open item); on the busiest layer S2 fails at "
    "the car in both.",
]

R1_CHANGES = {
    "S3": "load estimate counts the fallback: kappa' = kappa + f_fb (1 + t_ctrl / tR)",
    "S4": "judged for compute-then-correct only; in-order reported",
    "X3": "uses S3' in place of S3",
}


def _hit(p: float, n: int) -> float:
    """P(at least one of n independent codewords is hit), each with probability p."""
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    return -math.expm1(n * math.log1p(-p))


def fallback_share_cfg(cfg: RunConfig) -> float:
    """Closed form (revision 1): the share of pages holding an uncorrectable codeword."""
    if cfg.ecc_variant == "none" or cfg.rber <= 0:
        return 0.0
    code = code_model(cfg)
    return sum(s * _hit(pe * pu, code.cw_per_page) for s, pe, pu in code.classes())


def kappa_fb_cfg(cfg: RunConfig) -> float:
    """The fallback's load on a plane, in units of tR (revision 1)."""
    if cfg.tR <= 0:
        return 0.0
    return fallback_share_cfg(cfg) * (1.0 + cfg.t_ctrl_us * 1e-6 / cfg.tR)


def kappa_r1(r: dict) -> float:
    """kappa' of a result row; caches f_fb and kappa_fb in the row (a copy, see _sigma_table)."""
    if "kappa_r1" not in r:
        cfg = config_of(r)
        r["fallback_est"] = fallback_share_cfg(cfg)
        r["kappa_fb"] = kappa_fb_cfg(cfg)
        r["kappa_r1"] = r["kappa"] + r["kappa_fb"]
    return r["kappa_r1"]


def _span(rows, f, fmt="{:.3f}") -> str:
    vals = [f(r) for r in rows]
    lo, hi = fmt.format(min(vals)), fmt.format(max(vals))
    return lo if lo == hi else f"{lo} to {hi}"


def judge_s3_r1(res) -> Verdict:
    rows = _ecc_rows(res)
    v = Verdict("S3", "ECC is cheap where the decoders and the fallback keep up", None, "")
    if not rows:
        v.summary = "ECC results missing"
        return v
    for variant in ("cfirst", "through"):
        pts = [r for r in rows if r["ecc_variant"] == variant and kappa_r1(r) <= S3_KAPPA]
        if not pts:
            continue
        worst = max(pts, key=lambda r: r["sigma_ecc"])
        bad = [r for r in pts if r["sigma_ecc"] > S3_SIGMA]
        if variant == "cfirst":
            v.holds = not bad
        label = "judged" if variant == "cfirst" else "reported"
        v.lines.append(
            f"{variant} ({label}): {len(pts)} points with kappa' <= {S3_KAPPA}; worst sigma "
            f"{worst['sigma_ecc']:.3f} ({_where(worst)}); {len(bad)} above {S3_SIGMA}")
    cf = [r for r in rows if r["ecc_variant"] == "cfirst"]
    left = [r for r in cf if r["kappa"] <= S3_KAPPA < kappa_r1(r)]
    if left:
        failed4 = [r for r in cf if r["kappa"] <= S3_KAPPA and r["sigma_ecc"] > S3_SIGMA]
        v.lines.append(
            f"{len(left)} compute-first points with kappa <= {S3_KAPPA} have kappa' > {S3_KAPPA} "
            f"and leave the judged set ({sum(r in left for r in failed4)} of the {len(failed4)} "
            f"above {S3_SIGMA} under section 4): RBER {_vals(left, 'rber')}; fallback share "
            f"{_span(left, lambda r: r['fallback_est'], '{:.1%}')} estimated, "
            f"{_span(left, _fallback_share, '{:.1%}')} measured; kappa "
            f"{_span(left, lambda r: r['kappa'])}, kappa' {_span(left, kappa_r1)}; sigma "
            f"{_span(left, lambda r: r['sigma_ecc'])}")
    v.summary = ("with compute-then-correct, sigma_ecc <= 1.05 wherever kappa' <= 0.5" if v.holds
                 else "sigma_ecc exceeds 1.05 at some points with kappa' <= 0.5")
    return v


def judge_all_r1(res) -> list[Verdict]:
    return [judge_s1(res), judge_s2(res), judge_s3_r1(res), judge_s4(res, ("cfirst",)),
            judge_x1(res), judge_x2(res), judge_x3(res, load=kappa_r1, s3="S3'"), judge_x4(res)]


def _claim(vs: list[Verdict], revision: str) -> tuple[str, str]:
    s = [v for v in vs if v.key.startswith("S")]
    failed = [v.key for v in s if v.holds is False]
    if all(v.holds for v in s):
        claim = f"supported{revision}: S1 to S4 hold"
    elif failed:
        claim = f"refuted{revision}: {', '.join(failed)} {'fails' if len(failed) == 1 else 'fail'}"
    else:
        claim = "not judged: some criteria not evaluated"
    trig = [v.key for v in vs if v.key.startswith("X") and v.holds]
    return claim, (", ".join(trig) + (" triggers" if len(trig) == 1 else " trigger")) if trig \
        else "none trigger"


def sensitivity_r1(res) -> list[str]:
    """Checks beside revision 1; none of them is a verdict."""
    lines = []
    cf = [r for r in _ecc_rows(res) if r["ecc_variant"] == "cfirst"]
    if cf:
        for r in cf:
            kappa_r1(r)
        only = [r for r in cf if r["kappa"] + r["fallback_est"] <= S3_KAPPA]
        bad = [r for r in only if r["sigma_ecc"] > S3_SIGMA]
        worst = max((r["sigma_ecc"] for r in only), default=math.nan)
        lines.append(
            f"S3' counting the extra sense alone (kappa + f_fb, without t_ctrl): {len(bad)} of "
            f"{len(only)} compute-first points above {S3_SIGMA} (worst sigma {worst:.3f}), so "
            f"S3' would {'fail' if bad else 'hold'}.")
        left = [r for r in cf if r["kappa"] <= S3_KAPPA < r["kappa_r1"]
                and _fallback_share(r) > 0]
        if left:
            cost = lambda r: (r["sigma_ecc"] - 1) / _fallback_share(r)  # noqa: E731
            t_fb = _span(left, lambda r: 1 + r["t_ctrl_us"] / r["tR_us"], "{:.1f}")
            lines.append(
                f"Simulated cost of a re-read page, (sigma - 1) / measured share, where the "
                f"revision changes the verdict: {_span(left, cost, '{:.1f}')} tR. kappa_fb "
                f"counts {t_fb} tR, the extra sense alone 1 tR; the latches hide part of the "
                f"controller's time.")
    ranges = (("latches", (2, 3, 5)),) + X3_RANGES[1:]
    for load, s3, name in ((None, "S3", "section 4"), (kappa_r1, "S3'", "revision 1")):
        x = judge_x3(res, load=load, s3=s3, ranges=ranges)
        if x.holds is None:
            continue
        lines.append(
            f"X3 ({name}) with the latch range starting at 2, as every NAND with cache read has "
            f"a sense latch and a cache latch per plane (docs/notes.md, 2026-12-13): "
            f"{x.mark().lower()} ({x.summary}).")
    return lines


def report_r1(results_dir: str | Path) -> str:
    res = load_results(results_dir)
    v0, v1 = judge_all(res), judge_all_r1(res)
    c0, t0 = _claim(v0, " as worded")
    c1, t1 = _claim(v1, " under revision 1")
    out = ["# Exit criteria: plan section 4 and revision 1, side by side", "",
           "Status: **uncalibrated**. Every device figure is a placeholder or an assumption "
           "(plan sections 3 and 7), so these verdicts are about the model, not about real parts. "
           "Gates 1 to 6 are the tests (`pytest`).", "",
           "Revision 1 (`docs/criteria-r1.md`) was written on 2026-12-13, after the version-one "
           "results were known. It does not replace plan section 4: the outcome under section 4 "
           "is the recorded result, and revision 1 is shown beside it. `results/criteria.md` is "
           "the full report under section 4.", "",
           "| Criterion | Plan section 4, as written | Revision 1 | Changed in revision 1 |",
           "| --- | --- | --- | --- |"]
    for a, b in zip(v0, v1):
        out.append(f"| {a.key} | {a.mark()} | {b.mark()} | {R1_CHANGES.get(a.key, 'no')} |")
    out.append(f"| **Claim** | {c0} | {c1} | |")
    out.append(f"| **Stop conditions** | {t0} | {t1} | |")
    out.append("")
    trig0 = [a.key for a in v0 if a.key.startswith("X") and a.holds]
    trig1 = [b.key for b in v1 if b.key.startswith("X") and b.holds]
    rule = ("the plan's stop rule applies{}: write up what we have and do not go on to the next "
            "phase.")
    if trig0 and trig1:
        out.append(f"A stop condition triggers under both versions ({', '.join(trig0)} under "
                   f"section 4, {', '.join(trig1)} under revision 1), so "
                   + rule.format(" either way"))
        out.append("")
    elif trig0 or trig1:
        which = "section 4" if trig0 else "revision 1"
        out.append(f"Under {which} {', '.join(trig0 or trig1)} "
                   f"{'triggers' if len(trig0 or trig1) == 1 else 'trigger'}, so "
                   + rule.format(f" under {which}"))
        out.append("")
    for b in v1:
        if b.key not in R1_CHANGES:
            continue
        out.append(f"## {b.key} (revision 1): {b.title}: {b.mark()}")
        out.append("")
        out.append(b.summary + ".")
        out.append("")
        for line in b.lines:
            out.append(f"- {line}" if not line.startswith("  ") else f"  - {line.strip()}")
        out.append("")
    out.append("## Unchanged")
    out.append("")
    out.append("S1, S2, X1, X2 and X4 are judged as in plan section 4; their lines are in "
               "`results/criteria.md`.")
    out.append("")
    out.append("## Sensitivity (not verdicts)")
    out.append("")
    out += [f"- {line}" for line in sensitivity_r1(res)] or ["- no results"]
    out.append("")
    out.append("## Readings of revision 1")
    out.append("")
    out += [f"- {line}" for line in R1_READINGS]
    out.append("")
    out.append("The readings of section 4 (`results/criteria.md`) apply to both versions.")
    return "\n".join(out) + "\n"
