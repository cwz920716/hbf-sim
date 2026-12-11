# hbf-sim: notes and decision log

This file records decisions and the state at the end of each session. Findings about HBF itself
go into the survey doc (*High Bandwidth Flash for LLM Inference: Survey and Open Gaps*), not here.

Format: newest first. Each decision says **what** was decided, **why**, and its **status**
(proposed, approved, or superseded).

---

## 2026-12-11: Plan refocused on computing in flash

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- Two directions came in this session. The first added an edge configuration: phone, drone and
  car presets running a K2-shaped 1T MoE, with the experts in pSLC flash, digital arithmetic
  beside each plane, and ECC computed first and corrected after. Commit 30d4209 added it as plan
  section 7. The second made computing in flash the plan's main claim, with plane layout, ECC and
  bit errors at the center. `docs/plan.md` is restructured around it; its section 8 lists what
  changed.
- Decisions D9 to D19 keep the numbers they had in commit 30d4209. D9, D11, D13, D15, D16 and
  D17 were revised for the refocus; D20 to D22 are new. The 2026-11-10 entry marks which of its
  decisions are superseded.
- Phase 1: **the plan is still a draft, waiting for approval.**
- Phase 2: not started. No code exists.
- The K2 shape could not be checked: huggingface.co was not reachable from this session. The
  values below are recalled.

### Decisions (all proposed, pending approval)

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D9 | The main claim is computing in flash at the edge, in three parts: (A) plane sensing sets the expert time, which beats moving the experts; (B) striping split by output keeps the planes balanced; (C) computing first and correcting afterwards is exact and keeps ECC nearly free while the decoders keep up (plan section 1) | Directions given on 2026-12-11 | proposed |
| D10 | Placement P1: routed and shared experts in flash; attention, layer-0 FFN, routers and LM head in DRAM; embedding rows from ordinary flash; KV cache in DRAM, with its reads charged | Experts are 99% of the parameters. DRAM bandwidth is scarce on these devices, so KV-cache reads cannot be free | proposed |
| D11 | Layout L1 (striped, split by output, one row per output value) is proposed; L2 (split by input) and L3 (grouped by die) are compared, under synthetic routing popularity | Layout is now a main topic. L1 needs no sums across planes, and skewed routing cannot unbalance it | proposed |
| D12 | Expert weights INT4 with a 16-bit scale per 32 (4.5 bits); DRAM-resident weights INT8; activations BF16 | K2 Thinking's INT4 release, as recalled. INT8 keeps the DRAM part at about 7.9 GB, which fits a 16 GB phone | proposed |
| D13 | Compute-then-correct as in plan section 2.7: one pass for arithmetic and syndrome; error positions back from a shared decoder; `Δw · x` subtracted; corrections before the next nonlinearity; scales cleared before they are applied, with per-group sums waiting; raw pages latched until cleared; re-sense and controller for uncorrectable codewords | Exact because the arithmetic is linear in the weights; scales are the one place where a raw error is unbounded | proposed |
| D14 | Compare three ECC variants: none, in-order check-then-compute, compute-then-correct (corrections before SiLU or pushed through it) | The gain from computing first cannot be measured without a baseline | proposed |
| D15 | State results through `W`, `T_sweep`, `ρ`, `η`, `β_p`, `κ` and `σ_ecc` | `T_sweep` folds page size, `tR` and plane count into one axis; `κ` predicts where decoding sets the pace; `η` measures layout balance | proposed |
| D16 | Exit criteria: gates 1 to 6, S1 to S4, X1 to X4 (plan section 4) | Fixed before any results, so the plan cannot be tuned to fit them | proposed |
| D17 | Scope as in plan section 5: layout, ECC and bit errors in; the datacenter configuration, model quality, read disturb, retention, refresh, writes, area, power and placement P2 out | Keeps version one to time per token for computing in flash | proposed |
| D18 | Check routing prediction once (on and off at baseline) instead of sweeping it | `W` is large, and the shared expert fills the free latches without prediction (estimate below) | proposed |
| D19 | Device presets and die points are placeholders, tagged uncalibrated | No cited parts yet (plan question 7.5) | proposed |
| D20 | Keep the 2026-11-10 prefetch model only as the transfer baseline, with edge interfaces, and give it routing known one layer ahead without error, its best case | The comparison should be against the strongest version of moving the weights | proposed |
| D21 | Set aside the datacenter configuration (HBF stacks beside an accelerator), the dense reference model and the `(L, p)` sweep | The focus moved to computing in flash at the edge | proposed |
| D22 | Bit errors: independent flips at RBER, plus a clustered variant; each tracked to its codeword, weight and bit; a numerical check of the correction rules on synthetic matrices (plan gate 6) | Bit errors are now a main topic, and the check tests that correcting afterwards is exact | proposed |

### Kimi K2 shape as recalled (not checked against the published config)

| Field | Value |
| --- | --- |
| Layers | 61; the first is dense |
| Hidden size | 7,168 |
| Dense FFN hidden size (layer 0) | 18,432 |
| Routed experts per MoE layer | 384, 8 active per token |
| Shared experts per MoE layer | 1 |
| Expert hidden size | 2,048 (SwiGLU) |
| Attention | MLA, 64 heads; query rank 1,536; KV rank 512; head dimensions 128 (no position), 64 (rotary), 128 (value) |
| Vocabulary | 163,840; embedding and LM head not tied |
| Context | 128K |
| Published totals | about 1T parameters, 32B active per token |
| K2 Thinking | INT4 weight-only for the MoE parts, from quantization-aware training; group size 32 as I recall, to check |

Derived from that shape (my arithmetic; redo once the shape is checked):

| Quantity | Value |
| --- | --- |
| Parameters per expert | 3 × 7,168 × 2,048 = 44.0M |
| Routed experts | 60 × 384 = 23,040 experts, 1,014.7B parameters |
| Shared experts | 60 experts, 2.64B |
| MLA attention | 101.1M per layer, 6.17B over 61 layers |
| Layer-0 dense FFN | 0.40B |
| Routers | 0.17B |
| Embedding, LM head | 1.17B each |
| Total | about 1,026B, consistent with "1T" |
| Active per token | about 31.7B (attention, 9 experts per MoE layer, layer-0 FFN, routers, LM head), consistent with "32B" |
| All expert weights at 4.5 bits | 572 GB (24.8 MB per expert) |
| Expert bytes active per token | 13.4 GB (9 experts × 60 layers × 24.8 MB) |
| `f_active` | 9/385 = 2.34% |
| DRAM-resident weights | 7.90B parameters, 7.9 GB at INT8 |
| KV cache (MLA, BF16) | (512 + 64) × 61 × 2 B = 70 KB per token of context; 0.58 GB at 8K |
| Vectors per MoE layer (L1) | `x` 14 KB in; `h` 36 KB out and back in; outputs 14 KB out |

### Back-of-envelope (my estimates, not sourced)

All of these use the recalled shape and the placeholder device figures of plan sections 2.1 and
3.

**Flash part per token** (layout L1, perfect striping, no tails):

| Die point, fill | Dies, planes | Summed sensing bandwidth | `W` per layer | Flash part per token |
| --- | --- | --- | --- | --- |
| QLC, full (phone) | 9, 54 | 44 GB/s | 252 | 302 ms |
| TLC, full (drone) | 13, 78 | 64 GB/s | 175 | 209 ms |
| TLC, half (car) | 25, 150 | 123 GB/s | 91 | 109 ms |
| Read-optimized, full | 17, 272 | 223 GB/s | 200 | 60 ms |

**Whole token**, adding the DRAM part (7.9 GB of weights plus 0.58 GB of KV cache at 8K) and
about 3 ms of I/O round trips (about 50 µs per layer). The transfer baseline is in its best case:
routing known a layer ahead, so streaming overlaps attention.

| Preset | DRAM part | Computing in flash | Transfer baseline, preset interface | Ratio | DRAM share |
| --- | --- | --- | --- | --- | --- |
| Phone | 113 ms | 418 ms (2.4 tokens/s) | 3.34 s | 8.0× | 27% |
| Drone | 85 ms | 297 ms (3.4 tokens/s) | 1.91 s | 6.4× | 29% |
| Car | 34 ms | 146 ms (6.9 tokens/s) | 0.96 s | 6.5× | 23% |

- At equal bandwidth, the transfer baseline would win: when routing is known ahead it overlaps
  streaming with attention, and computing in flash cannot at batch 1. Computing in flash wins on
  bandwidth. With stream-through, the transfer baseline would need an interface of about 32 GB/s
  (phone), 45 GB/s (drone) or 92 GB/s (car) to match it, 6.4× to 8× the presets' interfaces.
  When the streamed experts pass through DRAM (written, then read), the phone and the drone cannot
  match it at any interface speed: DRAM alone then takes 0.47 s and 0.35 s per token.
- A device whose DRAM could hold the whole model (none can) would take 291, 219 and 87 ms per
  token. Computing in flash comes within 1.4× to 1.7× of that.
- `tR` spread: with CV 0.2, one plane's layer time varies by 1.3% to 2.1%. In a Monte Carlo check,
  the slowest plane runs about 3% (phone), 4% (drone) and 6% (car) over the mean. That is the main
  tail `ρ` should show.
- Routing: sensing ahead hides at most 3 waves (the free latches) out of 91 to 252, a few percent
  of the flash part. The shared expert is 1/9 of each layer's pages per plane, 10 to 28 pages, so
  it alone can fill those latches with no prediction.
- Capacity: 572 GB of pSLC is 1.72 TB of TLC or 2.29 TB of QLC silicon. Phones ship with up to
  about 1 TB today, as far as I know (not checked). The phone is the tightest preset.

**Layouts** (uniform routing; Zipf-like popularity with exponent 1 changes these by under 10%,
because experts are dealt to dies by popularity rank):

| Preset (die point, fill) | L1 `W` | L3: chosen experts on the busiest die | L3 `W` | L3 / L1 | L2 extra time, dies sum their planes first | L2 extra time, no on-die sums |
| --- | --- | --- | --- | --- | --- | --- |
| Phone (QLC, full) | 252 | 2.5 | 648 | 2.6× | 6 to 12 ms per token | 36 to 71 ms per token |
| Drone (TLC, full) | 175 | 2.2 | 571 | 3.3× | 9 to 17 ms per token | 52 to 103 ms per token |
| Car (TLC, half) | 91 | 1.8 | 454 | 5.0× | 17 to 33 ms per token | 99 to 198 ms per token |

- L2's ranges are for partial sums of 2 or 4 bytes over 8 GB/s of flash I/O. L1 sends about 3 ms
  per token of vectors in total.
- L3 is worst where there are most dies: 8 chosen experts land on at most 8 of them, and the
  busiest die carries about two.

**ECC** (1 KB codewords plus 224 parity bits at `t` = 16, 16 codewords per 16 KB page, 2 decoders
per die at 2 µs):

| RBER | P(codeword has an error) | `κ`, TLC die | `κ`, read-optimized die | In-order stall per page | Uncorrectable per token, `t` = 8 | Uncorrectable per token, `t` = 16 |
| --- | --- | --- | --- | --- | --- | --- |
| 1e-6 | 0.8% | 0.04 | 0.11 | 0.27 µs | ~0 | ~0 |
| 1e-5 | 8.1% | 0.39 | 1.0 | 2.6 µs | ~1e-8 | ~0 |
| 1e-4 | 57% | 2.7 | 7.3 | 18 µs | 3.6 | ~1e-9 |
| 1e-3 | ~100% | 4.8 | 12.8 | 32 µs | 6 million | 79,000 |

- The read-optimized die senses about 2.7× more data per second than the TLC die, so it needs
  about 2.7× the decoding: it reaches `κ` ≈ 1 already at 1e-5.
- In-order checking stalls the datapath by about (erroneous codewords per page × `t_dec`) per
  page. It falls behind computing first when that exceeds the datapath's slack, `(1 − β_p) × tR`,
  which is 10 µs at baseline. So I expect no difference at the presets' baseline RBER, and a large
  one at 1e-4, or at 1e-5 with `β_p` near 1.
- At 1e-3, even `t` = 16 leaves about 0.6% of codewords uncorrectable. That stress point is
  expected to break, and `t` = 32 is needed there.
- About 11% of the expert bits are scales (16 of every 144). Under rule 2 of plan section 2.7 a
  flipped scale bit waits for decoding before the scale is applied, but the per-group sums wait
  in registers, so the arithmetic itself does not stall.

### Open questions (to resolve at approval)

See `docs/plan.md` section 7: the thresholds, the language, the K2 shape check, placement,
presets and phone capacity, routing traces, the ECC code, and batch size.

### Discrepancies to keep in view

- The K2 shape and the K2 Thinking format are from memory. Every number above that depends on
  them must be redone once they are checked.
- No figure in this plan comes from the survey. The survey's HBF figures (1.6 TB/s per stack,
  `tR` of 1 to 30 µs) describe stacks beside an accelerator and are not reused for edge flash.
- The pSLC figures (`tR`, planes, page size, latches, RBER) and the device presets have no
  sources yet.
- Routing popularity is synthetic. L3's penalty depends on it; L1's balance does not.
- Computing first and out-of-order checking should time almost the same: both keep the raw
  codeword until it is decoded. If computing first wins against in-order checking, test the
  out-of-order variant before crediting the win to computing first.
- `σ_ecc` is measured on the flash part only; the DRAM part would otherwise dilute it.

---

## 2026-11-10: Phase 1 kickoff

### State at end of session

- Phase 0: repository created (README, BSD-2 license). Branch `ccr-d216175d-49nuf7`.
- Phase 1: `docs/plan.md` and this file are drafted. **Waiting for approval.**
- Phase 2: not started. No code exists.

### Decisions (all proposed, pending approval)

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D1 | The claim to test: prefetch hides `tR` when `T_look >= tR + S/B`, and MoE routing breaks this unless routing is predicted early | The survey's open gap 1, picked as the one most directly testable by simulation | superseded by D9 (2026-12-11) |
| D2 | State results in dimensionless ratios `λ = T_look/(tR + S/B)`, `β = (S/B)/T_compute`, and slowdown `σ` | Keeps conclusions valid while the uncalibrated device numbers change | superseded by D15 (2026-12-11); `λ` and `β` still describe the transfer baseline |
| D3 | Baseline device: 1.6 TB/s, `tR` = 10 µs, 4 KB pages, 512 GB per stack; all tagged uncalibrated | The middle of the published ranges (spec, Ma and Patterson Table 3, DASH) | superseded by D21 (2026-12-11) |
| D4 | Model flash parallelism as one cap `Q` on outstanding page reads, and sweep it | No published per-die or per-plane figures for HBF. Little's law gives about 3,900 reads in flight at baseline | proposed; now for the transfer baseline only (D20) |
| D5 | Latency distribution: lognormal, CV 0.2 baseline | Placeholder assumption, no source. Swept to CV 0 and 0.5 | proposed; now also used for pSLC `tR` |
| D6 | Exit criteria: S1 to S3 for success, X1 to X3 for stop (see plan section 3) | Fixed before any results, so the plan cannot be tuned to fit them | superseded by D16 (2026-12-11) |
| D7 | Version one leaves out endurance, writes, power, reliability, FTL, interconnect detail, prefill, real flash | Keeps version one to the latency-hiding question only | superseded by D17 (2026-12-11) |
| D8 | Python, `heapq` event queue, NumPy, matplotlib, pytest, GitHub Actions | Small, dependency-light, and runs in CI on every push | proposed |

### Back-of-envelope behind the claim (my estimates, not sourced)

These numbers explain why the dense case is expected to pass and the MoE case to be the
interesting one. They will be replaced with cited model shapes before use.

- **Dense, ~70B parameters at 8 bits, ~80 layers.** About 0.9 GB per layer, so about 0.55 ms to
  stream one layer at 1.6 TB/s. That is about 50x a 10 µs `tR`. One layer of lookahead hides
  latency easily, and `λ` is far above 1.
- **Fine-grained MoE expert of ~40 MB at 8 bits.** About 25 µs to transfer at 1.6 TB/s, which is
  the same order as `tR`. The router's output arrives only microseconds before the experts run,
  so `λ` falls below 1 without prediction.

### Open questions (to resolve at approval)

See `docs/plan.md` section 6 (section 7 since the 2026-12-11 revision): the exit thresholds, the
language and framework, the batch-size axis, and which public models anchor the reference shapes.

### Discrepancies to keep in view

- The bandwidth assumption differs: papers use 1.6 TB/s per stack, while the spec grades span
  0.4 to 3.0 TB/s. This is handled by sweeping all three grades.
- Read latency is "1,000s of ns" in Ma and Patterson Table 3, versus about 1 to 30 µs per DASH.
  These are consistent, and the sweep covers both, plus 100 µs as a stress point.
- The survey draws on abstracts and excerpts. Check a paper before quoting a specific number from it.
