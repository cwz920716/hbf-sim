# hbf-sim: Phase 1 plan (compute in flash)

Status: **Approved on 2026-12-12.** The open questions were answered that day (section 7), the
K2 shape was checked against its published config (section 2.2), and Kimi K3 was added as the
car's second model, also checked against its published config. The items still open in section
7 stay open.

Phase 2 started on 2026-12-12. Version one of the simulator is in `hbf_sim/`, and its first
results are in `results/`. They are uncalibrated, and the open items run at placeholder values
(section 6).

**Recorded result (2026-12-13), under section 4 as written:** the claim is **refuted**, because
S3 and S4 fail with gates 1 to 6 passing, and stop condition **X3 triggers**. By the stop rule
the next step is to write up what we have, and the next phase does not start. Section 4 is
unchanged. The write-up is `docs/writeup.md` (2026-12-13).

At the user's request a revision of the criteria, **revision 1** (`docs/criteria-r1.md`), was
written afterwards and kept apart from section 4. It is judged beside section 4 on the same runs
(`results/criteria_r1.md`). Under it S1 to S4 hold, and X3 still triggers. It awaits the user's
decision and does not change the recorded result. `docs/notes.md` (2026-12-13) gives:

- the numbers and findings;
- the public figures found for latches per plane and decode time;
- the questions still open.

Neither the parameters nor the simulator were changed (section 8).

Revised 2026-12-11: the plan now centers on computing in flash. The question of the 2026-11-10
draft, hiding HBF read latency with prefetch, survives only as the transfer baseline (section
2.9). Section 8 lists what changed in each revision.

Source: directions given on 2026-12-11. The survey doc *High Bandwidth Flash for LLM Inference:
Survey and Open Gaps* (as of 2026-11-09) is background only; none of the figures below come from
it. Device figures are my assumptions unless a source is named, and all are tagged
`uncalibrated`.

## 1. The claim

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

The prototype must **support or refute** this statement.

### Quantities

With every expert striped across all `N_p` planes, each plane senses `W` pages per layer:

    W = (active expert bytes per layer) / (N_p × page)

Leaving aside the tail effects the simulator exists to find, the expert part of one token takes

    T_flash ≈ f_active × T_sweep,    T_sweep = (C_plane / page) × tR

`f_active` is the fraction of expert bytes active per token (9 of 385 experts, 2.34%, for K2's
shape). `C_plane` is the weight bytes held per plane, and `T_sweep` is the time one plane takes
to sense everything it holds once, so page size, `tR` and plane count fold into one number. This
holds while the arithmetic keeps up with sensing and every plane may sense at once. The rest of
the token is the part on the main chip (attention, LM head and KV cache, all from DRAM) and the
I/O round trips.

ECC adds decoding work. The decoder load `κ` is the fraction of a die's decoder time that the
errors use:

    κ = (planes per die × codewords per page × P(codeword has an error) × t_dec) / (decoders per die × tR)

| Ratio | Definition | Meaning |
| --- | --- | --- |
| Waves per layer `W` | pages each plane senses per layer | `W >> 1`: sensing throughput, not latency, sets the time |
| Formula ratio `ρ` | `T_flash(simulated) / (f_active × T_sweep)` | how far tails and page granularity move the result from the formula |
| Plane imbalance `η` | busiest plane's pages / mean pages per plane, per layer | 1.0 means perfectly balanced |
| Datapath ratio `β_p` | `t_mac(page) / tR` | `β_p <= 1`: the arithmetic keeps up with sensing |
| Decoder load `κ` | as above | `κ <= 1`: the decoders keep up with sensing |
| ECC slowdown `σ_ecc` | `T_flash(ECC on) / T_flash(ECC off)` | measured on the expert part only; 1.0 means free ECC |

### Expected result

These are my estimates; the arithmetic is in `docs/notes.md`. The simulator exists to check them,
and to find where queueing, page granularity and tails move the real answer.

- **(A)** The expert part is sensing-bound and close to `f_active × T_sweep`; the spread of `tR`
  across many planes adds 3% to 6%. Computing in flash is about 6.5× to 8× faster than moving the
  experts over the device's flash interface, even when the transfer baseline knows routing a
  layer ahead. The DRAM part is about a quarter of the token time.
- **(A), smaller model.** A smaller model buys capacity, not speed. At full fill the expert part
  is set by how full each plane is, not by the model's size: K2-phone on two QLC dies spends
  about 0.3 s per token in flash, as the 1T model does on nine. Fewer dies also leave less to
  gain: two dies sense about 10 GB/s in total against the phone's 4 GB/s interface, so K2-phone
  beats the transfer baseline by only about 2×.
- **(A), K3 on the car.** About 0.39 s per token at full fill (32 dies), 6× faster than moving
  its experts. But the DRAM part, mostly the KDA layers' weights, is about half the token time,
  and 62% at half fill. Moving the KDA layers to the flash side (placement P3) cuts the round
  trips from 92 to 24 per token, which saves only about 3 ms at the plan's I/O figures. Its real
  effect is that about 37B always-active parameters are sensed by the planes instead of read from
  DRAM. That pays only where the planes have time to spare: about 1.5× at half fill with 4-bit
  weights and under 1.1× at full fill. INT8 weights lose at full fill, and BF16 weights at either
  fill.
- **(B)** Striping split by output stays balanced by construction. Splitting by input instead
  adds 6 to 33 ms per token of partial sums if each die adds up its planes first, and 36 to 198
  ms if not. Grouping each expert on one die is 2.6× to 5× slower at batch 1, because 8 chosen
  experts cannot cover all the dies evenly.
- **(C)** ECC costs little wherever `κ <= 1`; above that, decoder throughput sets the cost,
  whatever the order of checking and computing. Computing first beats in-order checking only
  where the in-order stalls exceed the datapath's slack: at high raw bit error rates, or with
  `β_p` near 1.

### Relation to the 2026-11-10 draft

That draft's claim was `T_look >= tR + S/B`: prefetch hides read latency when weights move to an
accelerator, and MoE routing breaks it unless routing is predicted. Computing in flash changes
both terms. Weights do not move, so `S/B` drops out. Sensing a page needs only its address, not
the activations, so sensing ahead into free latches is the plane's form of prefetch, and the
condition becomes `T_look >= tR`. But sensing ahead hides at most as many of the `W` waves as
there are free latches, a few percent at `W` ≈ 90 to 250. And the shared expert, which is always
active, can fill those latches with no prediction at all. So routing prediction is checked once,
on and off at baseline, not swept. The old model lives on as the transfer baseline.

## 2. The system modeled

### 2.1 Devices

The three classes share the model and the flash scheme. They differ on the main-chip side and in
how much flash silicon they carry. All values are placeholders, to be replaced by cited parts
(still open, section 7).

| Preset | Models | DRAM bandwidth | DRAM size | Die point and fill (section 3) | External flash interface (transfer baseline) | Baseline RBER | Extra outputs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Phone | K2 (1T), K2-phone | 75 GB/s | 16 GB | QLC, full | 4 GB/s | 1e-6 | event counts per token |
| Drone | K2 (1T) | 100 GB/s | 32 GB | TLC, full | 7 GB/s | 1e-5 (wide temperature range) | p99 token latency |
| Car | K2 (1T), K3 | 250 GB/s | 64 GB | TLC; half for K2, full for K3 | 14 GB/s | 1e-5 (automotive temperature range) | p99 token latency |

"Fill" is the fraction of each plane that holds weights. At half fill the model is spread over
twice the dies, so each plane senses half as many pages per token. Capacity is the hard limit
for the phone: the 1T model's experts need about 572 GB of pSLC, and the plan reports that
figure rather than shrinking the model (item 7.5). The phone preset also runs K2-phone
(section 2.2) on two QLC dies.

The car also runs Kimi K3 (section 2.2). Its experts need about 1.45 TB of pSLC: 32 TLC dies at
full fill, about 4.4 TB of TLC silicon, or 64 dies at half fill. Full fill, the least silicon, is
proposed as K3's baseline (section 7). K3 does not fit the drone: its DRAM-resident weights alone
are about 43 GB at INT8. The request for K3 also named a robot preset, which the plan does not
have (section 7).

### 2.2 Model and formats

**Model.** Kimi K2's shape: 61 layers, the first dense; in each of the other 60, 384 routed
experts with 8 active per token, plus 1 shared expert; hidden size 7,168; expert hidden size
2,048 (SwiGLU, so three 7,168 × 2,048 matrices per expert); MLA attention with 64 heads. About
1T parameters in total and 32B active per token. **Checked on 2026-12-12** against the published
`config.json` of `moonshotai/Kimi-K2-Instruct` and `moonshotai/Kimi-K2-Thinking`: every value
matches (item 7.3). Derived sizes are in `docs/notes.md`.

**Phone-sized variant (K2-phone).** The same per-layer shape with fewer layers: 15, the first
dense and 14 MoE. That is about 242B parameters, 8.7B active per token, and about 134 GB of pSLC
for its experts: two 2 Tb QLC dies run as pSLC, the silicon of half a 1 TB phone's flash.
Scaling by depth keeps every per-layer quantity exactly K2's, including the active fraction, so
no new dimension has to be invented. The depth is my proposal; the answer asked only for a
smaller K2-shaped model (item 7.5).

**Second model for the car (Kimi K3).** Checked on 2026-12-12 against the published
`config.json`, model card and model code of `moonshotai/Kimi-K3` on Hugging Face. 93 layers, the
first dense; in each of the other 92, 896 routed experts with 16 active per token, plus 2 shared
experts. About 2.8T parameters in total and 104B active per token. It differs from K2 in five
ways that matter here:

- **Latent experts.** The routed experts work in 3,584 dimensions. A projection takes the
  7,168-wide input down before them, and another takes their weighted sum back up after a norm.
  Each routed expert is three 3,584 × 3,072 matrices. The two shared experts take the full input,
  as one MLP with hidden size 6,144.
- **Attention.** 69 layers of Kimi Delta Attention (KDA), a linear attention with a fixed-size
  state per layer, and 24 layers of gated MLA with a KV cache: every fourth layer, plus the last.
  KDA's weights are large: 30.6B parameters, against 5.6B for the MLA layers.
- **Activation.** SiTU-GLU: the gate output goes through `β·tanh(gate/β)·σ(gate)` with β = 4, and
  the up output through a soft clip, `25·tanh(up/25)`.
- **Attention residuals.** Each layer's input is a learned mix of the outputs of earlier
  12-layer blocks. The mix works on a few vectors on the main chip and does not touch the flash.
- **Vision.** A 0.4B vision encoder, out of scope here.

**Formats.** Routed experts keep each release's 4-bit format. K2's are INT4 as in K2 Thinking's
release: symmetric, one scale per group of 32 weights. The config does not state the scale's
width; 16 bits is assumed, so 4.5 bits per weight. K3's are MXFP4 as released: 4-bit floats with
an 8-bit power-of-two scale per 32 weights, 4.25 bits per weight. Both releases keep the rest in
BF16, including attention, the routers, the shared experts, the layer-0 dense FFN and the LM
head. This plan departs from them in two places, and accuracy effects of both are out of scope:

- The shared experts are stored in the routed experts' 4-bit format, so each model has one format
  in flash. BF16, as released, is proposed as a sweep point (section 7); for K2, by my estimate,
  it adds about 28% to the flash part and about 20% to the token time.
- Weights kept in DRAM are INT8, so that they fit a 16 GB phone and, for K3, the car's 64 GB.

Activations are BF16. K3 was trained with MXFP8 activations.

### 2.3 Placement (P1; P3 for K3)

| What | Where | Why |
| --- | --- | --- |
| Routed experts (384 per MoE layer) | pSLC flash, computed beside each plane | the direction; 99% of the parameters |
| Shared expert (1 per MoE layer) | pSLC flash, the same way (item 7.4) | it is an expert; it is always active, so its pages can be sensed before routing is known |
| MLA attention, layer-0 dense FFN, routers, LM head | DRAM, computed on the main chip (item 7.4) | about 7.9 GB at INT8, which fits a 16 GB phone beside the KV cache |
| Embedding table | ordinary flash storage | one 14 KB row per token |
| KV cache, activations | DRAM | KV-cache reads are charged against DRAM bandwidth, which is scarce on these devices |

For K3, P1 also keeps the latent projections on the main chip. DRAM then holds about 43 GB of
weights at INT8, 31 GB of them KDA's, plus the KDA state (217 MB at BF16, 434 MB at FP32) and the
MLA KV cache. Each MoE layer is one round trip between the main chip and the flash: 92 per
token.

**Placement P3 (K3 only; open, section 7).** The KDA layers, the routers, the latent projections
and the layer-0 FFN move to the flash side and are computed beside the planes, like the experts.
Only the 24 gated MLA layers and the LM head stay on the main chip. That leaves 24 round trips
per token and about 37B always-active parameters in flash. It also needs the KDA state and a KDA
datapath on the flash side.

### 2.4 Flash and the plane datapath

NAND dies run in pSLC mode, one bit per cell: a third of a TLC die's capacity or a quarter of a
QLC die's, in exchange for faster sensing and fewer raw bit errors. The CMOS beside each plane
(under the array or bonded to it) gets a small digital datapath: a multiply-accumulate (MAC)
array for 4-bit weights (INT4 for K2, MXFP4 for K3) and BF16 activations, a syndrome generator
that reads the same data stream, buffers for the activation vector and for `h`, and output
registers. A sensed page goes
from its latch straight into this datapath. Only small vectors cross the die's I/O: activations,
routing results, syndromes, error positions and outputs.

A plane senses one page at a time and holds a few sensed pages in its latches; sensing the next
page overlaps the arithmetic on the current one. Planes are assumed to sense independently of
each other, up to a cap on how many may sense at once per die (peak current). A layer ends when
the slowest plane finishes.

### 2.5 Layout

| Layout | How an expert is laid out | What it costs |
| --- | --- | --- |
| L1, striped by output (proposed) | across all planes; a plane holds whole rows, one row per output value | `x` and `h` go to every plane |
| L2, striped by input | across all planes; a plane holds a slice of every row | every output's partial sums must be added across planes, on the die or beyond it |
| L3, grouped by die | whole on one die, striped over that die's planes; experts dealt to dies round-robin by popularity | the busiest die sets the pace |

In L1, the gate and up rows for the same index of `h` sit on the same plane, so the plane applies
SiLU and the product itself. Down-projection row `r` (output `r`) of every expert sits on the
same plane, so the plane can weight each expert's output by its router score and sum over the
experts before sending anything out. Every chosen expert costs every plane the same, so skewed
routing cannot unbalance L1. It can unbalance L3, so the layout runs need a routing model:
without real K2 routing traces, each layer's experts are drawn from a synthetic popularity
distribution, uniform or Zipf-like (item 7.6).

### 2.6 One MoE layer, step by step (L1)

1. The main chip runs attention and the router for the layer, reading their weights and the KV
   cache from DRAM.
2. It sends the activation `x` (7,168 values, 14 KB at BF16), the 8 expert IDs and their router
   scores through the flash controller to all dies.
3. **Phase A.** Each plane senses its pages of the 9 active experts' gate and up matrices (8
   routed plus the shared one), multiplies them by `x` as each page leaves its latch, and forms
   `h = SiLU(gate) × up` for the indices it holds.
4. The planes send `h` out (9 × 2,048 values, 36 KB), and the controller broadcasts it back to
   all planes.
5. **Phase B.** Each plane senses its pages of the 9 down matrices, multiplies them by `h`,
   scales each expert's outputs by its router score (1 for the shared expert) and sums over the
   experts. While a plane waits for `h`, it may sense phase-B pages early, as far as its free
   latches allow.
6. The planes send their outputs (7,168 values, 14 KB). The main chip adds the residual and moves
   on to the next layer.
7. ECC corrections (section 2.7) must land before step 3's SiLU uses a value and before step 6
   releases the output.

For K3, the main chip sends two input vectors: the 3,584-wide latent input for the routed experts
(7 KB) and the full 7,168-wide input for the shared experts (14 KB). Phase A covers 16 routed
experts and the shared MLP, so `h` has 16 × 3,072 + 6,144 values (108 KB). The planes send back
the routed experts' weighted sum (3,584 values) and the shared output (7,168 values), and the
main chip applies the norm and the up projection.

### 2.7 ECC: compute first, correct after

Each page carries a hard-decision BCH-class code: 1 KB codewords, each correcting up to `t` bit
errors. LDPC and soft-decision decoding are left for version two (item 7.7). The plane computes
the syndrome in the same pass as the arithmetic, on the raw, uncorrected data.

- **Zero syndrome** (most codewords at pSLC error rates): the result stands, and nothing waits.
- **Nonzero syndrome:** the plane sends the syndrome (a few hundred bits) to a decoder shared by
  the die, which returns the error positions. The plane reads the raw bits at those positions,
  works out each weight's true change `Δw`, and subtracts `Δw · x_j` from the outputs that weight
  fed. The arithmetic is linear in the weights, so after the subtraction each output equals what
  corrected data would have given, up to rounding.
- **More than `t` errors (uncorrectable):** the page is sensed again with shifted read levels,
  and the codeword goes to the controller's stronger decoder. This costs at least one more `tR`
  and lands on that layer's critical path.

Four rules keep this correct (proposed):

1. **Correct before the next nonlinearity.** Corrections to gate and up outputs land before SiLU
   uses them; corrections to down outputs land before the layer output is released. A variant
   pushes gate/up corrections through SiLU as a sparse change in `h`, and on through the down
   matrix, which is linear; phase B can then start on uncorrected `h`. The simulator models both.
2. **Codes may be used raw, scales may not.** A flipped bit changes an INT4 code by at most 8
   steps, so a raw result is off by a bounded amount and subtracting the error later is safe. A
   flipped bit in a 16-bit scale can make the scale huge, and the later subtraction would lose
   precision. Scales therefore sit in their own codewords and are cleared before they are
   applied. Until then the per-group sums wait in registers, so the arithmetic need not stall.
3. **Keep raw data until it is cleared.** A sensed page stays in its latch until every codeword in
   it is cleared or corrected, because the correction needs the raw bits. Slow decoding therefore
   holds latches and can stall sensing.
4. **Nothing uncorrected leaves the layer.** A layer output is released only after every codeword
   that fed it is cleared or corrected. This matters most for the car (functional safety).

For K3, SiTU-GLU also passes the up outputs through a soft clip, so rule 1 covers them too.
MXFP4's 8-bit power-of-two scales fall under rule 2 as the 16-bit scales do: one flipped bit can
change a scale by a large power of two.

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

### 2.8 Bit errors

- Errors are injected as independent bit flips at the raw bit error rate (RBER), in data and
  parity alike. A clustered variant puts ten times the RBER on 10% of pages, to see what bursts
  do to the decoders.
- Each error is tracked to its codeword, its weight and its bit, so the simulator knows which
  outputs need correcting, by how much, and whether a scale was hit.
- A codeword with more than `t` errors is uncorrectable and takes the fallback of section 2.7.
- A numerical check, separate from the timing model, applies the rules of section 2.7 to small
  synthetic INT4 matrices with injected errors. Computing on raw data and then correcting must
  give the same outputs as computing on corrected data, within rounding (gate 6).
- What uncorrected errors would do to model quality stays out of scope: measuring it needs the
  real weights.

### 2.9 Baselines and references

- **Transfer baseline (the 2026-11-10 model).** The experts are read over the device's external
  flash interface into DRAM and computed on the main chip. It keeps that draft's mechanics:
  page-granular reads, the `tR` distribution, a cap `Q` on outstanding reads, and prefetch with
  double buffering. To make the comparison hard on computing in flash, the baseline gets its best
  case: routing known one layer ahead without error. The interface bandwidth is swept from the
  preset's value up to the summed bandwidth of the planes, to show what interface would match
  computing in flash. Streamed experts pass through DRAM as on today's chips; a stream-through
  variant skips DRAM.
- **No ECC.** The compute-in-flash model with ECC off: the upper bound for the ECC study.
- **All in DRAM.** A device whose DRAM holds the whole model, at the preset's DRAM bandwidth,
  ignoring capacity. This is a reference line, not a bound: computing in flash can come close
  to it.

## 3. Parameters

All values are **uncalibrated** unless marked otherwise. None comes from the survey, which covers
HBF stacks beside an accelerator, not edge flash. Sources are to be found and cited in
`docs/notes.md` before Phase 2 uses a value. Every config file and plot carries an
`uncalibrated` label until a value is replaced by a cited figure or a measurement.

**Die points** (capacities are pSLC capacities):

| Die point | Capacity per die | Planes | Page | `tR` | Dies for the experts at full fill |
| --- | --- | --- | --- | --- | --- |
| TLC | ~46 GB (a 1 Tb TLC die) | 6 | 16 KB | 20 µs | 13 (78 planes) |
| QLC | ~69 GB (a 2 Tb QLC die) | 6 | 16 KB | 20 µs | 9 (54 planes) |
| Read-optimized | ~34 GB (an SLC die built for reads) | 16 | 4 KB | 5 µs | 17 (272 planes) |

| Parameter | Baseline | Sweep | Source | Status |
| --- | --- | --- | --- | --- |
| Model shape | Kimi K2, 1T (section 2.2) | 1T on every preset; K2-phone (15 layers) on the phone; Kimi K3 on the car | published `config.json` of K2 and of K3, checked 2026-12-12; K2-phone's depth is my proposal | verified; depth proposed |
| Routed-expert weight format, K2 | INT4, symmetric, a 16-bit scale per 32 weights (4.5 bits) | group of 32 or 128 | K2 Thinking's quantization config (INT4, symmetric, group 32); the scale's width is my assumption | group verified; scale width assumed |
| Routed-expert weight format, K3 | MXFP4: 4-bit floats, an 8-bit power-of-two scale per 32 weights (4.25 bits) | fixed | K3's quantization config and model card | verified |
| Shared-expert format | the routed experts' format | also BF16, as released (proposed, section 7) | my choice; both releases keep them BF16 | n/a |
| DRAM-resident weight format | INT8 | INT4 with scales, INT8 | my choice; both releases keep these BF16 | n/a |
| Placement | P1 | P1; also P3 for K3 if approved (section 7) | design variable | n/a |
| Batch size | 1 | fixed; speculative decoding is the next axis (item 7.8) | decided | n/a |
| Context length (KV cache read per token) | 8K | 2K, 8K, 32K | my choice | n/a |
| Device preset | each is run | phone, drone, car | placeholders (section 2.1) | uncalibrated |
| Die point and fill | per preset; K3 on the car: TLC, full (proposed) | the three die points; fill 1.0 and 0.5 | my assumption | uncalibrated |
| `tR` (pSLC) | per die point | 3, 10, 20, 40 µs, plus 80 µs as a stress point | my assumption | uncalibrated |
| `tR` distribution | lognormal, CV 0.2 | CV 0, 0.2, 0.5 | none published; as D5 | uncalibrated, assumption |
| Latches per plane for sensed pages | 3 | 1, 2, 3, 5 | my assumption: pSLC frees latches that TLC reads need. Public figures (notes, 2026-12-13): a sense latch and a cache latch in every NAND with cache read, and two or three more data latches in MLC or TLC dies | uncalibrated |
| Planes allowed to sense at once, per die | all | all, half (a peak-current cap) | my assumption | uncalibrated |
| Datapath ratio `β_p` | 0.5 | 0.25, 0.5, 1, 2 | design variable | n/a |
| Flash I/O for vectors | 8 GB/s in total, 5 µs per transfer | 2, 5, 20 µs per transfer | my assumption | uncalibrated |
| Layout | L1 | L1; L2 with and without on-die sums; L3 | design variable | n/a |
| Routing popularity | uniform | uniform; Zipf-like with exponent 0.5 and 1 | synthetic, as decided (item 7.6); real K2 traces later | uncalibrated, assumption |
| Raw bit error rate (RBER) | per preset | 1e-7 to 1e-3, one point per decade | my assumption | uncalibrated |
| Error clustering | independent | independent; 10× RBER on 10% of pages | my assumption | uncalibrated, assumption |
| ECC code | BCH-class, hard decision | fixed; LDPC in version two | decided (item 7.7) | n/a |
| Codeword size, `t` | 1 KB, `t` = 16 | 512 B, 1 KB, 2 KB; `t` = 8, 16, 32 | my assumption | uncalibrated |
| Decoders per die, `t_dec` | 2, 2 µs | 1, 2, 4, 8; 0.5, 2, 10 µs (10 µs stands for a decoder in the controller) | my assumption. Public figures (notes, 2026-12-13): on-die ECC built in NAND logic adds about 10 µs per 512 B sector at most; decoders in controller logic are far faster | uncalibrated |
| Uncorrectable fallback | one more sense, plus 50 µs in the controller | fixed | my assumption | uncalibrated |
| ECC variant | compute, then correct | as section 2.7; corrections before or through SiLU | the direction | n/a |
| Transfer baseline: interface bandwidth | per preset | the preset's value, 2×, 4×, and the summed plane bandwidth | my assumption | uncalibrated |
| Transfer baseline: `Q`, prefetch depth `d` | `ceil(B × tR / page)`; 1 | `Q` at 0.25×, 1×, 4×; `d` = 0, 1, 2 | Little's law, as D4; design variable | uncalibrated, assumption |
| Transfer baseline: routing, DRAM pass | known one layer ahead, no errors; through DRAM | also known only at the layer; stream-through | design variables | n/a |

## 4. Exit criteria

The thresholds were accepted as proposed on 2026-12-12 (item 7.1). The 3×, 15%, 5%, 25% and 2%
figures are my choice, not taken from any paper.

The criteria judge the 1T K2 model. K2-phone and K3 runs are reported beside them, not judged
(proposed, section 7).

**Validity gates.** All must pass before any sweep result is trusted:

1. Transfer baseline with `tR` = 0, prefetch off, stream-through and the interface as fast as
   DRAM: it matches the all-in-DRAM reference within 1%.
2. Transfer baseline with prefetch off: it matches the closed-form on-demand time
   `Σ (tR + S/B + T_compute)` within 1%.
3. Computing in flash with RBER 0, `tR` CV 0, I/O latency 0 and `β_p <= 1`: the expert time per
   layer equals the closed form (the busiest plane's page count × `tR`, plus one page of
   arithmetic) within 1%.
4. With the flash part set to zero time, the token time equals the DRAM closed form (bytes over
   bandwidth, or the compute roofline if larger) within 1%.
5. With ECC on, RBER above 0, `t_dec` = 0 and unlimited decoders, the token time equals the
   RBER-0 time within 1%.
6. Numerical check (section 2.8): computing on raw data and then correcting gives the same
   outputs as computing on corrected data, within rounding, and every flipped scale bit is caught
   before the scale is applied. If this fails for a reason other than a coding bug, that is a
   finding against claim (C).

**Success: the claim is supported if all four hold.**

- **S1 (A: sensing sets the time, and it pays off).** At each preset's baseline, the expert part
  is within 15% of the formula (`ρ <= 1.15`), and computing in flash gives at least 3× the tokens
  per second of the transfer baseline in its best case.
- **S2 (B: layout).** With L1, `η <= 1.05` at every routing popularity in the sweep, and L1 is
  faster than both L2 and L3 at each preset's baseline.
- **S3 (C: ECC is cheap where the decoders keep up).** With compute-then-correct, `σ_ecc <= 1.05`
  at every grid point with `κ <= 0.5`.
- **S4 (C: decoder throughput sets the ECC cost).** Where `κ >= 2`, `σ_ecc` is within 25% of `κ`
  for both ECC variants.

**Stop: write up what we have and do not proceed to Phase 4 if any of these hold.**

- **X1 (computing first adds nothing).** Compute-then-correct and in-order check-then-compute
  differ by less than 2% at every grid point. The case for computing first would then rest on
  area or energy, which version one does not model. Section 7 notes where X1 is likely to
  trigger.
- **X2 (flash is not the limit).** The DRAM part is more than half the token time for every
  preset at baseline. Placement, not the flash design, is then the question (item 7.4).
- **X3 (conclusion rests on an unknown).** S1 or S3 flips between true and false across the
  plausible range of the least-supported parameters: latches per plane, decoders per die and
  `t_dec`. Real device figures are needed first, and more modeling would not help.
- **X4 (simulator adds nothing).** Every result matches the closed forms (`f_active × T_sweep`
  and `κ`) within 2%. The result is then a formula and a plot, not a simulator.

The claim is **refuted** if any of S1 to S4 fails with gates 1 to 5 passing, or if gate 6 fails
for a reason other than a coding bug. That outcome is recorded as the result. The plan is not
adjusted after the fact.

> Note added on 2026-12-13: the criteria above are unchanged, and the outcome under them is the
> recorded result (status line). Revision 1 (`docs/criteria-r1.md`) is a separate, later
> proposal judged beside them. It does not replace this section.

## 5. Scope of version one

**In:**

- Decode only, batch 1, one device, and the three presets. The 1T K2 model runs on every preset,
  K2-phone also runs on the phone, and Kimi K3 also runs on the car, under placement P1.
- An event-driven simulator of the planes (sensing, latches, datapath, the cap on concurrent
  sensing), the flash I/O and controller, the decoders, and the main chip's DRAM-bound part.
- The three layouts, with synthetic routing popularity, uniform and Zipf-like.
- ECC with a hard-decision BCH-class code: syndromes, decoder queueing and latency, corrections,
  latch holding, the uncorrectable fallback, and the three variants.
- Bit errors: injection, tracking to the weight and bit, clustering, and the numerical check.
- KV-cache and weight reads charged against DRAM bandwidth, and for K3 the KDA state's reads and
  writes.
- The transfer baseline, the no-ECC bound, and the all-in-DRAM reference.
- Per-token latency distribution (p50 and p99), for drones and cars.
- Event counts per token: pages sensed, MAC operations, DRAM bytes, flash I/O bytes, decodes.
  They are not turned into joules, because per-event energies have no source yet.

**Out, deliberately:**

- **The datacenter configuration** of the 2026-11-10 draft: HBF stacks beside an accelerator,
  with its dense and MoE prefetch questions. It can return as a later phase.
- **Model quality** effects of the INT4 and INT8 formats, or of leaving errors uncorrected.
  Measuring them needs the real weights.
- **Read disturb, retention, refresh and temperature** as mechanisms. They enter only through
  the RBER and `tR` sweeps.
- **Writes and endurance.** Experts are written once, at install or update.
- **Area, cost and power** of the datapath and decoders.
- **Attention projections or the LM head in flash** (placement P2). Decided after the
  version-one results.
- **K3's KDA layers on the flash side** (placement P3), unless approved (section 7).
- **K3's vision encoder.** Text decode only.
- **Prefill, batches above 1, speculative decoding and request scheduling.** Speculative decoding
  is the next sweep axis: checking `k` draft tokens senses the union of their experts once and
  uses each sensed page `k` times.
- **LDPC and soft-decision decoding.** Version two.
- **Measured K2 routing.** To be found later; version one uses synthetic popularity.
- **Real flash measurements.** Optional in Phase 4 only.
- **FTL and garbage collection.**

## 6. Deliverables of Phase 2 (version one written, 2026-12-13)

| Item | Form | Version one |
| --- | --- | --- |
| Simulator core | Python 3 package with no simulation framework (item 7.2): standard-library event queue (`heapq`), NumPy for sampling, seeded RNG | `hbf_sim/` |
| Config | one YAML or TOML file per sweep, and one per preset and die point; every device value tagged `uncalibrated` | `configs/` (TOML). Open items are marked as placeholders there and in every result row (`hbf_sim/placeholders.py`) |
| Tests | `pytest` for gates 1 to 6 and the limiting cases | `tests/`: 87 tests pass |
| Sweeps | scripts that write CSV results | `configs/sweeps/` (eight sweeps) and `python -m hbf_sim sweep`. Results are in `results/*.csv` (1,908 runs), and the criteria report is `results/criteria.md` |
| Plots | matplotlib: tokens per second against `T_sweep` for each preset, with the transfer baseline; `η` and time per layout against routing popularity; `σ_ecc` against RBER and decoders per die, for each ECC variant; a map of the binding resource (sensing, DRAM, I/O, decoders) | `results/plots/`, plus `σ_ecc` against `κ`. The binding-resource map covers the ECC grid |
| CI | GitHub Actions: tests, plus a reduced sweep on every push | `.github/workflows/ci.yml` |

## 7. Decisions on the open questions

The eight open questions of the 2026-12-11 revision were answered on 2026-12-12 in another of
the user's chats, and the answers were relayed from there. Each item names where it is applied.

1. **Thresholds.** As proposed: 3× and 15% (S1), 5% (S2), 5% (S3), 25% (S4), and 2% (X1, X4).
   The answer adds that X1 is likely to trigger; see the note below.
2. **Language.** Python, with no simulation framework (section 6).
3. **K2 shape.** Check it against the published `config.json` before starting. Done on
   2026-12-12: every value matches (section 2.2). The check also corrected the format: K2
   Thinking quantizes only the routed experts. K2 is the MoE anchor, and no dense reference model
   is needed.
4. **Placement.** The shared expert goes in flash. Attention projections and the LM head stay in
   DRAM in version one; placement P2 is decided after the results (sections 2.3 and 5).
5. **Phone capacity.** Keep the 1T shape and report the flash it needs: about 572 GB of pSLC,
   which is about 1.7 TB of TLC or 2.3 TB of QLC silicon, more than phones carry today as far as I
   know. Also run a smaller K2-shaped model on the phone: K2-phone (section 2.2).
6. **Routing.** Synthetic popularity, uniform and Zipf-like, in version one; measured K2 routing
   is to be found later (sections 2.5 and 3).
7. **ECC code.** A hard-decision BCH-class code. On a read failure the page is sensed again, and
   then the codeword goes to the controller. LDPC is left for version two (sections 2.7 and 5).
8. **Batch.** Batch 1 only. Speculative decoding is the next sweep axis (section 5).

**Note on X1.** The answer expects X1 to trigger. As written, X1 needs the two ECC variants
within 2% of each other at every grid point, and I expect that to fail, so that X1 would not
trigger. At `β_p` = 1 and RBER 1e-5, in-order checking stalls each page by about 2.6 µs on
average, 13% of `tR`; at RBER 1e-4, by about 18 µs. At each preset's baseline (`β_p` = 0.5,
RBER 1e-6 or 1e-5), the stalls fit in the datapath's 10 µs of slack per page, and I expect the
two variants to be within 2%. Judged at the baselines only, X1 would likely trigger. X1 stays as
written unless the open item below decides otherwise.

**Kimi K3 (requested on 2026-12-12).** After these answers, the user asked in the same chat to
add Kimi K3 as the second model for the car and robot presets; the phone keeps K2 and K2-phone.
K3 is in sections 2.1 to 2.3 and 3, checked against its published config.

**Still open.** The plan was approved on 2026-12-12 with these items left open:

- **Real parts for the presets.** The first part of the old question 5, which real phone, drone
  and car parts anchor the numbers in section 2.1, was not answered.
- **K2-phone's depth.** 15 layers is my proposal (section 2.2).
- **K2-phone, K3 and the criteria.** Proposed: the criteria judge the 1T K2 model, and K2-phone
  and K3 runs are reported (section 4). By my estimate K2-phone beats the transfer baseline by
  only about 2× on two dies (3.8× on four at half fill), and K3 under P1 spends about half its
  token time or more on DRAM (section 1; `docs/notes.md`).
- **The shared experts in BF16, as released,** as a sweep point (section 2.2).
- **Where X1 is judged:** at every grid point, as written, or at each preset's baseline.
- **A robot preset.** The K3 request named car and robot presets; the plan has phone, drone and
  car. K3 runs on the car only until a robot preset and its figures are defined.
- **K3's fill on the car.** Proposed: full fill, 32 TLC dies, the least silicon; half fill, 64
  dies, as a sweep point.
- **Placement P3 for K3:** in version one, or decided after the results like P2 (section 2.3).

## 8. Revisions

### 2026-12-11: from the 2026-11-10 draft

- **The claim.** It was that prefetch hides HBF read latency when weights move to an accelerator,
  and that MoE routing breaks this unless routing is predicted (the survey's open gap 1). It is
  now computing in flash, section 1.
- **The old model** is kept as the transfer baseline (section 2.9), with edge interfaces instead
  of HBF stacks. Its two validity gates remain, as gates 1 and 2.
- **Set aside:** the datacenter configuration (512 GB stacks at 0.4 to 3.0 TB/s beside an
  accelerator), the dense ~70B reference model, the `(L, p)` sweep, and that draft's success and
  stop criteria S1 to S3 and X1 to X3. The labels S1 to S4 and X1 to X4 above are new criteria.
- **Moved into scope:** plane layout, ECC and bit errors, which that draft left out; KV-cache
  reads, which it did not charge.
- An intermediate revision on 2026-12-11 (commit 30d4209) added the edge configuration as a
  section 7 on top of the old plan. This revision folds that material in and makes it the main
  claim.

### 2026-12-12: the answers applied

- Section 7 records the eight answers in place of the open questions, and lists what is still
  open.
- Section 2.2: the K2 shape is checked against the published config. The weight formats follow
  K2 Thinking's release, which quantizes only the routed experts, and the plan's two departures
  from it are stated. K2-phone is added for the phone.
- Section 1: an expected result for the smaller model.
- Section 3: new rows for the shared-expert format, the batch size and the ECC code; the rows for
  the model shape and the expert format now cite the config.
- Sections 4 and 5: the thresholds are recorded as accepted; S1 says which model it judges, and
  X1 points to the note in section 7. Placement P2, LDPC, speculative decoding and measured
  routing are listed as later work.
- The draft mark stays until the plan is approved.

### 2026-12-12: Kimi K3 added

- Section 2.2: K3 is the car's second model, checked against its published config, model card
  and model code; its formats are stated beside K2's.
- Section 2.1: a column of models per preset; K3 on the car at full fill (proposed). There is no
  robot preset yet.
- Sections 2.3 to 2.7: K3 under P1; placement P3 is described; the datapath takes MXFP4; K3's
  MoE layer sends two input vectors; rules 1 and 2 cover SiTU-GLU's up outputs and MXFP4's
  scales.
- Sections 1, 3, 4 and 5: an expected result for K3; new rows for K3's format and the placement;
  the criteria judge the 1T K2 model, with K2-phone and K3 reported (proposed); P3 and K3's
  vision encoder are out of version one.
- Section 7: the request, three more open items, and the item on the criteria widened to K3.

### 2026-12-12: approved

- The plan was approved on 2026-12-12. The status line says so, and the draft mark is gone.
- The items in section 7's "Still open" list stay open. No robot preset is added: none has
  figures yet.
- No simulator code has been written.

### 2026-12-13: Phase 2 version one

- The status line and section 6 now say where version one and its results are.
- Nothing else in the plan changed. Section 4 says the plan is not adjusted after the fact, so
  the criteria, thresholds and parameters stand as approved. The version-one results raise the
  following points against the plan's own wording. They are recorded in `docs/notes.md`
  (2026-12-13) and left for the user to decide:
  - Gate 3's closed form needs both phases' busiest planes at `β_p` = 1.
  - `κ` leaves out the uncorrectable fallback, which is where S3 fails.
  - In-order checking is latency-bound, which is where S4 fails.
  - S2 does not name a statistic over layers.
  - X1 depends on which in-order design it is compared against and on where it is judged.

### 2026-12-13: outcome recorded, revision 1 of the criteria, public device figures

Asked for in a relay from the user's other chat on 2026-12-13.

- **Status line:** it now records the result under section 4 as written: the claim is refuted
  (S3 and S4 fail), X3 triggers, and by the stop rule the next step is a write-up, not the next
  phase.
- **Section 4:** its text is unchanged. A note at its end points to revision 1.
- **Revision 1 of the criteria:** `docs/criteria-r1.md`, kept apart from section 4. It changes
  three items:
  - S3' counts the uncorrectable fallback in its load estimate (`κ' = κ + κ_fb`);
  - S4' judges compute-then-correct only;
  - X3' uses S3'.

  It is judged beside section 4 in `results/criteria_r1.md`. Under it S1 to S4 hold and X3
  still triggers. It awaits the user's decision.
- **Section 3:** the Source column of two rows, latches per plane and `t_dec`, now points to the
  public figures in `docs/notes.md` (2026-12-13). Values and statuses are unchanged.
- **Code:** the criteria report gained `--revision 1` (`hbf_sim/criteria.py`). The simulator,
  the configs and the results CSVs are unchanged.

### 2026-12-13: the write-up

Asked for by the user on 2026-12-13.

- **Status line:** it points to the write-up, `docs/writeup.md`. The write-up gives the recorded
  result, revision 1 beside it, what X3 turns on, and the speed exploration, which goes into the
  write-up only.
- Nothing else changed. The criteria (section 4), the scope (section 5) and the parameters stand
  as approved.
