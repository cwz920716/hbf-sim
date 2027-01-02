"""Command line: ``python -m hbf_sim run | sweep | criteria | plot | numerics`` and the exploratory subcommands.

Every result is ``uncalibrated``: the device figures are placeholders or assumptions
(plan sections 3 and 7).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import CONFIG_DIR, make_config, presets
from .placeholders import mark


def _overrides(pairs: list[str]) -> dict:
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit(f"--set wants key=value, got {p!r}")
        k, v = p.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def cmd_run(a) -> int:
    from .token import run
    from .transfer import run_transfer
    cfg = make_config(a.preset, a.model, **_overrides(a.set))
    r = run(cfg, tokens=a.tokens, moe_layers=a.moe_layers).row()
    print(f"{cfg.preset}, {cfg.model}: {cfg.dies} {cfg.die_point.upper()} dies at fill "
          f"{cfg.fill:g}, {cfg.n_planes} planes; status {cfg.status}")
    print("placeholders: " + ", ".join(mark(k) for k in cfg.placeholders))
    keys = ["T_token_s", "tokens_per_s", "p50_s", "p99_s", "T_main_s", "T_io_s", "T_flash_s",
            "T_flash_formula_s", "rho", "W", "eta_max", "kappa", "dram_share",
            "pages_per_token", "decodes_per_token", "uncorrectable_per_token"]
    for k in keys:
        print(f"  {k:24s} {r[k]:.6g}")
    if a.transfer:
        x = run_transfer(cfg, tokens=1).row()
        print(f"  {'transfer T_token_s':24s} {x['xfer_T_token_s']:.6g}  "
              f"(interface {x['xfer_iface_GBps_used']:.3g} GB/s, Q {x['xfer_Q']})")
        print(f"  {'ratio vs transfer':24s} {x['xfer_T_token_s'] / r['T_token_s']:.3f}")
        print(f"  {'all in DRAM':24s} {x['all_in_dram_s']:.6g}")
    return 0


def cmd_sweep(a) -> int:
    from .sweep import load_sweep, run_sweep
    files = a.files or sorted(str(p) for p in (CONFIG_DIR / "sweeps").glob("*.toml"))
    out = Path(a.out)
    for f in files:
        spec = load_sweep(f, reduced=a.reduced)
        run_sweep(spec, out / f"{spec['name']}.csv", workers=a.workers)
    return 0


def cmd_criteria(a) -> int:
    from .criteria import report, report_r1
    text = report_r1(a.results) if a.revision == 1 else report(a.results)
    if a.out:
        Path(a.out).write_text(text)
    print(text)
    return 0


def cmd_explore(a) -> int:
    from .explore import explore
    rows = explore(a.out, tuple(a.presets), moe_layers=a.moe_layers, workers=a.workers,
                   reduced=a.reduced)
    print(f"{len(rows)} configurations; wrote {Path(a.out) / 'speed_combos.csv'} and "
          f"{Path(a.out) / 'speed_combos.md'}")
    return 0


def cmd_phone_target(a) -> int:
    from .phone_target import phone_target
    rows = phone_target(a.out, moe_layers=a.moe_layers, workers=a.workers, reduced=a.reduced)
    print(f"{len(rows)} scenarios; wrote {Path(a.out) / 'phone_target.csv'} and "
          f"{Path(a.out) / 'phone_target.md'}")
    return 0


def cmd_phone_package(a) -> int:
    from .phone_package import phone_package
    rows = phone_package(a.out, moe_layers=a.moe_layers, workers=a.workers, reduced=a.reduced)
    print(f"{len(rows)} cases; wrote {Path(a.out) / 'phone_package.csv'} and "
          f"{Path(a.out) / 'phone_package.md'}")
    return 0


def cmd_ecc_phone(a) -> int:
    from .ecc_phone import ecc_phone
    rows = ecc_phone(a.out, moe_layers=a.moe_layers, workers=a.workers, reduced=a.reduced)
    print(f"{len(rows)} cases; wrote {Path(a.out) / 'ecc_phone.csv'} and "
          f"{Path(a.out) / 'ecc_phone.md'}")
    return 0


def cmd_periphery_bitline(a) -> int:
    from .periphery_bitline import periphery_bitline
    rows = periphery_bitline(a.results, a.out)
    print(f"{len(rows)} rows; wrote {Path(a.out) / 'periphery_bitline.md'}")
    return 0


def cmd_route_20ms(a) -> int:
    from .route_20ms import route_20ms
    rows = route_20ms(a.out)
    print(f"{len(rows)} rows; wrote {Path(a.out) / 'route_20ms.md'}")
    return 0


def cmd_read_energy_stack(a) -> int:
    from .read_energy_stack import read_energy_stack
    rows = read_energy_stack(a.out)
    print(f"{len(rows)} rows; wrote {Path(a.out) / 'read_energy_stack.md'}")
    return 0


def cmd_plot(a) -> int:
    from .plots import plot_all
    for p in plot_all(a.results, a.out):
        print(p)
    return 0


def cmd_numerics(a) -> int:
    from .numerics import INT4, MXFP4, check
    for name, fmt in (("int4", INT4), ("mxfp4", MXFP4)):
        for rber in (1e-4, 1e-3, 5e-3):
            r = check(seed=a.seed, fmt=fmt, rber=rber)
            print(f"{name} RBER {rber:g}: {r.code_bit_errors} code and {r.scale_bit_errors} "
                  f"scale bit errors; compute-first error {r.err_matvec:.1e}, MLP "
                  f"{r.err_mlp_before_act:.1e} (corrections before SiLU), "
                  f"{r.err_mlp_through_act:.1e} (through); without corrections "
                  f"{r.err_no_corrections:.1e}; scales cleared first: {r.scales_cleared_before_use}")
    return 0


def cmd_read_disturb(a) -> int:
    from .read_disturb import night_table, phone_rows
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = phone_rows(str(Path(a.results) / "phone_package.csv"))
    (out / "read_disturb.md").write_text(night_table(rows))
    print(f"wrote {out / 'read_disturb.md'}")
    return 0


def cmd_llm_nand(a) -> int:
    from .llm_nand import llm_nand
    llm_nand(a.out, reduced=a.reduced)
    print(f"wrote {Path(a.out) / 'llm_nand.md'}")
    return 0


def cmd_state_read(a) -> int:
    from .state_read import state_read
    state_read(a.out, reduced=a.reduced)
    print(f"wrote {Path(a.out) / 'state_read.md'}")
    return 0


def cmd_prefill(a) -> int:
    from .prefill import prefill
    rows = prefill(a.out, reduced=a.reduced, moe_layers=a.moe_layers, workers=a.workers,
                   cache=a.cache)
    base = [r for r in rows if r["lever"] == "基准"]
    for r in sorted(base, key=lambda r: (r["prompt"], r["chunk"])):
        print(f"  prompt {r['prompt']:5d} chunk {r['chunk']:5d}: TTFT serial {r['T_serial_s']:.3g} s, "
              f"overlap {r['T_overlap_s']:.3g} s, with power (mid) {r['T_mid_s']:.3g} s")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hbf_sim", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="one configuration")
    r.add_argument("--preset", default="drone", choices=sorted(presets()))
    r.add_argument("--model", default="k2")
    r.add_argument("--tokens", type=int, default=1)
    r.add_argument("--moe-layers", type=int, default=None,
                   help="simulate this many MoE layers per token and scale (default: all)")
    r.add_argument("--transfer", action="store_true", help="also run the transfer baseline")
    r.add_argument("--set", nargs="*", metavar="KEY=VALUE", help="override any parameter")
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("sweep", help="run sweep files and write CSVs")
    s.add_argument("files", nargs="*", help="sweep TOML files (default: configs/sweeps/*)")
    s.add_argument("--reduced", action="store_true", help="the [reduced] version, for CI")
    s.add_argument("--out", default="results")
    s.add_argument("--workers", type=int, default=None)
    s.set_defaults(fn=cmd_sweep)

    c = sub.add_parser("criteria", help="judge the exit criteria from the CSVs")
    c.add_argument("results", nargs="?", default="results")
    c.add_argument("--out", default=None, help="also write the report here")
    c.add_argument("--revision", type=int, choices=(0, 1), default=0,
                   help="0: plan section 4 as written; 1: revision 1 beside it "
                        "(docs/criteria-r1.md)")
    c.set_defaults(fn=cmd_criteria)

    e = sub.add_parser("explore", help="exploratory: stacked speed levers toward 10x "
                                       "(placeholders, not judged)")
    e.add_argument("--out", default="results")
    e.add_argument("--presets", nargs="*", default=["phone", "drone", "car"],
                   choices=sorted(presets()))
    e.add_argument("--moe-layers", type=int, default=6,
                   help="MoE layers simulated per pass, scaled to all (default 6)")
    e.add_argument("--workers", type=int, default=None)
    e.add_argument("--reduced", action="store_true", help="two combinations only, for CI")
    e.set_defaults(fn=cmd_explore)

    t = sub.add_parser("phone-target", help="exploratory: fewest dies for 20 ms per token "
                                            "on the phone (placeholders, not judged)")
    t.add_argument("--out", default="results")
    t.add_argument("--moe-layers", type=int, default=6,
                   help="MoE layers simulated per pass, scaled to all (default 6)")
    t.add_argument("--workers", type=int, default=None)
    t.add_argument("--reduced", action="store_true", help="one scenario only, for CI")
    t.set_defaults(fn=cmd_phone_target)

    k = sub.add_parser("phone-package", help="exploratory: K2 within the phone's package and "
                                             "power limits (cited values, not judged)")
    k.add_argument("--out", default="results")
    k.add_argument("--moe-layers", type=int, default=6,
                   help="MoE layers simulated per pass, scaled to all (default 6)")
    k.add_argument("--workers", type=int, default=None)
    k.add_argument("--reduced", action="store_true", help="one case only, for CI")
    k.set_defaults(fn=cmd_phone_package)

    e = sub.add_parser("ecc-phone", help="exploratory: phone K2 token time and power across "
                                          "RBER, ECC variant, decode latency and code strength")
    e.add_argument("--out", default="results")
    e.add_argument("--moe-layers", type=int, default=6,
                   help="MoE layers simulated per pass, scaled to all (default 6)")
    e.add_argument("--workers", type=int, default=None)
    e.add_argument("--reduced", action="store_true", help="two cases only, for CI")
    e.set_defaults(fn=cmd_ecc_phone)

    d = sub.add_parser("read-disturb", help="exploratory: refresh only while charging, from the "
                                            "phone-package CSV (placeholders, not judged)")
    d.add_argument("results", nargs="?", default="results")
    d.add_argument("--out", default="results")
    d.set_defaults(fn=cmd_read_disturb)

    pb = sub.add_parser("periphery-bitline", help="exploratory: periphery supply and bitline levers "
                                                  "on the phone case, from the phone-package CSV")
    pb.add_argument("results", nargs="?", default="results")
    pb.add_argument("--out", default="results")
    pb.set_defaults(fn=cmd_periphery_bitline)
    rs = sub.add_parser("read-energy-stack", help="exploratory: read-energy cuts stacked on the "
                                                  "best mid-end case, sourced vs guessed")
    rs.add_argument("--out", default="results")
    rs.set_defaults(fn=cmd_read_energy_stack)
    r2 = sub.add_parser("route-20ms", help="exploratory: every change toward a 20 ms token at the "
                        "mid end, stacked")
    r2.add_argument("--out", default="results")
    r2.set_defaults(fn=cmd_route_20ms)
    q = sub.add_parser("llm-nand", help="exploratory: a NAND die made only for LLM inference, "
                                        "change by change (cited values and placeholders)")
    q.add_argument("--out", default="results")
    q.add_argument("--reduced", action="store_true", help="favourable baseline only, for CI")
    q.set_defaults(fn=cmd_llm_nand)
    q = sub.add_parser("state-read", help="exploratory: read time by wordline and block state "
                                          "(HBFound) and per-token expert count and bit width")
    q.add_argument("--out", default="results")
    q.add_argument("--reduced", action="store_true", help="few rows, favourable baseline, for CI")
    q.set_defaults(fn=cmd_state_read)
    q = sub.add_parser("prefill", help="exploratory: prefill and time to first token (TTFT) on "
                                       "the phone tier, by prompt length and chunk")
    q.add_argument("--out", default="results")
    q.add_argument("--reduced", action="store_true", help="one short prompt, for CI")
    q.add_argument("--moe-layers", type=int, default=2,
                   help="simulate this many MoE layers per chunk and scale")
    q.add_argument("--workers", type=int, default=None)
    q.add_argument("--cache", default=None,
                   help="pickle of finished flash jobs to reuse and extend (not for the repository)")
    q.set_defaults(fn=cmd_prefill)

    p = sub.add_parser("plot", help="draw the plots from the CSVs")
    p.add_argument("results", nargs="?", default="results")
    p.add_argument("--out", default=None, help="default: RESULTS/plots")
    p.set_defaults(fn=cmd_plot)

    n = sub.add_parser("numerics", help="the numerical check of gate 6, printed")
    n.add_argument("--seed", type=int, default=0)
    n.set_defaults(fn=cmd_numerics)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
