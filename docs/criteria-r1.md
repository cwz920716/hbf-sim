# hbf-sim: exit criteria, revision 1

Status: **revision, written on 2026-12-13 after the version-one results were known. It awaits
the user's decision.** It does not replace plan section 4, which stays as written. Under
section 4 the claim is refuted (S3 and S4 fail) and stop condition X3 triggers. That is the
recorded result (plan status line, `docs/notes.md`). Revision 1 is judged beside it on the same
runs, in `results/criteria_r1.md` (`python -m hbf_sim criteria results --revision 1`).

The request, relayed from the user's other chat on 2026-12-13, had three parts:

- record the outcome as the plan words it;
- write a revised version of the criteria, marked as a revision and kept apart from the
  original;
- judge the existing sweeps again under it and set the two results side by side.

## Why a revision

Version one showed two things the criteria did not foresee (`docs/notes.md`, 2026-12-13,
findings 2 and 3).

- **S3's estimate leaves out the fallback.** κ counts decoder time only. At RBER 1e-3 about 9%
  of pages hold a codeword with more than `t` errors. Each such page is sensed again and then
  waits for the controller. S3 failed at exactly these six points, with σ_ecc 1.13 to 1.18 at
  κ = 0.3. Everywhere else the worst σ_ecc with κ ≤ 0.5 is 1.025.
- **S4 failed on the comparison design, not on the claimed one.** In-order checking stalls the
  datapath for each decode. Its cost therefore follows decode latency, not decoder throughput,
  and its σ_ecc runs up to 104% above κ. Compute-then-correct, which claim (C) is about, stays
  within −5.1% to +5.7% of κ at all 138 points with κ ≥ 2.

Revision 1 changes what S3 estimates and what S4 judges. It changes nothing in the simulator,
the parameters or the sweeps.

## The revised criteria

These stay as in plan section 4:

- gates 1 to 6;
- S1, S2, X1, X2 and X4;
- the thresholds;
- the refutation rule and the stop rule.

Three items change. Each is marked with a prime.

- **S3' (C: ECC is cheap where the decoders and the fallback keep up).** With
  compute-then-correct, `σ_ecc <= 1.05` at every grid point with `κ' <= 0.5`, where
  `κ' = κ + κ_fb`.
- **S4' (C: decoder throughput sets the cost of computing first).** Where `κ >= 2`, `σ_ecc` is
  within 25% of `κ` with compute-then-correct. In-order checking is reported beside it, not
  judged.
- **X3'.** As X3, with S3' in place of S3.

| Quantity | Definition |
| --- | --- |
| `f_fb` | Share of pages that hold an uncorrectable codeword: `1 − (1 − P_unc)^(codewords per page)`. `P_unc` is P(more than `t` errors in a codeword), from the code model. With clustered errors: 0.9 × (value at the RBER) + 0.1 × (value at 10× the RBER) |
| `κ_fb` | The fallback's time per page, in units of `tR`: `f_fb × (1 + t_ctrl / tR)`. Each such page is sensed once more and then waits `t_ctrl` for the controller (plan section 3). Neither is assumed to be hidden |
| `κ'` | `κ + κ_fb` |

Like κ, `κ'` is a closed form, known before a run. S4' keeps κ. With compute-then-correct the
decoders and the fallback are separate resources, so the time follows the larger load, not the
sum.

## Result on the version-one runs

| Criterion | Plan section 4, as written | Revision 1 |
| --- | --- | --- |
| S1 | holds | holds |
| S2 | holds (mean per layer) | holds (mean per layer) |
| S3 / S3' | **fails**: 6 of 213 points above 1.05 | holds: 0 of 207 points above 1.05; worst σ_ecc 1.025 |
| S4 / S4' | **fails**: in-order, 21 of 138 points outside ±25% | holds: compute-first, −5.1% to +5.7% at 138 points |
| X1 | does not trigger (as written) | does not trigger |
| X2 | does not trigger | does not trigger |
| X3 / X3' | **triggers**: S1 and S3 flip across latches, S1 across `t_dec` | **triggers**: S1 and S3' flip across latches, S1 across `t_dec` |
| X4 | does not trigger | does not trigger |
| Claim | **refuted** as worded | supported under revision 1 |
| Stop rule | applies (X3) | applies (X3') |

X3 triggers under both versions, so the plan's rule is the same either way: write up what we
have and do not go on to the next phase.

## What to keep in mind

- **Revision 1 was chosen knowing the results.** S3' drops exactly the six points where S3
  failed, and S4' drops the variant that failed S4. Neither change touches the design or the
  simulator. That is why revision 1 stays beside section 4 and does not replace it.
- **κ_fb is conservative.**
  - It counts 3.5 `tR` per re-read page (`tR` = 20 µs, `t_ctrl` = 50 µs).
  - The runs cost 1.4 to 2.0 `tR` per re-read page, because the latches hide part of the
    controller's time.
  - Counting the extra sense alone (1 `tR`) would leave S3' failing at the same six points
    (σ_ecc up to 1.181 at κ + `f_fb` = 0.39).
- **S2 is still read on the mean per layer** (open item). On the busiest layer it fails at the
  car under both versions, and the claim would then be refuted under both.
- **X3 does not depend on the revision.** Public datasheets and papers support a floor of 2
  latches per plane (`docs/notes.md`, 2026-12-13). With the latch range starting at 2, X3 still
  triggers under both versions, on `t_dec`: at 10 µs the drone and the car reach ρ 2.1 and 2.2.
