# hbf-sim: write-up of version one (compute in flash)

Written on 2026-12-13, at the user's request. Stop condition X3 has triggered, and plan section 4
then says to "write up what we have and do not proceed to Phase 4". This is that write-up. It
gives:

- the recorded result under the plan's criteria;
- revision 1 of the criteria, beside it;
- what X3 turns on;
- an exploration of how much faster a token could get.

**Everything here is uncalibrated.** Every device figure is a placeholder or an assumption (plan
sections 3 and 7), so the verdicts are about the model, not about real parts.

Nothing else changed for this write-up. The plan's criteria and scope, the simulator, the configs
and the results are as they were. The plan is [`plan.md`](plan.md). The session log, every
decision and the sources are in [`notes.md`](notes.md).

## In brief

- **The question.** Can a phone, a drone or a car decode a 1T-parameter MoE with Kimi K2's shape
  if the experts stay in flash run as pSLC, and the arithmetic is done digitally beside each
  plane, so that expert weights never leave the flash die?
- **The recorded result.** Under the plan's exit criteria as written, the claim is **refuted**:
  S3 and S4 fail, with gates 1 to 6 passing. Stop condition **X3 triggers**. X1, X2 and X4 do
  not.
- **Where it failed.** Both failures are in the cost of ECC (claim C).
  - **S3** fails at 6 of 213 points, all at a raw bit error rate (RBER) of 1e-3. There about 9%
    of pages hold a codeword the decoder cannot correct, and each such page is sensed again. The
    decoder load κ that S3 relies on does not count that.
  - **S4** fails on in-order checking, the design the claim is compared against. Decode latency,
    not decoder throughput, sets its cost. Compute-then-correct, the claimed design, stays within
    6% of κ.
- **Revision 1 of the criteria** was written after the results were known and is kept beside
  section 4. It counts the fallback in S3 and judges S4 on compute-then-correct only. Under it S1
  to S4 hold, and X3 still triggers. It awaits the user's decision and does not change the
  recorded result.
- **What holds under both versions.**
  - At each preset's baseline a token takes 430 ms on the phone, 307 ms on the drone and 153 ms
    on the car.
  - That is 7.8, 6.3 and 6.3 times faster than the transfer baseline at its best, which reads the
    experts over each device's flash interface.
  - The planes run within 4% to 9% of the sensing formula.
  - Striping each expert over all planes by output (layout L1) is the fastest layout.
  - Computing on raw data and correcting afterwards matches error-free weights within 1e-7.
- **What X3 turns on.** Two device figures have no public source for this use: latches per plane
  and decode time.
  - With one latch per plane, or with 10 µs per decode, S1 fails.
  - Public parts document two latches per plane, and with two S1 and S3 hold. So the latch flip
    lies below what parts have.
  - Decode time stays open. On-die ECC built in NAND logic today would take 10 µs or more per
    codeword of this plan's code. Controller logic is far faster. No figure is published for
    logic beside the planes.
- **Speed (exploration, not judged).** On paper, a token ten times faster than the baseline needs
  nearly every lever at once:
  - attention in flash (placement P2);
  - a 3 µs sense;
  - twice the dies;
  - INT4 weights in DRAM;
  - 13 decoders per die on the drone and the car;
  - in most cases, speculative decoding.

  With them the phone reaches 13.1 times and the drone 10.8. The car falls short at 9.1. These
  fastest points hold 1.2 to 2.3 TB of SLC. The exploration goes into the write-up only; the
  plan's scope is unchanged.
- **Next.** By the stop rule, no Phase 4. X3 says real device figures are needed first, and that
  more modeling would not help.

## 1. The claim

The plan (section 1) set out to support or refute this statement:

> Run a 1T-class MoE with Kimi K2's shape on a phone, a drone or a car. Keep the experts in flash
> run as pSLC, and do the arithmetic digitally in the CMOS beside each plane, so that expert
> weights never leave the flash die. Then:
>
> - **(A) Throughput.** The expert part of decode is set by how fast the planes sense pages, and
>   it is several times faster than moving the experts to the device's main chip.
> - **(B) Layout.** Striping every expert across all planes, split by output, keeps every plane
>   equally busy under any routing, with nothing summed across planes.
> - **(C) ECC and bit errors.** Computing first on the raw data and correcting afterwards gives
>   the same result as error-free data, and keeps ECC nearly free wherever the decoders keep up
>   with sensing. Beyond that, decoder throughput sets the cost.

The quantities the criteria use:

- **The sensing formula.** The expert part of a token takes about `f_active × T_sweep`.
  - `f_active` is the share of expert bytes active per token: 9 of 385 experts for K2, 2.34%.
  - `T_sweep` is the time one plane takes to sense everything it holds once.
- **ρ:** the simulated expert time over the formula.
- **η:** the busiest plane's pages over the mean, per layer.
- **`β_p`:** the arithmetic time per page over the sense time `tR`.
- **κ:** the share of a die's decoder time that errors use:

      κ = (planes per die × codewords per page × P(codeword has an error) × t_dec) / (decoders per die × tR)

- **σ_ecc:** the expert time with ECC over the same run without it.

## 2. What was built and what was run

**Simulator version one** (`hbf_sim/`) is written in Python, with NumPy and a standard-library
event queue. It has:

- an event model of one MoE layer on the flash side:
  - sensing, with a spread of `tR`;
  - latches per plane;
  - the datapath beside each plane;
  - decoders per die;
  - the uncorrectable fallback;
  - vector I/O to and from the main chip;
- the main chip's part, against DRAM bandwidth and a compute roofline: attention, the routers,
  the LM head and the KV cache, read from DRAM;
- the transfer baseline: the experts are read over the device's flash interface to the main chip,
  with prefetch and with routing known a layer ahead;
- five ECC designs:
  - none;
  - in-order checking with syndromes from the datapath's stream, the plan's comparison design;
  - in-order checking with a separate check engine, its best case;
  - compute-then-correct, the claimed design;
  - corrections pushed through SiLU;
- the numerical check of gate 6, on INT4 and MXFP4 weights.

**Runs:**

- 1,908 runs in eight sweeps, about 4 minutes on 4 cores. They are judged in
  `results/criteria.md` and `results/criteria_r1.md`, and plotted in `results/plots/`.
- 252 exploratory runs (section 8).
- 97 tests pass, gates 1 to 6 among them. CI runs the tests and reduced sweeps on every push.

**The baseline system.** Placement P1:

- The routed and shared experts sit in flash in INT4: 4.5 bits per weight with the scales.
- Attention, the routers, the layer-0 dense FFN and the LM head sit in DRAM in INT8.
- Layout L1 stripes every expert over all planes, split by output.
- ECC is compute-then-correct.

| Preset | Flash | Planes | Pages per plane per layer (`W`) | DRAM | Flash interface (transfer baseline) | RBER |
| --- | --- | --- | --- | --- | --- | --- |
| Phone | 9 QLC dies as pSLC, full | 54 | 252 | 75 GB/s, 16 GB | 4 GB/s | 1e-6 |
| Drone | 13 TLC dies as pSLC, full | 78 | 175 | 100 GB/s, 32 GB | 7 GB/s | 1e-5 |
| Car | 25 TLC dies as pSLC, half full | 150 | 91 | 250 GB/s, 64 GB | 14 GB/s | 1e-5 |

Shared by all three presets:

| Item | Value |
| --- | --- |
| Die | 6 planes, 16 KB pages |
| Sensing | `tR` 20 µs, with a spread (CV 0.2) |
| Latches | 3 per plane |
| Datapath | `β_p` 0.5 |
| Decoders | 2 per die, `t_dec` 2 µs |
| Code | BCH-class, 16 bits corrected per 1 KB codeword |
| Fallback | one more sense, then 50 µs in the controller |
| Vector I/O | 8 GB/s, 5 µs per transfer |
| Context | 8K tokens |

## 3. Results at baseline

The 1T model, whole tokens:

| Preset | Token | Tokens/s | DRAM part | Flash part | ρ | η | κ | Transfer baseline | Gain | All in DRAM |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phone | 430 ms | 2.33 | 113 ms (26%) | 316 ms | 1.044 | 1.011 | 0.04 | 3,364 ms | 7.8× | 291 ms |
| Drone | 307 ms | 3.26 | 85 ms (28%) | 221 ms | 1.058 | 1.017 | 0.39 | 1,926 ms | 6.3× | 219 ms |
| Car | 153 ms | 6.52 | 34 ms (22%) | 119 ms | 1.091 | 1.036 | 0.39 | 962 ms | 6.3× | 87 ms |

- **I/O and spread.** The vector I/O adds 0.7 ms per token. p99 is within 0.3% of p50, because
  each token averages the spread of `tR` over 60 layers.
- **The transfer baseline** is shown at its best: its fastest run over prefetch depth, queue depth
  and stream-through, with routing known a layer ahead.
  - It matches computing in flash only if its interface carries the planes' summed sensing
    bandwidth and streams through. That bandwidth is 44, 64 and 123 GB/s, 9 to 11 times the
    presets' interfaces.
  - It then takes 416, 294 and 143 ms.
- **The all-in-DRAM reference** keeps the whole model in DRAM.
  - No preset could hold it: the experts alone need about 572 GB, and the presets have 16 to
    64 GB of DRAM.
  - At baseline it is faster than computing in flash, because the planes sense less in total
    (44, 64 and 123 GB/s) than the DRAM delivers (75, 100 and 250 GB/s).
  - At `tR` 3 µs computing in flash is faster than it at every preset: 162, 175 and 84 ms.

![Tokens per second against T_sweep for the 1T model at each preset](../results/plots/tokens_vs_tsweep.png)

*Figure 1. Tokens per second against `T_sweep` for the 1T model. Dots: computing in flash with
`tR` swept. Circles: other die points and fills. Also shown: the transfer baseline at its best,
and the all-in-DRAM reference (dashed).*

Reported beside the criteria, not judged:

- K2-phone is the 1T model's per-layer shape with 15 layers (about 242B parameters).
- Kimi K3 runs under placement P1.

| Model and preset | Dies | Token | Flash part | DRAM share | ρ | Gain over the transfer baseline |
| --- | --- | --- | --- | --- | --- | --- |
| K2-phone on the phone, full fill | 2 QLC | 366 ms | 322 ms | 12% | 1.015 | 2.2× |
| K2-phone on the phone, half fill | 4 QLC | 206 ms | 162 ms | 21% | 1.023 | 3.9× |
| K3 on the car, full fill | 32 TLC | 402 ms | 224 ms | 44% | 1.092 | 5.8× |
| K3 on the car, half fill | 64 TLC | 294 ms | 116 ms | 60% | 1.132 | 7.9× |

One change at a time from each baseline, as token time in ms. These runs sample 6 of the 60 MoE
layers per token, so their baseline differs slightly from the table above.

| Change | Phone | Drone | Car |
| --- | --- | --- | --- |
| Baseline | 429 | 306 | 153 |
| `tR` 3 / 10 / 40 µs | 162 / 272 / 743 | 175 / 197 / 526 | 84 / 95 / 270 |
| Latches 1 / 2 / 5 | 589 / 431 / 425 | 438 / 309 / 302 | 224 / 156 / 149 |
| Half the planes may sense at once | 728 | 512 | 260 |
| `β_p` 1 / 2 | 435 / 735 | 311 / 519 | 157 / 268 |
| Shared experts in BF16 | 517 | 369 | 180 |
| DRAM weights in INT4 | 383 | 272 | 139 |
| Context 32K | 452 | 324 | 160 |
| Routing prediction | 429 | 306 | 153 |

### Against the plan's expectations

| The plan expected (section 1) | Version one found |
| --- | --- |
| (A) The spread of `tR` adds 3% to 6% to the expert part | ρ 1.044 and 1.058 on the phone and the drone. On the car 1.091: each plane senses fewer pages per layer (`W` 91), which leaves more imbalance (η 1.036) |
| (A) 6.5 to 8 times faster than the transfer baseline | 7.8 times on the phone; 6.3 on the drone and the car |
| (A) The DRAM part is about a quarter of the token | 26%, 28% and 22% |
| Token times of 418, 297 and 146 ms | 430, 307 and 153 ms (3% to 5% more) |
| (A) K2-phone on two dies: about 0.3 s per token in flash, about 2 times the transfer baseline | 322 ms, 2.2 times |
| (A) K3 on the car: about 0.39 s per token, 6 times; the DRAM part about half the token, 62% at half fill | 402 ms, 5.8 times; 44%, and 60% at half fill |
| (B) Against L1, L2 with on-die sums adds 6 to 33 ms; without them, 36 to 198 ms. L3 is 2.6 to 5 times slower | 11, 11 and 30 ms; 55, 85 and 187 ms. L3 is 2.05 to 3.82 times slower |
| (C) ECC costs little where κ ≤ 1. Above that, decoder throughput sets the cost, whatever the order of checking and computing | Compute-then-correct: as expected, except where many pages need the fallback (RBER 1e-3). In-order checking: latency, not throughput, sets its cost (section 4) |
| (C) Computing first beats in-order checking only where in-order stalls exceed the datapath's slack | Yes. At the baselines all designs are within 0.6% of one another |
| The shared experts in BF16 add about 20% to the token | 18% to 21% |

## 4. The recorded result: plan section 4 as written

How section 4 judges:

- The criteria judge the 1T model.
- The gates must pass first.
- The claim is supported if S1 to S4 all hold. It is refuted if any of them fails with gates 1
  to 5 passing.
- Any of X1 to X4 stops the work: "write up what we have and do not proceed to Phase 4".

| Item | Verdict | Numbers |
| --- | --- | --- |
| Gates 1 to 6 | pass | Gate 6: computing on raw data and then correcting matches error-free weights within 2e-8 for a matrix-vector product and 9e-8 for the whole MLP. Every flipped scale bit is caught before its scale is applied |
| S1: sensing sets the time, and it pays off | holds | ρ 1.044, 1.058, 1.091 (≤ 1.15). 7.8, 6.3 and 6.3 times the transfer baseline (≥ 3) |
| S2: L1 keeps the planes balanced, and is fastest | holds | η 1.01 to 1.04 per layer on average at every routing popularity (≤ 1.05). L1 is faster than L2 and L3 at every preset |
| S3: ECC is cheap where the decoders keep up | **fails** | 6 of 213 compute-first points with κ ≤ 0.5 are above 1.05 (worst 1.181), all at RBER 1e-3 |
| S4: decoder throughput sets the ECC cost | **fails** | In-order checking: 21 of 138 points with κ ≥ 2 are outside ±25% of κ (−29% to +104%). Compute-first: −5.1% to +5.7% |
| X1: computing first adds nothing | does not trigger | In-order checking and compute-first differ by more than 2% at 156 of 417 grid points |
| X2: flash is not the limit | does not trigger | The DRAM part is 26%, 28% and 22% of the token |
| X3: the conclusion rests on an unknown | **triggers** | S1 and S3 flip across latches per plane; S1 flips across `t_dec` (section 6) |
| X4: the simulator adds nothing | does not trigger | 73 of 1,830 runs are within 2% of the closed form; the largest departure is +427% |
| **Claim** | **refuted** as worded | S3 and S4 fail |
| **Next** | write-up; no Phase 4 | X3 |

Section 4 adds: "That outcome is recorded as the result. The plan is not adjusted after the fact."

### Why S3 fails

κ counts decoder time only, as the plan defines it.

- At RBER 1e-3 a code that corrects 16 bits leaves about 9% of pages with an uncorrectable
  codeword. Each such page is sensed again and then waits 50 µs for the controller.
- σ_ecc then reaches 1.13 to 1.18 at κ = 0.3.
- At RBER 1e-4 and below, the worst σ_ecc with κ ≤ 0.5 is 1.025.

### Why S4 fails

In-order checking stalls the datapath for each codeword with errors. Its cost follows decode
latency, not decoder throughput. 21 of its 138 points fall outside ±25% of κ:

- **12 above, with slow decoding** (`t_dec` 10 µs, 8 decoders per die). Each codeword with errors
  holds the datapath for a whole decode.
- **6 above, where most pages take the fallback** (2 KB codewords at RBER 1e-3). The datapath
  waits out each extra sense and the controller.
- **3 below** (512 B codewords with `t` 8, at RBER 1e-3). In-order checking stops decoding a page
  at its first uncorrectable codeword, so the decoders do less than κ counts.

S4 asks this of both designs. Compute-then-correct meets it at every point.

### X1 depends on its reading

- **As written** (every grid point, against in-order checking with syndromes from the stream),
  X1 does not trigger. In-order checking is up to 138% slower in the expert part (phone, RBER
  1e-3, `β_p` 1) and up to 28% faster.
- **At the baselines only,** X1 would trigger: the designs differ by 0.1% or less.
- **Against a separate check engine,** computing first gains time only at RBER 1e-3, and only some
  of it:
  - At RBER 1e-5 and 1e-4 the engine is up to 3.5% faster than compute-first, because
    compute-first holds its latches until its decodes end.
  - At RBER 1e-3 it ranges from 4% faster to 23% slower.

So if in-order checking can afford a second read path from the latches, computing first buys
little time. Its case then rests on that hardware, whose area version one does not model.

### What the failures are about

- Both failures are on the cost side of claim (C). No run contradicts claim (A), or the
  exactness part of claim (C).
- Claim (B) holds on the mean per layer, the reading S2 uses. The plan does not name a statistic
  over layers. On the busiest of 120 layers, η reaches 1.074 at the car.
- The two causes, the fallback at RBER 1e-3 and in-order checking's latency, were not in the
  plan's estimates. The plan's rule is to record the outcome, not to adjust the criteria after
  the fact. So revision 1 (next section) sits beside section 4 and does not replace it.

## 5. Revision 1 of the criteria, beside it

Revision 1 ([`criteria-r1.md`](criteria-r1.md)) was written on 2026-12-13, after the results
were known. It is judged beside section 4 on the same runs (`results/criteria_r1.md`). It
changes three items, and nothing in the simulator, the parameters or the sweeps:

- **S3'** counts the fallback in its load estimate: `κ' = κ + κ_fb`, with
  `κ_fb = f_fb × (1 + t_ctrl / tR)`.
  - `f_fb` is the share of pages that hold an uncorrectable codeword, in closed form from the
    code model.
  - At RBER 1e-3 it is 9.2% estimated, against 9.0% measured.
- **S4'** judges compute-then-correct only. In-order checking is reported.
- **X3'** uses S3'.

| Criterion | Section 4, as written | Revision 1 |
| --- | --- | --- |
| S1, S2 | hold | hold (unchanged) |
| S3 / S3' | **fails**: 6 of 213 points above 1.05 | holds: 0 of 207 points above 1.05; worst σ_ecc 1.025 |
| S4 / S4' | **fails**: in-order, 21 of 138 points outside ±25% | holds: compute-first, −5.1% to +5.7% at 138 points |
| X1, X2, X4 | do not trigger | do not trigger (unchanged) |
| X3 / X3' | **triggers** | **triggers**: S1 and S3' across latches, S1 across `t_dec` |
| Claim | **refuted** as worded | supported under revision 1 |
| Stop rule | applies | applies |

What to weigh before deciding on it:

- **It was chosen knowing the results.** S3' drops exactly the six points where S3 failed, and
  S4' drops the design that failed S4. That is why it stays beside section 4 and does not replace
  it.
- **It holds only with a conservative count.**
  - κ_fb counts 3.5 `tR` per re-read page.
  - The runs spend 1.4 to 2.0 `tR` per re-read page, because the latches hide part of the
    controller's time.
  - Counting the extra sense alone (1 `tR`), S3' fails at the same six points.
- **S2's statistic is still open.** On the busiest layer S2 fails at the car under both versions.
- **X3 triggers under both**, so the stop rule applies either way.

![σ_ecc against κ at every ECC grid point, for each ECC design](../results/plots/sigma_vs_kappa.png)

*Figure 2. σ_ecc against κ at every ECC grid point of the 1T model, for each ECC design. S3
judges κ ≤ 0.5 and S4 judges κ ≥ 2. The dotted lines are κ ± 25%. Compute-then-correct's
points above 1 near κ = 0.3 are the fallback at RBER 1e-3. In-order checking (left) scatters
above κ.*

## 6. What X3 turns on: latches per plane and decode time

X3 asks whether S1 or S3 flips across the plausible range of the least-supported parameters. They
flip across two of the three:

| Parameter | Value | S1 | S3 |
| --- | --- | --- | --- |
| Latches per plane | 1 | **fails**: ρ 1.57 to 1.74; 4.3 to 5.7 times the transfer baseline | **fails**: worst σ_ecc 1.067 |
| | 2, 3, 5 | holds: ρ at most 1.11 | holds |
| Decode time `t_dec` | 0.5, 2 µs | holds | holds |
| | 10 µs | **fails** on the drone and the car: ρ 2.13 and 2.23 (3.6 and 3.5 times) | holds |
| Decoders per die | 1 to 8 | holds | holds |

- **One latch.** A plane cannot sense its next page while the datapath works on the last one.
- **A 10 µs decoder.** It puts the drone and the car at κ = 1.9, so the decoders, not sensing,
  set the pace.

**Public figures.** The sources, their links and how far to trust them are in `notes.md`,
entry "2026-12-13 (later)".

- **Latches.**
  - Parts with cache read document a sense latch and a cache latch per plane, which is L = 2
    here. Source: Flash-Cosmos (MICRO 2022), citing Micron, Samsung and Toshiba datasheets.
    Credibility: high.
  - TLC and QLC dies also hold a data latch per bit for programming: three in TLC, four or more
    in QLC. They sit idle in pSLC reads. Sources: the same paper in passing (medium), and patents
    (low-medium).
  - But no public command senses pages into those latches. The commands that control them are
    proprietary.
- **Decode time.**
  - **On-die ECC built in NAND logic is slow.**
    - Micron's SPI NAND reads a page in at most 25 µs with ECC off. With it on, a 2 KB page
      takes at most 70 µs and a 4 KB page at most 115 µs.
    - Kioxia's BENAND has a `tR` of 40 µs typical and 120 µs max.
    - These are datasheets seen through search excerpts (medium credibility).
    - Built the same way, a decoder for this plan's stronger code would take 10 µs or more per
      codeword. That is my inference.
  - **Controller logic is far faster.** LDPC decoders for SSD controllers pass 8 to 39 Gb/s,
    which is 0.2 to 1 µs of decoder time per KB. Source: peer-reviewed abstracts (medium).
  - **Nothing found for logic beside the planes.** No decode latency was found for logic in CMOS
    under or bonded to a 3D NAND array, which is what `t_dec` = 2 µs assumes.

What this means:

- **Latches.** If the latch range starts at 2, as every part with cache read has, S1 and S3 hold
  at every latch count. X3 then rests on `t_dec` alone (sensitivity lines in
  `results/criteria_r1.md`).
- **Decode time.** `t_dec` turns on which logic the planes get.
  - A vendor figure would settle it.
  - So would a design choice. By the closed form, κ scales with `t_dec` / decoders per die, so
    five times the decoders would offset a decoder five times slower. Their area is not modeled.
- **X3's own text applies.** "Real device figures are needed first, and more modeling would not
  help."

## 7. Other findings

1. **Gate 3's closed form needs both phases at `β_p` = 1.**
   - The plan's form is the busiest plane's pages × `tR`, plus one page of arithmetic. It holds
     for `β_p` < 1.
   - At `β_p` = 1 the datapath has no slack, and the busiest planes of the two phases add.
   - The test uses that form. The plan's wording is an open item.
2. **Faster sensing needs more decoders.** κ scales with 1/`tR`.
   - At `tR` 3 µs the drone and the car reach κ = 2.6 and are decoder-bound (ρ 2.9 and 3.0).
   - The read-optimized die (16 planes, 5 µs) sits at κ = 1.0.
3. **Sensing sets the time until κ passes about 1.**
   - At `t_dec` 2 µs the decoders set it from RBER 1e-4 with up to 4 decoders per die, and from
     1e-3 with 8.
   - At 10 µs they set it from RBER 1e-5, with up to 2 decoders per die on the phone and up to 4
     on the drone and the car.
4. **Page granularity sets L1's imbalance.**
   - Every plane holds K or K+1 pages of each expert slice. Which planes hold the extra page is
     fixed at install.
   - η per layer averages 1.011 on the phone (`W` 252) and 1.036 on the car (`W` 91).
   - Routing popularity does not change it.
5. **Routing prediction adds nothing with 3 latches.** The shared expert's pages fill the latches
   while the main chip works.
6. **INT4 groups of 128 save 8% of flash but no time.** Fewer dies hold the model, so each plane
   senses about as much per token.
7. **Clustered errors cost little.** With 10 times the RBER on 10% of pages, σ_ecc stays at 1.009
   or less at RBER 1e-5.
8. **Corrections through SiLU never needed a fix-up.** Every correction landed before `h` left
   the planes. This design runs within a few percent of compute-first.
9. **Batch-1 latency hardly varies.** p99 is within 0.3% of p50.

## 8. Exploration: toward a token ten times faster (not judged)

**Status.**

- After the result, the user asked whether decode could be an order of magnitude faster, and then
  for a sweep that stacks single changes.
- What follows feeds no criterion and does not change the recorded result.
- The user decided that it goes into this write-up only. Placement P2, low-`tR` dies and
  speculative decoding stay outside the plan's scope (plan section 5), and no low-`tR` die point
  is added (`notes.md`, D57).
- Every lever's value is a placeholder (`SPEED_PLACEHOLDERS` in `hbf_sim/explore.py`).

10× means 42.9 ms on the phone, 30.6 ms on the drone and 15.3 ms on the car. The baselines in
these runs are 428.8, 306.3 and 153.1 ms.

**The runs.**

- Each lever is set to one value.
- All 64 combinations run on each preset.
- Single changes then run around each preset's fastest combinations.
- 252 runs in all.

**The levers:**

| Lever | Setting |
| --- | --- |
| Lower `tR` | 3 µs, from 20 µs. Decoders per die rise to hold κ at or below 0.4, and the datapath keeps pace (`t_mac` = `β_p` × `tR`) |
| Read-optimized die | 16 planes, 4 KB pages, `tR` 5 µs, 32 GB of SLC per die |
| More dies | twice the dies, at half the fill |
| DRAM weights in INT4 | 4.5 bits per weight instead of 8 |
| Placement P2 | The attention projections, the layer-0 FFN and the LM head move to flash at INT4 (4.35 GB more) and are computed beside the planes. Each MLA layer becomes five dense passes. The attention core, the norms and the routers stay on the main chip |
| Speculative decoding | 4 positions per pass, acceptance 0.8 per draft token, free drafts. Each pass senses the union of the positions' experts once |

**Each lever alone**, as a multiple of the baseline:

| Lever alone | Phone | Drone | Car |
| --- | --- | --- | --- |
| `tR` 3 µs | 2.65 | 2.56 | 2.86 |
| Read-optimized die | 2.38 | 2.02 | 2.22 |
| Twice the dies | 1.52 | 1.50 | 1.58 |
| DRAM INT4 | 1.12 | 1.13 | 1.10 |
| Speculative decoding | 1.03 | 1.05 | 1.01 |
| P2 | 0.98 | 0.98 | 0.91 |

**The fastest combinations**, in ms per token. Main chip is the DRAM part. Flash is sensing and
arithmetic on the planes. I/O is the vectors between the main chip and the dies.

| Preset | Combination | ms | × | Main chip | Flash | I/O | Dies × planes | SLC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phone | `tR` 3 µs, read-optimized die, 2× dies, DRAM INT4, P2, speculative | 32.8 | 13.1 | 3.0 | 26.3 | 3.4 | 34 × 16 | 1.17 TB |
| Phone | the same without speculative decoding | 41.3 | 10.4 | 9.0 | 27.4 | 4.9 | 34 × 16 | 1.17 TB |
| Phone | the fastest without more dies | 57.6 | 7.4 | 3.0 | 51.2 | 3.4 | 17 × 16 | 0.58 TB |
| Drone | `tR` 3 µs, 2× dies, DRAM INT4, P2, speculative | 28.4 | 10.8 | 2.3 | 22.6 | 3.4 | 26 × 6 | 1.19 TB |
| Drone | the same without speculative decoding | 35.9 | 8.5 | 6.7 | 24.1 | 5.0 | 26 × 6 | 1.19 TB |
| Drone | the fastest without more dies | 49.4 | 6.2 | 2.3 | 43.7 | 3.4 | 13 × 6 | 0.60 TB |
| Car | `tR` 3 µs, 2× dies, DRAM INT4, P2, speculative | 16.8 | 9.1 | 0.9 | 12.4 | 3.5 | 51 × 6 | 2.34 TB |
| Car | the same without speculative decoding | 21.6 | 7.1 | 2.7 | 13.8 | 5.1 | 51 × 6 | 2.34 TB |
| Car | the fastest without more dies | 27.0 | 5.7 | 0.9 | 22.6 | 3.4 | 26 × 6 | 1.19 TB |

**One change around each preset's fastest combination**, as a multiple of the baseline:

| Change | Phone | Drone | Car |
| --- | --- | --- | --- |
| None: the fastest combination as run | 13.1 | 10.8 | 9.1 |
| Four times the dies instead of two | 21.1 | 16.8 | 13.4 |
| Zipf routing, s = 1, as a stand-in for routing locality | 15.2 | 12.4 | 10.4 |
| Vector I/O at 32 GB/s | 13.9 | 11.6 | 10.4 |
| A 0.5 GB draft model, read from DRAM per draft token | 10.8 | 9.2 | 8.1 |
| Acceptance 0.6 | 9.7 | 8.0 | 6.7 |
| `tR` 5 µs | 8.6 | 7.2 | 6.3 |
| 2 decoders per die | 13.1 | 4.7 | 4.2 |
| `tR` 10 µs | 4.6 | 3.9 | 3.5 |

What the runs say:

1. **No single lever comes near 10×.** The strongest, `tR` 3 µs, gives 2.6 to 2.9 times.
2. **The DRAM part caps every combination that leaves it in place.**
   - P1's main-chip part alone (113, 85 and 34 ms) limits the speedup to 3.8, 3.6 and 4.5 times.
   - With DRAM INT4 the caps are 6.4, 6.1 and 7.6 times.
   - Every run that reached 10× had P2.
3. **P2 pays only once the planes are fast.** Alone it is slower, because the baseline planes
   sense less than the DRAM delivers. Under P2 the KV cache is most of what is left in DRAM.
4. **Speculative decoding hardly helps the expert part under independent routing.**
   - Four positions sense about 3.5 times the expert pages of one. That cancels the 2.95 tokens a
     pass yields.
   - It pays for what is read once per pass (DRAM, attention, the LM head and the I/O latency):
     1.26 to 1.29 times on top of the other levers.
   - How often K2's real routing repeats experts across neighbouring tokens would decide how much
     more it gives.
5. **Where 10× is reached.**
   - The phone and the drone reach it with their fastest combinations: all six levers on the
     phone, all but the read-optimized die on the drone.
   - Without speculative decoding, only the most flash reaches it: 34 or more read-optimized
     dies on the phone (10.4×); on the drone, 51 TLC dies (12.0×) or twice the planes per die
     (12.2×).
   - The car reaches 9.1×. It needs one more of:
     - four times the dies, or twice the planes per die (13.4×);
     - routing locality (10.4×);
     - vector I/O at 32 GB/s (10.4×).
6. **What 10× takes from the device**, at the fastest points:
   - **Plane bandwidth.** About 0.7 TB/s on the phone and 1.1 TB/s on the drone, 16 and 17 times
     the baselines'. More than 3.3 TB/s on the car. These are my estimates from the runs.
   - **Decoders.** 13 per die on the drone and the car at `tR` 3 µs.
   - **Datapath.** 6.7 times as fast, and as wide as the positions per pass.
   - **SLC.** 1.17 to 2.34 TB on the phone and the drone, and 2.34 to 4.63 TB on the car: two to
     four times the baselines'. The phone's baseline already needs 572 GB of pSLC, more than
     phones carry.
   - **Speculative decoding's inputs are optimistic.** At acceptance 0.6 no preset stays at 10×.
     With a 0.5 GB draft model only the phone does.

Area, power and cost are not modeled (plan section 5). On the model, then, 10× is reachable on
the phone and the drone, but only with nearly every lever at once. Each lever is a new hardware or
model assumption, and the device needs two to four times the flash the baseline already does.

## 9. Limits of version one

- **Uncalibrated.** No preset rests on a cited part. The die figures, latches, decoders, `t_dec`,
  the fallback and the I/O are assumptions.
- **Synthetic routing.** Uniform and Zipf-like popularity. Measured K2 routing was not available.
- **One code family.** Hard-decision BCH-class decoding. LDPC and soft decoding are left for
  version two.
- **Decode at batch 1 only.** No batching or scheduling. Prefill and time to first token were
  added later as an exploratory module (`docs/prefill.md`, `python -m hbf_sim prefill`).
- **No energy, area or cost.** Event counts per token are reported but not turned into joules.
  On the phone a token has:
  - 826k pages sensed;
  - 111k decodes;
  - 23.8G weights through the MAC arrays;
  - 8.5 GB read from DRAM;
  - 6.1 MB over the flash I/O.
- **No model quality.** The INT4 and INT8 formats, and the exploration's INT4 attention, are not
  checked against the real weights.
- **Sampling.** Most sweeps simulate 4 or 6 of the 60 MoE layers per token and scale them, with
  one seed. The baseline and layout sweeps run whole tokens.
- **Readings.** Where the plan is silent, version one chose a reading:
  - S2's statistic;
  - X1's scope;
  - the transfer baseline's best case;
  - gate 3's form at `β_p` = 1.

  Each is listed in `results/criteria.md` and is open for the user.

## 10. Decisions open for the user

1. **Revision 1:** accept it for later versions, reject it, or amend it. For example, κ_fb could
   count the extra sense alone, with a separate threshold on `f_fb`.
2. **X3's ranges:**
   - Should the latch range start at 2?
   - Should the decoders be assumed to use NAND logic (10 µs or more) or bonded logic CMOS (about
     1 µs)?
   - Or should decoders per die scale with `t_dec`?
3. **S2's statistic:** the mean per layer, where S2 holds, or the busiest layer, where it fails at
   the car.
4. **X1:**
   - Is it judged at every grid point, where it does not trigger, or at the baselines, where it
     does?
   - Is it judged against in-order checking with syndromes from the stream, or against a separate
     check engine?
5. **Gate 3's form** at `β_p` = 1.
6. **Plan section 7's open items:**
   - real parts for the presets;
   - K2-phone's depth;
   - whether the criteria judge K2-phone and K3;
   - the shared experts in BF16;
   - a robot preset;
   - K3's fill;
   - placement P3.
7. **The new values of D42:**
   - the main chip's TOPS;
   - the embedding read;
   - the fallback model;
   - the L2 partial-sum width;
   - the KDA state traffic.
8. **Device limits:** how many dies, or how much SLC, per preset? Should the phone's target become
   K2-phone?
9. **Speculative decoding's assumptions** (acceptance, the source of drafts), for the account in
   section 8.
10. **Sources:** are excerpt-level sources enough? Or should the full texts (arXiv, IEEE Xplore,
    the datasheets) be checked?

## 11. Next step

By the stop rule the work does not go on to Phase 4. X3 names what would have to come first:
real device figures for latches per plane and for decode time beside the planes. In its words,
"more modeling would not help".

The user decides whether to seek those figures, to adopt revision 1, or to revise the plan's
scope. Until then the plan, the simulator and the results stay as they are.

## Files and commands

| What | Where |
| --- | --- |
| The plan, with the criteria (section 4) and the scope (section 5) | [`docs/plan.md`](plan.md) |
| Revision 1 of the criteria | [`docs/criteria-r1.md`](criteria-r1.md) |
| Session log, decisions and sources | [`docs/notes.md`](notes.md) |
| Criteria report under section 4 | [`results/criteria.md`](../results/criteria.md) |
| Section 4 and revision 1 side by side | [`results/criteria_r1.md`](../results/criteria_r1.md) |
| Version-one runs | `results/{baseline,sensing,layout,ecc,variants,transfer,models,x3}.csv` |
| Plots | `results/plots/` |
| The speed exploration | [`results/speed_combos.md`](../results/speed_combos.md), `results/speed_combos.csv`, `hbf_sim/explore.py` |

Runs are seeded (seed 1).

    pytest                                     # gates 1 to 6 and the limiting cases
    python -m hbf_sim sweep --out results      # the eight sweeps, a few minutes
    python -m hbf_sim criteria results --out results/criteria.md
    python -m hbf_sim criteria results --revision 1 --out results/criteria_r1.md
    python -m hbf_sim explore --out results    # the speed exploration, about 1.5 minutes on 4 cores
