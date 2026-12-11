# hbf-sim: Phase 1 plan

Status: **DRAFT, awaiting approval.** No simulator code is written until this plan is approved.
Section 7 (the edge configuration, added 2026-12-11) is part of the same draft and awaits the
same approval.

Source: the survey doc *High Bandwidth Flash for LLM Inference: Survey and Open Gaps*
(as of 2026-11-09). Section and table names below refer to that doc. Section 7 comes from a
direction given on 2026-12-11; none of its figures come from the survey.

Sections 1 to 6 describe the datacenter configuration: HBF stacks beside one accelerator.
Section 7 adds an edge configuration (phone, drone, car) in which the arithmetic moves into the
flash. Where the two differ, section 7 governs the edge runs.

## 1. The claim

> For LLM decode with weights stored in HBF, prefetch with double buffering hides flash read
> latency whenever the lookahead time is at least the read latency plus the transfer time:
>
>     T_look >= tR + S / B
>
> where `tR` is the flash sensing latency, `S` is the bytes needed for the next unit of work
> (a layer, or a set of experts), and `B` is the effective read bandwidth.
> Dense models meet this easily. MoE models break it, because the experts to load are known
> only once the router runs, unless routing is predicted early enough and accurately enough.

The prototype must **support or refute** this statement. There are two parts:

- **(A) Dense:** with prefetch on, throughput is within a small margin of the all-in-fast-memory
  upper baseline everywhere the inequality holds. It falls off where the inequality fails.
- **(B) MoE:** if routing is known only at the layer itself, `T_look` collapses to the gate's
  compute time and the inequality fails across most of the published `tR` range. Predicting
  routing `L` layers ahead with accuracy `p` restores it, and the map shows which `(L, p)` are
  enough.

### Dimensionless form (axes of the break-even map)

| Ratio | Definition | Meaning |
| --- | --- | --- |
| Lookahead ratio `λ` | `T_look / (tR + S/B)` | `λ >= 1` means latency can be hidden |
| Bandwidth ratio `β` | `(S/B) / T_compute` | `β <= 1` means flash can keep up in steady state |
| Slowdown `σ` | `T_step / T_step(all-resident)` | the outcome; 1.0 is perfect |

The expected result is `σ ≈ 1` in the region `λ >= 1, β <= 1`, `σ ≈ β` where `λ >= 1, β > 1`,
and a latency penalty that grows with `(1 - λ)` where `λ < 1`. The simulator exists to check
this expected result, and to find where queueing, page granularity and finite parallelism make
the real boundary differ from the formula.

## 2. Model parameters

All flash parameters are **uncalibrated**: no HBF silicon exists, and every published figure is a
spec target or a simulation assumption. Every config file and plot will carry an `uncalibrated`
label until Phase 4 replaces a value with a measurement.

| Parameter | Baseline value | Sweep range | Source | Status |
| --- | --- | --- | --- | --- |
| Stack capacity | 512 GB | fixed (checks the model fits only; not used in timing) | Spec table; Ma and Patterson Table 3 | uncalibrated |
| Read bandwidth per stack `B` | 1.6 TB/s (1,638 GB/s) | 0.4, 1.6, 3.0 TB/s (the three spec grades) | Ma and Patterson Table 3; spec bandwidth grades | uncalibrated |
| Read latency `tR` | 10 µs | 1, 3, 10, 30 µs, plus 100 µs as a stress point | Device characteristics (tR of about 1 to 30 µs, DASH); Table 3 ("1,000s" ns) | uncalibrated |
| Read latency distribution | lognormal around `tR`, CV 0.2 | CV 0 (fixed), 0.2, 0.5 | none published; my assumption | uncalibrated, assumption |
| Page size (read granularity) | 4,096 B | 4 KB, 16 KB | Ma and Patterson Table 3 (bytes per read) | uncalibrated |
| Max outstanding page reads `Q` | `ceil(B * tR / page)` (just enough for full bandwidth) | 0.25x, 1x, 4x that value | none published; derived from Little's law | uncalibrated, assumption |
| Fast memory (HBM) bandwidth | 1.6 TB/s | fixed | Ma and Patterson Table 3 (HBM4) | uncalibrated |
| Prefetch depth `d` | 1 unit (double buffering) | 0 (off), 1, 2, 4 | design variable | n/a |

Notes:

- The survey's **Caveats** section records that papers use 1.6 TB/s while the spec grades span
  0.4 to 3.0 TB/s. That is why bandwidth is swept, not fixed.
- `Q` is the parameter most likely to move results and the least supported by sources. Reaching
  1.6 TB/s with `tR` = 10 µs and 4 KB pages needs about 3,900 page reads in flight. If the
  conclusion flips across the `Q` sweep, that is a finding, and it triggers a stop rule (section 3).
- **Workload shapes** are synthetic and parametric. A model is described by its layer count,
  bytes per layer (dense), and for MoE the expert count `E`, active experts `k`, bytes per expert,
  and the gate/attention time before the experts run. Compute time per layer is set by a roofline:
  `max(FLOPs / peak, bytes / B_fast)`. The reference shapes (one dense ~70B-class, one large
  fine-grained MoE) will be taken from the published model configs and cited in `docs/notes.md`
  before they are used. They are not filled in from memory here.

## 3. Exit criteria

The thresholds are proposed and need approval. The 10% and 20% figures are my choice, not taken
from any paper.

**Validity gates.** All must pass before any sweep result is trusted:

1. `tR = 0` with flash bandwidth equal to HBM bandwidth matches the all-resident baseline within 1%.
2. Prefetch off matches the closed-form on-demand time `Σ (tR + S/B + T_compute)` within 1%.
3. With latency CV = 0 and large `Q`, the simulated break-even boundary sits at `λ = 1` within
   one sweep step.

**Success: the claim is supported if all three hold.**

- **S1 (dense).** At the baseline parameters with prefetch depth >= 1, `σ <= 1.10` at every grid
  point with `λ >= 1` and `β <= 1`. Prefetch off is measurably worse (`σ >= 1.10`) at `tR >= 10 µs`.
- **S2 (MoE, no prediction).** With routing known only at the layer, `σ >= 1.20` for `tR >= 10 µs`
  at the baseline bandwidth.
- **S3 (MoE, prediction).** Some reachable `(L, p)`, with `L` = 1 to 2 layers ahead and `p <= 0.9`,
  brings `σ <= 1.10`. The map shows the boundary.

**Stop: write up what we have and do not proceed to Phase 4 if any of these hold.**

- **X1 (no problem to solve).** MoE with no routing prediction already gives `σ < 1.05` across the
  whole published `tR` and bandwidth range. Latency does not matter, and the gap is closed.
- **X2 (conclusion rests on an unknown).** S2 or S3 flips between true and false across the
  plausible `Q` or latency-distribution range. We would need real device numbers first, and
  building more model would not help.
- **X3 (simulator adds nothing).** Results match the closed-form expression everywhere to within
  2%. The result is then a formula and a plot, not a simulator, and GPU calibration is not
  worth doing.

The claim is **refuted** if S1 fails with the validity gates passing, or if S2 fails while X1 does
not apply. That outcome is recorded as the result. The plan is not adjusted after the fact.

## 4. Scope of version one

**In:**

- Decode phase only, one accelerator, one or more HBF stacks treated as one bandwidth pool.
- Weights in HBF. Everything mutable (KV cache, activations) is assumed to be in fast memory,
  with no cost charged. (The edge runs charge KV-cache reads; section 7.7.)
- An event-driven simulator with page-granular reads, a read-latency distribution, a bandwidth
  cap, a cap on outstanding reads, prefetch depth, and double buffering.
- Two baselines: all-resident in fast memory (upper), and on-demand loading with no prefetch (lower).
- A dense sweep and an MoE routing sweep, producing the break-even map in `(λ, β)` and the
  MoE `(L, p)` map.
- Batch size 1 as the main case. An optional batch sweep only changes the number of unique experts
  touched per layer.

**Out, deliberately:**

- **Write endurance and wear**, and any writes to HBF (KV cache tiering is gap 2, not this one).
- **Real flash measurements.** Optional in Phase 4 only.
- **Power and thermals.** Published per-stack power figures disagree by about 2x anyway.
- **Reliability effects:** ECC latency, read disturb, refresh, retention. (The edge runs bring
  ECC in; section 7.7.)
- **FTL, garbage collection, and physical layout** across dies, planes and channels. Parallelism
  is folded into `B` and `Q`. (The edge runs model planes explicitly; section 7.7.)
- **Interconnect detail** (UCIe, a direct path versus routing through the HBM base die, as in DASH).
- **Prefill, multi-accelerator serving, and request scheduling.**
- **Model accuracy effects** of quantization or bit errors.

## 5. Deliverables of Phase 2 (for reference, built only after approval)

| Item | Form |
| --- | --- |
| Simulator core | Python 3 package, standard-library event queue (`heapq`), NumPy for sampling, seeded RNG |
| Config | one YAML or TOML file per sweep; every flash value tagged `uncalibrated` |
| Tests | `pytest` for the three validity gates and the limiting cases |
| Sweeps | scripts that write CSV results |
| Plots | matplotlib: the break-even map in `(λ, β)` and the MoE `(L, p)` map |
| CI | GitHub Actions: tests, plus a reduced sweep on every push |

The edge configuration adds the items in section 7.8.

## 6. Open questions for approval

1. Are the exit thresholds right: 10% for "hidden", 20% for "broken", `p <= 0.9` and
   `L <= 2` for "reachable"?
2. Is Python with no simulation framework acceptable, or do you prefer SimPy or another language?
3. Batch 1 only, or should batch size be a first-class sweep axis in version one?
4. Which public models should anchor the reference shapes? I propose one ~70B-class dense model
   and one large fine-grained MoE, with shapes cited from their published configs. Section 7
   uses Kimi K2's shape for the edge runs; it could anchor the MoE shape here too (question 7.9.1).

Questions about the edge configuration are in section 7.9.

## 7. Edge configuration (draft, added 2026-12-11)

Direction given on 2026-12-11: run a 1T-class MoE with Kimi K2's shape on phones, drones and
cars. Keep the experts in flash run as pSLC, do the arithmetic digitally in the CMOS beside each
plane, and handle ECC by computing first and correcting afterwards. Everything else in this
section is my proposal and needs approval. Device figures are my assumptions unless a source is
named, and all are tagged `uncalibrated`.

This changes the question. In sections 1 to 6, weights travel from flash to the accelerator, and
the problem is hiding `tR` behind that transfer. Here the expert weights never leave the flash
die: activations go in and results come out. The expert part of decode is then limited by how
fast the planes can sense pages, and ECC becomes part of the timing, because the decoder now sits
between a sensed page and the result.

### 7.1 Configuration

**Model.** Kimi K2's shape: 61 layers, the first dense; in each of the other 60, 384 routed
experts with 8 active per token, plus 1 shared expert; hidden size 7,168; expert hidden size
2,048 (SwiGLU, so three 7,168 × 2,048 matrices per expert); MLA attention with 64 heads. About
1T parameters in total and 32B active per token. **These values are recalled, not yet checked
against the published config:** huggingface.co could not be reached from the session that wrote
this section. Checking them is a gate before Phase 2 uses them. Derived sizes are in
`docs/notes.md`.

**Weight format.** Expert weights are INT4 codes with one 16-bit scale per group of 32 weights,
4.5 bits per weight. This follows the INT4 release of K2 Thinking as I recall it; the group size
is not checked. Weights kept in DRAM are INT8. Accuracy effects of either format are out of scope.

**Placement (P1).**

| What | Where | Why |
| --- | --- | --- |
| Routed experts (384 per MoE layer) | pSLC flash, computed beside each plane | the direction; 99% of the parameters |
| Shared expert (1 per MoE layer) | pSLC flash, the same way | it is an expert; it is always active, so its pages can be sensed before routing is known |
| MLA attention, layer-0 dense FFN, routers, LM head | DRAM, computed on the device's main chip (SoC) | about 7.9 GB at INT8, which fits a 16 GB phone beside the KV cache |
| Embedding table | ordinary flash storage | one 14 KB row per token |
| KV cache, activations | DRAM | KV-cache reads are charged against DRAM bandwidth, unlike sections 1 to 6, because DRAM bandwidth is scarce on these devices |

**Flash.** NAND dies run in pSLC mode, one bit per cell: a third of a TLC die's capacity or a
quarter of a QLC die's, in exchange for faster sensing and fewer raw bit errors. The CMOS beside
each plane (under the array or bonded to it) gets a small digital datapath: a multiply-accumulate
(MAC) array for INT4 weights and BF16 activations, a syndrome generator reading the same data
stream, a buffer for the activation vector, and output registers. A sensed page goes from its
latch straight into this datapath. Only small vectors cross the die's I/O: activations, routing
results, syndromes, error positions and outputs. Planes are assumed to sense independently of
each other.

**Layout.** Every expert is striped across all planes and split by output. Matrices are stored
one row per output value, and a plane holds whole rows, so it finishes its own dot products and
nothing is summed across planes. The gate and up rows for the same index of `h` sit on the same
plane, so the plane applies SiLU and the product itself. Down-projection row `r` (output `r`) of
every expert sits on the same plane, so the plane can weight each expert's output by its router
score and sum over the experts before sending anything out. Because every chosen expert costs
every plane the same, skewed routing cannot unbalance the planes.

**Device presets.** The three classes share the model and the flash scheme. They differ on the
SoC side and in how much flash silicon they carry. All values are placeholders, to be replaced
by cited parts (question 7.9.4).

| Preset | DRAM bandwidth | DRAM size | Die point and fill (section 7.5) | External flash interface (streaming baseline) | Baseline RBER | Extra outputs |
| --- | --- | --- | --- | --- | --- | --- |
| Phone | 75 GB/s | 16 GB | QLC, full | 4 GB/s | 1e-6 | event counts per token |
| Drone | 100 GB/s | 32 GB | TLC, full | 7 GB/s | 1e-5 (wide temperature range) | p99 token latency |
| Car | 250 GB/s | 64 GB | TLC, half | 14 GB/s | 1e-5 (automotive temperature range) | p99 token latency |

"Fill" is the fraction of each plane that holds weights. At half fill the model is spread over
twice the dies, so each plane senses half as many pages per token. Capacity is the hard limit
for the phone: the experts need about 572 GB of pSLC (question 7.9.5).

### 7.2 One MoE layer, step by step

1. The SoC runs attention and the router for the layer, reading their weights and the KV cache
   from DRAM.
2. The SoC sends the activation `x` (7,168 values, 14 KB at BF16), the 8 expert IDs and their
   router scores through the flash controller to all dies.
3. **Phase A.** Each plane senses its pages of the 9 active experts' gate and up matrices (8
   routed plus the shared one), multiplies them by `x` as each page leaves its latch, and forms
   `h = SiLU(gate) × up` for the indices it holds.
4. The planes send `h` out (9 × 2,048 values, 36 KB), and the controller broadcasts it back to
   all planes.
5. **Phase B.** Each plane senses its pages of the 9 down matrices, multiplies them by `h`, scales
   each expert's outputs by its router score (1 for the shared expert) and sums over the experts.
   While a plane waits for `h`, it may sense phase-B pages early, as far as its free latches allow.
6. The planes send their output rows out (7,168 values, 14 KB). The SoC adds the residual and
   moves to the next layer.
7. ECC corrections (section 7.3) must land before step 3's SiLU uses a value and before step 6
   releases the output.

A plane senses one page at a time and holds a few sensed pages in its latches. Sensing the next
page overlaps the arithmetic on the current one. A layer ends when the slowest plane finishes.

### 7.3 ECC: compute first, correct after

Each page carries a hard-decision BCH-class code: 1 KB codewords, each correcting up to `t` bit
errors. The plane computes the syndrome in the same pass as the arithmetic, on the raw,
uncorrected data.

- **Zero syndrome** (most codewords at pSLC error rates): the result stands, and nothing waits.
- **Nonzero syndrome:** the plane sends the syndrome (a few hundred bits) to a decoder shared by
  the die, which returns the error positions. The plane reads the raw bits at those positions,
  works out each weight's true change `Δw`, and subtracts `Δw · x_j` from the outputs that weight
  fed. The arithmetic is linear in the weights, so after the subtraction each output equals what
  corrected data would have given, up to rounding.
- **More than `t` errors (uncorrectable):** the page is sensed again with shifted read levels, and
  the codeword goes to the controller's stronger decoder. This costs at least one more `tR` and
  lands on that layer's critical path.

Four rules keep this correct (proposed):

1. **Correct before the next nonlinearity.** Corrections to gate and up outputs land before SiLU
   uses them; corrections to down outputs land before the layer output is released. A variant
   pushes gate/up corrections through SiLU as a sparse change in `h`, and on through the down
   matrix, which is linear; phase B can then start on uncorrected `h`. The simulator models both.
2. **Codes may be used raw, scales may not.** A flipped bit changes an INT4 code by at most 8
   steps, so a raw result is off by a bounded amount and subtracting the error later is safe. A
   flipped bit in a 16-bit scale can make the scale huge, and the later subtraction would lose
   precision. Scales therefore sit in their own codewords at the start of each page and are
   checked before use.
3. **Keep raw data until it is cleared.** A sensed page stays in its latch until every codeword in
   it is cleared or corrected, because the correction needs the raw bits. Slow decoding therefore
   holds latches and can stall sensing.
4. **Nothing uncorrected leaves the layer.** A layer output is released only after every codeword
   that fed it is cleared or corrected. This matters most for the car (functional safety).

**ECC variants compared.**

| Variant | What waits for the decoder |
| --- | --- |
| None | nothing; ECC is off. Upper bound on speed |
| Check, then compute (in order) | every codeword with a nonzero syndrome stalls its plane's arithmetic until it is decoded and corrected |
| Compute, then correct (the direction) | only what rule 1 requires |

Setting an erroneous codeword aside and computing it after decoding (check-then-compute, out of
order) needs the same storage as computing first and should time almost the same. If computing
first beats in-order checking, that variant is the next thing to test before the gain is
credited to computing first.

### 7.4 The edge claim

> For a K2-shaped 1T MoE on an edge device, with experts in pSLC flash and the arithmetic beside
> each plane, the expert part of decode is set by how fast the planes sense pages, and is several
> times faster than streaming the experts to the SoC. Computing first and correcting afterwards
> keeps ECC nearly free wherever the decoders keep up with sensing; beyond that, decoder
> throughput sets the cost.

The edge runs must **support or refute** this statement.

With every expert striped across all `N_p` planes, each plane senses `W` pages per layer:

    W = (active expert bytes per layer) / (N_p × page)

Leaving aside the tail effects the simulator exists to find, the expert part of one token takes

    T_flash ≈ f_active × T_sweep,    T_sweep = (C_plane / page) × tR

where `f_active` is the fraction of expert bytes active per token (9 of 385 experts, 2.34%, for
K2's shape), `C_plane` is the weight bytes held per plane, and `T_sweep` is the time one plane
takes to sense everything it holds once. Page size, `tR` and plane count fold into this one
number. This holds while the arithmetic keeps up with sensing and all planes may sense at once.
The rest of the token time is the DRAM part on the SoC and the I/O round trips.

ECC adds decoding work. The decoder load `κ` is the fraction of a die's decoder time the errors
use:

    κ = (planes per die × codewords per page × P(codeword has an error) × t_dec) / (decoders per die × tR)

| Ratio | Definition | Meaning |
| --- | --- | --- |
| Waves per layer `W` | pages each plane senses per layer | `W >> 1`: sensing throughput, not latency, sets the time |
| Datapath ratio `β_p` | `t_mac(page) / tR` | `β_p <= 1`: the arithmetic keeps up with sensing |
| Decoder load `κ` | as above | `κ <= 1`: the decoders keep up with sensing |
| ECC slowdown `σ_ecc` | `T_flash(ECC on) / T_flash(ECC off)` | measured on the expert part only; 1.0 means free ECC |
| Formula ratio `ρ` | `T_flash(simulated) / (f_active × T_sweep)` | how far tails and page granularity move the result from the formula |

**How this relates to section 1.** Sensing a page needs only its address, not `x`, so sensing
ahead into free latches is the edge form of prefetch, and the inequality becomes `T_look >= tR`:
weights do not move, so `S/B` drops out. But sensing ahead hides at most as many waves as there
are free latches, out of `W`. My estimate is `W` ≈ 90 to 250 (notes), so this is worth a few
percent at most. And the shared expert, which is always active, can fill those latches with no
prediction at all. So the routing problem of claim (B) mostly disappears here. The edge runs do
not repeat the `(L, p)` sweep; one baseline run with prediction on and off checks this.

**Expected result** (my estimates, details in `docs/notes.md`):

- The expert part is sensing-bound and close to `f_active × T_sweep`. The spread of `tR` across
  many planes adds a few percent.
- Near-plane compute beats streaming the experts over the external flash interface to the SoC by
  about 7× to 8× at the preset baselines.
- The DRAM part (attention, LM head, KV cache) is about a quarter of the token time.
- ECC costs little wherever `κ <= 1`. Above that, decoder throughput sets the cost, whatever the
  order of checking and computing. Computing first beats in-order checking only where the stalls
  exceed the datapath's slack: at high raw bit error rates, or with `β_p` near 1.

### 7.5 Parameters

All flash, ECC and device values are `uncalibrated`. None comes from the survey, which covers HBF
stacks beside an accelerator, not edge flash. Sources are to be found and cited in
`docs/notes.md` before Phase 2 uses a value.

**Die points** (capacities are pSLC capacities):

| Die point | Capacity per die | Planes | Page | `tR` | Dies for the experts at full fill |
| --- | --- | --- | --- | --- | --- |
| TLC (baseline) | ~46 GB (a 1 Tb TLC die) | 6 | 16 KB | 20 µs | 13 (78 planes) |
| QLC | ~69 GB (a 2 Tb QLC die) | 6 | 16 KB | 20 µs | 9 (54 planes) |
| Read-optimized | ~34 GB (an SLC die built for reads) | 16 | 4 KB | 5 µs | 17 (272 planes) |

| Parameter | Baseline | Sweep | Source | Status |
| --- | --- | --- | --- | --- |
| Model shape | Kimi K2 (section 7.1) | fixed | recalled; to check against the published config | unverified |
| Expert weight format | INT4, 16-bit scale per 32 weights (4.5 bits) | group of 32 or 128 | K2 Thinking INT4 release, as recalled | unverified |
| DRAM-resident weight format | INT8 | INT4 with scales, INT8 | my choice | n/a |
| Context length (KV cache read per token) | 8K | 2K, 8K, 32K | my choice | n/a |
| Die point and fill | per preset | the three die points; fill 1.0 and 0.5 | my assumption | uncalibrated |
| `tR` (pSLC) | per die point | 3, 10, 20, 40 µs, plus 80 µs as a stress point | my assumption | uncalibrated |
| `tR` distribution | lognormal, CV 0.2 | CV 0, 0.2, 0.5 | as D5 | uncalibrated, assumption |
| Latches per plane for sensed pages | 3 | 1, 2, 3, 5 | my assumption: pSLC frees latches that TLC reads need | uncalibrated |
| Planes allowed to sense at once, per die | all | all, half (a peak-current cap) | my assumption | uncalibrated |
| Datapath ratio `β_p` | 0.5 | 0.25, 0.5, 1, 2 | design variable | n/a |
| Flash I/O for vectors | 8 GB/s in total, 5 µs per transfer | 2, 5, 20 µs per transfer | my assumption | uncalibrated |
| Raw bit error rate (RBER) | per preset | 1e-7 to 1e-3, one point per decade | my assumption | uncalibrated |
| Codeword size, `t` | 1 KB, `t` = 16 | 512 B, 1 KB, 2 KB; `t` = 8, 16, 32 | my assumption | uncalibrated |
| Decoders per die, `t_dec` | 2, 2 µs | 1, 2, 4, 8; 0.5, 2, 10 µs (10 µs stands for a decoder in the controller) | my assumption | uncalibrated |
| Uncorrectable fallback | one more sense, plus 50 µs in the controller | fixed | my assumption | uncalibrated |
| ECC variant | compute, then correct | as section 7.3; corrections before or through SiLU | the direction | n/a |
| Device preset | each is run | phone, drone, car | placeholders (section 7.1) | uncalibrated |

### 7.6 Exit criteria for the edge runs

Proposed; they need approval. The 3×, 15%, 5%, 25% and 2% figures are my choice.

**Validity gates**, in addition to gates 1 to 3:

4. With RBER 0, `tR` CV 0, I/O latency 0 and `β_p <= 1`, the expert time per layer equals the
   closed form (the busiest plane's page count × `tR`, plus one page of arithmetic) within 1%.
5. With the flash part set to zero time, the token time equals the DRAM closed form (bytes over
   bandwidth, or the compute roofline if larger) within 1%.
6. With ECC on, RBER above 0, `t_dec` = 0 and unlimited decoders, the token time equals the
   RBER-0 time within 1%.

**Success: the edge claim is supported if all three hold.**

- **S4 (sensing sets the time, and it pays off).** At each preset's baseline, the expert part is
  within 15% of the formula (`ρ <= 1.15`), and near-plane compute gives at least 3× the tokens
  per second of the streaming baseline.
- **S5 (ECC is cheap where the decoders keep up).** With compute-then-correct, `σ_ecc <= 1.05` at
  every grid point with `κ <= 0.5`.
- **S6 (decoder throughput sets the ECC cost).** Where `κ >= 2`, `σ_ecc` is within 25% of `κ` for
  both ECC variants.

**Stop: write up what we have if any of these hold.**

- **X4 (computing first adds nothing).** Compute-then-correct and in-order check-then-compute
  differ by less than 2% at every grid point. The case for computing first would then rest on
  area or energy, which version one does not model.
- **X5 (flash is not the limit).** The DRAM part is more than half the token time for every
  preset at baseline. Placement, not the flash design, is then the question (question 7.9.3).
- **X6 (simulator adds nothing).** As X3: every result matches the closed forms
  (`f_active × T_sweep` and `κ`) within 2%.

The edge claim is **refuted** if S4, S5 or S6 fails with gates 4 to 6 passing. That outcome is
recorded as the result, as in section 3.

### 7.7 Scope changes for the edge runs

**In, for the edge runs only:**

- ECC: syndromes, decoder queueing and latency, corrections, latch holding, the uncorrectable
  fallback.
- Planes as explicit resources, with latches, a datapath, and a cap on how many sense at once.
- Weight and KV-cache reads charged against DRAM bandwidth.
- Per-token latency distribution (p50 and p99), for drones and cars.
- Event counts per token: pages sensed, MAC operations, DRAM bytes, flash I/O bytes, decodes.
  They are not turned into joules, because per-event energies have no source yet.

**Still out:**

- Read disturb, retention, refresh and temperature as mechanisms. They enter only through the
  RBER and `tR` sweeps.
- Writes and endurance. Experts are written once, at install or update.
- Area, cost and power of the datapath and decoders.
- Accuracy effects of INT4 and INT8 formats, or of leaving errors uncorrected.
- Attention projections or the LM head in flash (placement P2), unless approved (question 7.9.3).
- Batches and speculative decoding. A later option: checking `k` draft tokens senses the union of
  their experts once and uses each sensed page `k` times, which suits near-plane compute.

### 7.8 Deliverables added by the edge runs

| Item | Form |
| --- | --- |
| Presets | one config file per device preset and die point; every device value tagged `uncalibrated` |
| Tests | gates 4 to 6 |
| Plots | tokens per second against `T_sweep` for each preset, with the streaming baseline; `σ_ecc` against RBER and decoders per die, for each ECC variant; a map of the binding resource (sensing, DRAM, I/O, decoders) |

### 7.9 Open questions for approval (edge)

1. **K2 shape.** May I check it against the published `config.json` before Phase 2? That needs
   huggingface.co to be reachable, or a copy from you. Should K2 also anchor the MoE shape in
   sections 1 to 6 (section 6, question 4)?
2. **Shared expert.** In flash, as proposed, or in DRAM?
3. **Placement P2.** Should version one also try attention projections and the LM head in flash?
   By my estimate the DRAM part is about a quarter of the token time on every preset.
4. **Presets.** Which real parts should anchor the phone, drone and car presets, so that their
   numbers can be cited?
5. **Phone capacity.** The experts need about 572 GB of pSLC: about 1.7 TB of TLC or 2.3 TB of
   QLC silicon, more than phones carry today as far as I know. Keep the 1T shape and report the
   silicon needed (proposed), or also run a smaller K2-shaped model for the phone?
6. **ECC code.** Is a hard-decision BCH-class code beside the plane, with re-sensing and the
   controller as fallback, the right model, or should LDPC be modeled?
7. **Thresholds.** Are 3× and 15% (S4), 5% (S5), 25% (S6) and 2% (X4, X6) right?
