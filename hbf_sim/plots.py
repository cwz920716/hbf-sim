"""The plots of plan section 6, drawn from the sweep CSVs with matplotlib.

Every figure carries the ``uncalibrated`` label: the device figures behind it are
placeholders or assumptions (plan sections 3 and 7). The CSVs beside the figures are
their table view.
"""

from __future__ import annotations

import math
from pathlib import Path

from .criteria import _sigma_table, is_baseline, load_results

PRESETS = ("phone", "drone", "car")
# Categorical slots in fixed order; the first three pass the all-pairs colour checks,
# so no figure puts more than three categorical colours side by side.
SLOT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
ORDINAL = ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]  # one blue, light to dark
INK, INK2 = "#191919", "#666666"
GRID, AXIS, SURFACE = "#e7e7e7", "#c2c2c2", "#ffffff"
LABEL = "uncalibrated: every device figure is a placeholder or an assumption (plan sections 3 and 7)"


def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.family": "sans-serif", "font.size": 9, "text.color": INK,
        "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.titlecolor": INK,
        "axes.titlesize": 9.5, "axes.titlelocation": "left", "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
        "grid.linewidth": 0.6, "grid.linestyle": "-", "xtick.color": INK2,
        "ytick.color": INK2, "legend.frameon": False, "lines.linewidth": 1.5,
        "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
    })
    return plt


def _figure(rows: int, cols: int, w: float, h: float, legend: bool = True, **kw):
    """A grid of panels with fixed room above for the title and legend, and below for the
    x labels and the uncalibrated label."""
    plt = _mpl()
    fig, axes = plt.subplots(rows, cols, figsize=(w, h), squeeze=False, **kw)
    top_in = 1.25 if legend else 0.85
    fig.subplots_adjust(top=1 - top_in / h, bottom=0.95 / h, left=0.75 / w,
                        right=1 - 0.75 / w, hspace=0.45, wspace=0.18)
    return fig, axes


def _finish(fig, title: str, path: Path, handles=None, labels=None, ncol: int = 4,
            legend_title: str | None = None) -> None:
    w, h = fig.get_size_inches()
    fig.text(0.01, 1 - 0.12 / h, title, ha="left", va="top", fontsize=11, color=INK)
    if handles:
        fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.005, 1 - 0.42 / h),
                   ncol=ncol, fontsize=8, title=legend_title, title_fontsize=8,
                   alignment="left")
    fig.text(0.01, 0.1 / h, LABEL, fontsize=7.5, color=INK2, ha="left", va="bottom")
    fig.savefig(path, dpi=200)
    import matplotlib.pyplot as plt
    plt.close(fig)


def _line(ax, xs, ys, color, label=None):
    ax.plot(xs, ys, color=color, marker="o", markersize=6, markeredgecolor=SURFACE,
            markeredgewidth=1.2, label=label, zorder=3)


def _reference(ax, y, text):
    """A threshold or reference: dashed, in the secondary ink, named with its number."""
    ax.axhline(y, color=INK2, linewidth=1.1, linestyle=(0, (6, 4)), zorder=2)
    ax.annotate(text, xy=(0.99, y), xycoords=("axes fraction", "data"), xytext=(0, 3),
                textcoords="offset points", ha="right", va="bottom", color=INK2, fontsize=8)


def _end_labels(ax, items, min_gap_pt: float = 10.0) -> None:
    """Name each line at its right end, unless two names would collide; then the legend
    carries identity alone."""
    fig = ax.figure
    fig.canvas.draw_idle()
    ys = sorted(ax.transData.transform((x, y))[1] for x, y, _ in items)
    gap = min_gap_pt * fig.dpi / 72
    if any(b - a < gap for a, b in zip(ys, ys[1:])):
        return
    for x, y, text in items:
        ax.annotate(text, xy=(x, y), xytext=(6, 0), textcoords="offset points", va="center",
                    color=INK, fontsize=8)


def _pow10(v: float) -> str:
    return f"$10^{{{int(round(math.log10(v)))}}}$"


# -- tokens per second against T_sweep ----------------------------------------------

DIE_FIELDS = ("die_point", "fill", "capacity_bytes", "planes", "page_bytes", "tR_us")


def plot_tsweep(res, out: Path) -> Path | None:
    rows = [r for r in res.get("sensing", []) + res.get("baseline", []) if r["model"] == "k2"]
    if not rows:
        return None
    fig, axes = _figure(1, 3, 11, 4.4, sharex=True, sharey=True)
    for ax, p in zip(axes[0], PRESETS):
        line = sorted({r["T_sweep_s"]: r for r in rows if r["preset"] == p
                       and is_baseline(r, ignore=("tR_us",))}.values(), key=lambda r: r["T_sweep_s"])
        dies = [r for r in rows if r["preset"] == p and is_baseline(r, ignore=DIE_FIELDS)
                and not is_baseline(r, ignore=("tR_us",))]
        if not line:
            continue
        xs = [r["T_sweep_s"] for r in line]
        _line(ax, xs, [r["tokens_per_s"] for r in line], SLOT[0], "computing in flash, tR swept")
        _line(ax, xs, [r["xfer_tokens_per_s"] for r in line], SLOT[1],
              "transfer baseline, routing known a layer ahead")
        if dies:
            ax.scatter([r["T_sweep_s"] for r in dies], [r["tokens_per_s"] for r in dies],
                       s=34, facecolor=SURFACE, edgecolor=SLOT[0], linewidth=1.5, zorder=4,
                       label="computing in flash, other die points and fills")
        for r in line:
            if r["tR_us"] == 3.0:
                ax.annotate(f"tR {r['tR_us']:g} µs", (r["T_sweep_s"], r["tokens_per_s"]),
                            xytext=(-2, -13), textcoords="offset points", ha="center",
                            fontsize=7.5, color=INK2)
            elif r["tR_us"] == 20.0:
                ax.annotate(f"tR {r['tR_us']:g} µs", (r["T_sweep_s"], r["tokens_per_s"]),
                            xytext=(4, 6), textcoords="offset points", ha="left",
                            fontsize=7.5, color=INK2)
            elif r["tR_us"] == 80.0:
                ax.annotate(f"tR {r['tR_us']:g} µs", (r["T_sweep_s"], r["tokens_per_s"]),
                            xytext=(0, -13), textcoords="offset points", ha="center",
                            fontsize=7.5, color=INK2)
        base = next((r for r in line if is_baseline(r)), line[0])
        _reference(ax, 1 / base["all_in_dram_s"],
                   f"all in DRAM, {1 / base['all_in_dram_s']:.1f} tokens/s")
        _end_labels(ax, [(xs[-1], line[-1]["tokens_per_s"], "in flash"),
                         (xs[-1], line[-1]["xfer_tokens_per_s"], "transfer")])
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_title(f"{p}: {base['die_point'].upper()}, fill {base['fill']:g}, "
                     f"{base['n_dies_used']} dies")
        ax.margins(x=0.2)
    axes[0, 0].set_ylabel("tokens per second")
    fig.supxlabel("T_sweep: time for one plane to sense everything it holds (s)", y=0.4 / 4.4,
                  fontsize=9, color=INK2)
    h, l = axes[0, 0].get_legend_handles_labels()
    path = out / "tokens_vs_tsweep.png"
    _finish(fig, "Tokens per second against T_sweep (K2 1T)", path, h, l, ncol=3)
    return path


# -- layouts against routing popularity ---------------------------------------------

def plot_layout(res, out: Path) -> Path | None:
    rows = [r for r in res.get("layout", []) if r["model"] == "k2"]
    if not rows:
        return None
    fig, axes = _figure(3, 3, 11, 8.2, sharex=True)

    def series(p, lay, sums=True):
        pts = [r for r in rows if r["preset"] == p and r["layout"] == lay
               and (lay != "L2" or r["l2_on_die_sums"] == sums)]
        return sorted(pts, key=_zipf)

    names = {"L1": "L1, striped by output", "L2": "L2, striped by input, on-die sums",
             "L3": "L3, grouped by die"}
    for col, p in enumerate(PRESETS):
        a0, a1, a2 = axes[0, col], axes[1, col], axes[2, col]
        ends0, ends2 = [], []
        for i, lay in enumerate(("L1", "L2", "L3")):
            pts = series(p, lay)
            if not pts:
                continue
            xs = [_zipf(r) for r in pts]
            if lay != "L3":
                _line(a0, xs, [r["eta_mean"] for r in pts], SLOT[i], names[lay])
                ends0.append((xs[-1], pts[-1]["eta_mean"], lay))
            else:
                _line(a1, xs, [r["eta_mean"] for r in pts], SLOT[i], names[lay])
            _line(a2, xs, [r["T_token_s"] * 1e3 for r in pts], SLOT[i], names[lay])
            ends2.append((xs[-1], pts[-1]["T_token_s"] * 1e3, lay))
            if lay == "L1":
                a0.scatter(xs, [r["eta_max"] for r in pts], s=30, facecolor=SURFACE,
                           edgecolor=SLOT[0], linewidth=1.5, zorder=4,
                           label=f"L1, busiest of {pts[0]['tokens'] * pts[0]['moe_layers_simulated']} layers")
        _reference(a0, 1.05, "S2 limit, 1.05")
        _end_labels(a0, ends0)
        _end_labels(a2, ends2)
        a0.set_ylim(0.99, max(1.09, max((r["eta_max"] for r in series(p, "L1")), default=1) + 0.01))
        a1.set_ylim(bottom=0)
        a2.set_ylim(bottom=0)
        a0.set_title(f"{p}: η of L1 and L2")
        a1.set_title(f"{p}: η of L3")
        a2.set_title(f"{p}: token time")
        a2.set_xticks([0, 0.5, 1.0])
        for a in (a0, a1, a2):
            a.margins(x=0.15)
    axes[0, 0].set_ylabel("η, mean per layer")
    axes[1, 0].set_ylabel("η, mean per layer")
    axes[2, 0].set_ylabel("token time (ms)")
    fig.supxlabel("Zipf exponent of routing popularity (0 = uniform)", y=0.4 / 8.2, fontsize=9,
                  color=INK2)
    h0, l0 = axes[0, 0].get_legend_handles_labels()
    h1, l1 = axes[1, 0].get_legend_handles_labels()
    path = out / "layout.png"
    _finish(fig, "Plane imbalance η and token time by layout, against routing popularity (K2 1T)",
            path, h0 + h1, l0 + l1, ncol=4)
    return path


def _zipf(r: dict) -> float:
    return r["zipf_s"] if r["routing"] == "zipf" else 0.0


# -- sigma_ecc against RBER and decoders --------------------------------------------

VARIANT_NAMES = {"inorder": "in order, syndromes from the stream",
                 "inorder_early": "in order, syndromes at sense end",
                 "cfirst": "compute, then correct",
                 "through": "compute, then correct through SiLU"}


def _ecc_sigma(res):
    return _sigma_table([r for r in res.get("ecc", []) if r["model"] == "k2"])


def _plain_code(r: dict) -> bool:
    return not r["clustered"] and r["codeword_bytes"] == 1024 and r["t"] == 16


def plot_ecc(res, out: Path, t_dec: float = 2.0, beta_p: float = 0.5) -> Path | None:
    rows = [r for r in _ecc_sigma(res) if math.isclose(r["t_dec_us"], t_dec)
            and math.isclose(r["beta_p"], beta_p) and _plain_code(r)]
    if not rows:
        return None
    fig, axes = _figure(3, 4, 12, 8.4, sharex=True, sharey=True)
    for i, p in enumerate(PRESETS):
        for j, v in enumerate(VARIANT_NAMES):
            ax = axes[i, j]
            ends = []
            for k, dec in enumerate((1, 2, 4, 8)):
                pts = sorted((r for r in rows if r["preset"] == p and r["ecc_variant"] == v
                              and r["decoders"] == dec), key=lambda r: r["rber"])
                if not pts:
                    continue
                _line(ax, [r["rber"] for r in pts], [r["sigma_ecc"] for r in pts], ORDINAL[k],
                      f"{dec}")
                ends.append((pts[-1]["rber"], pts[-1]["sigma_ecc"], f"{dec}"))
            ax.set_xscale("log")
            ax.set_yscale("log")
            ax.margins(x=0.15)
            _end_labels(ax, ends)
            ax.set_title(f"{p}: {VARIANT_NAMES[v]}", fontsize=8.5)
            if j == 0:
                ax.set_ylabel("σ_ecc")
    fig.supxlabel("raw bit error rate", y=0.4 / 8.4, fontsize=9, color=INK2)
    h, l = axes[0, 0].get_legend_handles_labels()
    path = out / "ecc_sigma.png"
    _finish(fig, f"ECC slowdown σ_ecc (expert part, ECC on over off) against RBER and decoders per "
                 f"die; t_dec {t_dec:g} µs, β_p {beta_p:g}, K2 1T", path, h, l, ncol=4,
            legend_title="decoders per die")
    return path


def plot_sigma_kappa(res, out: Path) -> Path | None:
    rows = _ecc_sigma(res)
    if not rows:
        return None
    fig, axes = _figure(1, 4, 12, 4.2, legend=False, sharex=True, sharey=True)
    ks = [r["kappa"] for r in rows if r["kappa"] > 0]
    lo, hi = min(ks) / 1.5, max(ks) * 1.5
    grid = [lo * (hi / lo) ** (i / 200) for i in range(201)]
    for ax, v in zip(axes[0], VARIANT_NAMES):
        pts = [r for r in rows if r["ecc_variant"] == v and r["kappa"] > 0]
        ax.scatter([r["kappa"] for r in pts], [r["sigma_ecc"] for r in pts], s=14,
                   color=SLOT[0], edgecolor=SURFACE, linewidth=0.5, zorder=3)
        ax.plot(grid, [max(1.0, k) for k in grid], color=INK2, linewidth=1.1,
                linestyle=(0, (6, 4)), zorder=2)
        band = [k for k in grid if k >= 2]
        for f in (0.75, 1.25):
            ax.plot(band, [f * k for k in band], color=INK2, linewidth=0.8,
                    linestyle=(0, (2, 3)), zorder=2)
        for x in (0.5, 2.0):
            ax.axvline(x, color=AXIS, linewidth=0.8, zorder=1)
        ax.annotate("S3", xy=(0.5, 1), xycoords=("data", "axes fraction"), xytext=(-4, -2),
                    textcoords="offset points", ha="right", va="top", fontsize=8, color=INK2)
        ax.annotate("S4", xy=(2.0, 1), xycoords=("data", "axes fraction"), xytext=(4, -2),
                    textcoords="offset points", ha="left", va="top", fontsize=8, color=INK2)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_title(VARIANT_NAMES[v], fontsize=8.5)
    axes[0, 0].set_ylabel("σ_ecc")
    for ax in axes[0]:
        ax.text(0.97, 0.06, "dashed: max(1, κ)\ndotted: κ ± 25%", transform=ax.transAxes,
                ha="right", va="bottom", fontsize=7.5, color=INK2)
    fig.supxlabel("decoder load κ (decoder time only; the uncorrectable fallback is not in κ)",
                  y=0.4 / 4.2, fontsize=9, color=INK2)
    path = out / "sigma_vs_kappa.png"
    _finish(fig, "ECC slowdown against decoder load at every ECC grid point (K2 1T). "
                 "S3 judges κ ≤ 0.5 and S4 judges κ ≥ 2", path)
    return path


# -- binding resource ---------------------------------------------------------------

BIND_COLOR = {"sensing": SLOT[0], "decoders": SLOT[1], "DRAM": SLOT[2], "re-reads": SLOT[3]}
BIND_TEXT = {"re-reads": "#0b0b0b"}  # near-black on yellow


def binding(row: dict) -> str:
    """The resource that sets most of the token time: DRAM (the main chip's part), the
    vector I/O, or the flash part. The flash part is split into decoders (ECC slowdown
    over 5% with kappa above 1), re-reads (the same slowdown with kappa at most 1, from
    the uncorrectable fallback), datapath (beta_p > 1) and sensing."""
    parts = {"DRAM": row["T_main_s"], "I/O": row["T_io_s"], "flash": row["T_flash_s"]}
    top = max(parts, key=parts.get)
    if top != "flash":
        return top
    if row.get("sigma_ecc", 1.0) > 1.05:
        return "decoders" if row["kappa"] > 1 else "re-reads"
    if row["beta_p"] > 1:
        return "datapath"
    return "sensing"


def plot_binding(res, out: Path) -> Path | None:
    rows = [r for r in _ecc_sigma(res) if r["ecc_variant"] == "cfirst"
            and math.isclose(r["beta_p"], 0.5) and _plain_code(r)]
    if not rows:
        return None
    from matplotlib.patches import Rectangle
    rbers = sorted({r["rber"] for r in rows})
    decs = sorted({r["decoders"] for r in rows})
    tdecs = [t for t in (2.0, 10.0) if any(math.isclose(r["t_dec_us"], t) for r in rows)]
    fig, axes = _figure(len(tdecs), 3, 11, 2.9 * len(tdecs) + 2.0)
    fig.subplots_adjust(hspace=0.55)
    used = []
    for i, td in enumerate(tdecs):
        for j, p in enumerate(PRESETS):
            ax = axes[i, j]
            ax.grid(False)
            for r in rows:
                if r["preset"] != p or not math.isclose(r["t_dec_us"], td):
                    continue
                x, y = rbers.index(r["rber"]), decs.index(r["decoders"])
                b = binding(r)
                if b not in used:
                    used.append(b)
                ax.add_patch(Rectangle((x + 0.03, y + 0.05), 0.94, 0.9,
                                       color=BIND_COLOR.get(b, SLOT[6]), linewidth=0))
                text = b if b == "sensing" else f"{b}\nσ {r['sigma_ecc']:.2f}"
                ax.text(x + 0.5, y + 0.5, text, ha="center", va="center", fontsize=6.5,
                        color=BIND_TEXT.get(b, "#ffffff"))
            ax.set_xlim(0, len(rbers))
            ax.set_ylim(0, len(decs))
            ax.set_xticks([k + 0.5 for k in range(len(rbers))], [_pow10(v) for v in rbers])
            ax.set_yticks([k + 0.5 for k in range(len(decs))], [str(d) for d in decs])
            ax.tick_params(length=0)
            for s in ax.spines.values():
                s.set_visible(False)
            ax.set_title(f"{p}, t_dec {td:g} µs")
            if j == 0:
                ax.set_ylabel("decoders per die")
    fig.supxlabel("raw bit error rate", y=0.4 / fig.get_size_inches()[1], fontsize=9, color=INK2)
    order = [b for b in BIND_COLOR if b in used] + [b for b in used if b not in BIND_COLOR]
    handles = [Rectangle((0, 0), 1, 1, color=BIND_COLOR.get(b, SLOT[6])) for b in order]
    path = out / "binding_resource.png"
    _finish(fig, "What sets the token time: compute, then correct; β_p 0.5; K2 1T. "
                 "σ is the ECC slowdown of the expert part", path, handles, order, ncol=4)
    return path


def plot_all(results_dir: str | Path, out_dir: str | Path | None = None) -> list[Path]:
    res = load_results(results_dir)
    out = Path(out_dir or Path(results_dir) / "plots")
    out.mkdir(parents=True, exist_ok=True)
    made = [plot_tsweep(res, out), plot_layout(res, out), plot_ecc(res, out),
            plot_sigma_kappa(res, out), plot_binding(res, out)]
    return [p for p in made if p is not None]
