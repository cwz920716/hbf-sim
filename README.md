# hbf-sim

An event-driven simulator of computing in flash for MoE decode on edge devices: a 1T
model with Kimi K2's shape on a phone, a drone or a car, with the experts in pSLC flash
and a digital multiply-accumulate datapath beside each plane. It implements the approved
plan in [`docs/plan.md`](docs/plan.md); the arithmetic behind the plan and the results so
far are in [`docs/notes.md`](docs/notes.md).

**Status: version one, uncalibrated.** Every device figure is a placeholder or an
assumption (plan sections 3 and 7). Values that rest on an item still open in plan
section 7 are marked as placeholders in the configs and in every result row
(`hbf_sim/placeholders.py`).

**Recorded result:** under the plan's exit criteria (section 4) the claim is refuted (S3
and S4 fail) and stop condition X3 triggers, so the work stops at a write-up and does not go
on to the next phase. The write-up is [`docs/writeup.md`](docs/writeup.md). A revision of the
criteria, kept apart from the plan, is judged beside it
([`docs/criteria-r1.md`](docs/criteria-r1.md), `results/criteria_r1.md`).

**Exploration, not judged:** levers stacked toward a token ten times faster (lower `tR`, the
read-optimized die, more dies, DRAM INT4, placement P2 and speculative decoding, the last two
approximated with placeholders) are in section 8 of the write-up, in
[`docs/notes.md`](docs/notes.md) and in `results/speed_combos.md`. They go into the write-up
only; the plan's scope is unchanged.

**Phone at 20 ms per token (exploratory, not judged; in Chinese):** the fewest dies that bring
the phone to about 50 tokens per second, for K2 and K2-phone, with an expert cache in DRAM and the
earlier levers, are in [`docs/phone-20ms.md`](docs/phone-20ms.md) and `results/phone_target.md`
（手机每秒 50 个 token 的最省组合，中文）. The same doc covers the user's choice of the
standard K2 and how fast it runs within a phone's package and power limits, with sources
(`results/phone_package.md`).

## Use

Python 3.11 or later, NumPy; pytest for the tests and matplotlib for the plots.

    pip install -e ".[test,plot]"
    pytest                                     # gates 1 to 6 and the limiting cases
    python -m hbf_sim run --preset car --model k2 --transfer
    python -m hbf_sim run --preset drone --set rber=1e-4 ecc_variant=inorder
    python -m hbf_sim sweep --out results      # every file in configs/sweeps (a few minutes)
    python -m hbf_sim criteria results --out results/criteria.md
    python -m hbf_sim criteria results --revision 1 --out results/criteria_r1.md
    python -m hbf_sim plot results             # writes results/plots/*.png
    python -m hbf_sim numerics                 # the numerical check of gate 6, printed
    python -m hbf_sim explore --out results    # exploratory speed levers toward 10x (not judged)
    python -m hbf_sim phone-target --out results  # exploratory: fewest dies for 20 ms on the phone
    python -m hbf_sim phone-package --out results  # exploratory: K2 within the phone's package and power
    python -m hbf_sim ecc-phone --out results  # exploratory: phone K2 across RBER, ECC variant, decode latency, code strength
    python -m hbf_sim periphery-bitline results  # exploratory: periphery supply and bitline levers (needs phone_package.csv)
    python -m hbf_sim state-read --out results  # exploratory: read time by wordline/block state (HBFound), per-token expert count and bit width
    python -m hbf_sim prefill --out results     # exploratory: prefill and time to first token (TTFT) on the phone tier

`sweep --reduced` runs the small version of each sweep that CI runs.

## Layout

| Path | What it holds |
| --- | --- |
| `configs/dies/`, `configs/presets/`, `configs/defaults.toml` | die points, device presets and the plan's baselines, each value tagged |
| `configs/sweeps/` | one file per sweep: bases, grids, and a `[reduced]` version for CI |
| `hbf_sim/models.py` | K2, K2-phone and K3 shapes, weight formats, what each puts in flash |
| `hbf_sim/layout.py` | layouts L1, L2 and L3: pages per plane for the chosen experts |
| `hbf_sim/ecc.py` | the BCH-class code: error, uncorrectable and scale-hit probabilities |
| `hbf_sim/flash.py` | the event model of one MoE layer: sensing, latches, datapath, decoders, vector I/O |
| `hbf_sim/mainchip.py` | the main chip's DRAM-bound part |
| `hbf_sim/token.py` | one token: every layer, with the flash part from `flash.py` |
| `hbf_sim/transfer.py` | the transfer baseline: experts read over the flash interface |
| `hbf_sim/formulas.py` | the closed forms the gates check against |
| `hbf_sim/numerics.py` | gate 6: computing on raw data, then correcting |
| `hbf_sim/sweep.py`, `criteria.py`, `plots.py` | sweeps to CSV, the exit criteria, the plots |
| `hbf_sim/explore.py` | exploratory, not judged: speed levers stacked toward a 10x faster token, with placement P2 and speculative decoding approximated by placeholders |
| `hbf_sim/phone_target.py` | exploratory, not judged: the fewest dies for 20 ms per token on the phone, per scenario |
| `hbf_sim/phone_package.py` | exploratory, not judged: K2 within the phone's package die limit and a power floor, with cited values |
| `results/` | the version-one sweep results, the criteria reports (plan section 4; revision 1 beside it), the plots, and the exploratory speed combinations (`speed_combos.*`) |
