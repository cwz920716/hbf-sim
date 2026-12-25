# Exit criteria: plan section 4 and revision 1, side by side

Status: **uncalibrated**. Every device figure is a placeholder or an assumption (plan sections 3 and 7), so these verdicts are about the model, not about real parts. Gates 1 to 6 are the tests (`pytest`).

Revision 1 (`docs/criteria-r1.md`) was written on 2026-12-13, after the version-one results were known. It does not replace plan section 4: the outcome under section 4 is the recorded result, and revision 1 is shown beside it. `results/criteria.md` is the full report under section 4.

| Criterion | Plan section 4, as written | Revision 1 | Changed in revision 1 |
| --- | --- | --- | --- |
| S1 | holds | holds | no |
| S2 | holds | holds | no |
| S3 | FAILS | holds | load estimate counts the fallback: kappa' = kappa + f_fb (1 + t_ctrl / tR) |
| S4 | FAILS | holds | judged for compute-then-correct only; in-order reported |
| X1 | does not trigger | does not trigger | no |
| X2 | does not trigger | does not trigger | no |
| X3 | TRIGGERS | TRIGGERS | uses S3' in place of S3 |
| X4 | does not trigger | does not trigger | no |
| **Claim** | refuted as worded: S3, S4 fail | supported under revision 1: S1 to S4 hold | |
| **Stop conditions** | X3 triggers | X3 triggers | |

A stop condition triggers under both versions (X3 under section 4, X3 under revision 1), so the plan's stop rule applies either way: write up what we have and do not go on to the next phase.

## S3 (revision 1): ECC is cheap where the decoders and the fallback keep up: holds

with compute-then-correct, sigma_ecc <= 1.05 wherever kappa' <= 0.5.

- cfirst (judged): 207 points with kappa' <= 0.5; worst sigma 1.025 (car, RBER 1e-05, 8 decoders, t_dec 10 us, beta_p 1); 0 above 1.05
- through (reported): 204 points with kappa' <= 0.5; worst sigma 1.020 (car, RBER 1e-05, 8 decoders, t_dec 10 us, beta_p 1); 0 above 1.05
- 6 compute-first points with kappa <= 0.5 have kappa' > 0.5 and leave the judged set (6 of the 6 above 1.05 under section 4): RBER 0.001; fallback share 9.2% estimated, 9.0% measured; kappa 0.300, kappa' 0.621; sigma 1.126 to 1.181

## S4 (revision 1): decoder throughput sets the ECC cost: holds

with compute-then-correct, sigma_ecc within 25% of kappa wherever kappa >= 2.

- inorder (reported): 138 points with kappa >= 2.0; sigma/kappa - 1 from -29.3% to +103.9%; 21 outside +-25%
  - 12 above with slow decoding (t_dec 10 us, 8 decoders per die, RBER 0.0001, 0.001): each codeword with errors stalls the datapath for a whole decode, so latency, not decoder throughput, sets the time
  - 6 above where most pages take the fallback (2048 B codewords, t 8, 16, RBER 0.001; up to 100% of pages): the datapath waits out each extra sense and the controller
  - 3 below: 512 B codewords with t 8, RBER 0.001; up to 60% of pages take the fallback, and in-order checking stops decoding a page at its first uncorrectable codeword, so the die's decoders do less than kappa counts
- cfirst (judged): 138 points with kappa >= 2.0; sigma/kappa - 1 from -5.1% to +5.7%; 0 outside +-25%
- inorder_early (reported): 90 points with kappa >= 2.0; sigma/kappa - 1 from -8.0% to +2.1%; 0 outside +-25%
- through (reported): 90 points with kappa >= 2.0; sigma/kappa - 1 from -5.6% to +4.7%; 0 outside +-25%

## X3 (revision 1): the conclusion rests on an unknown: TRIGGERS

S1 flips across latches; S3' flips across latches; S1 flips across t_dec_us.

- latches = 1: S1 fails (phone rho 1.573 5.7x; drone rho 1.681 4.4x; car rho 1.738 4.3x); S3' fails (worst sigma 1.067 over 6 points with kappa' <= 0.5)
- latches = 2: S1 holds (phone rho 1.049 7.8x; drone rho 1.067 6.2x; car rho 1.112 6.2x); S3' holds (worst sigma 1.009 over 6 points with kappa' <= 0.5)
- latches = 3: S1 holds (phone rho 1.041 7.8x; drone rho 1.055 6.3x; car rho 1.088 6.3x); S3' holds (worst sigma 1.007 over 18 points with kappa' <= 0.5)
- latches = 5: S1 holds (phone rho 1.028 7.9x; drone rho 1.034 6.4x; car rho 1.050 6.5x); S3' holds (worst sigma 1.005 over 6 points with kappa' <= 0.5)
- decoders = 1: S1 holds (phone rho 1.041 7.8x; drone rho 1.060 6.3x; car rho 1.096 6.2x); S3' holds (worst sigma 1.001 over 3 points with kappa' <= 0.5)
- decoders = 2: S1 holds (phone rho 1.041 7.8x; drone rho 1.055 6.3x; car rho 1.088 6.3x); S3' holds (worst sigma 1.007 over 18 points with kappa' <= 0.5)
- decoders = 4: S1 holds (phone rho 1.041 7.8x; drone rho 1.053 6.3x; car rho 1.085 6.3x); S3' holds (worst sigma 1.005 over 6 points with kappa' <= 0.5)
- decoders = 8: S1 holds (phone rho 1.041 7.8x; drone rho 1.053 6.3x; car rho 1.085 6.3x); S3' holds (worst sigma 1.004 over 6 points with kappa' <= 0.5)
- t_dec_us = 0.5: S1 holds (phone rho 1.041 7.8x; drone rho 1.052 6.3x; car rho 1.082 6.3x); S3' holds (worst sigma 1.002 over 6 points with kappa' <= 0.5)
- t_dec_us = 2: S1 holds (phone rho 1.041 7.8x; drone rho 1.055 6.3x; car rho 1.088 6.3x); S3' holds (worst sigma 1.007 over 18 points with kappa' <= 0.5)
- t_dec_us = 10: S1 fails (phone rho 1.043 7.8x; drone rho 2.132 3.6x; car rho 2.234 3.5x); S3' holds (worst sigma 1.006 over 3 points with kappa' <= 0.5)

## Unchanged

S1, S2, X1, X2 and X4 are judged as in plan section 4; their lines are in `results/criteria.md`.

## Sensitivity (not verdicts)

- S3' counting the extra sense alone (kappa + f_fb, without t_ctrl): 6 of 213 compute-first points above 1.05 (worst sigma 1.181), so S3' would fail.
- Simulated cost of a re-read page, (sigma - 1) / measured share, where the revision changes the verdict: 1.4 to 2.0 tR. kappa_fb counts 3.5 tR, the extra sense alone 1 tR; the latches hide part of the controller's time.
- X3 (section 4) with the latch range starting at 2, as every NAND with cache read has a sense latch and a cache latch per plane (docs/notes.md, 2026-12-13): triggers (S1 flips across t_dec_us).
- X3 (revision 1) with the latch range starting at 2, as every NAND with cache read has a sense latch and a cache latch per plane (docs/notes.md, 2026-12-13): triggers (S1 flips across t_dec_us).

## Readings of revision 1

- kappa' = kappa + kappa_fb, and kappa_fb = f_fb x (1 + t_ctrl / tR) is the fallback's time per page in units of tR: a page with an uncorrectable codeword is sensed once more and then waits t_ctrl for the controller (plan section 3), counted as if neither were hidden.
- f_fb = 1 - (1 - P_unc)^(codewords per page) is the share of pages holding an uncorrectable codeword, from the code model (P_unc = P(more than t errors in a codeword)). With clustered errors the two classes of pages (90% at the RBER, 10% at 10x) are mixed. Like kappa it is a closed form, known before a run; the share measured in the runs is shown beside it.
- S4' keeps kappa (decoder time only) as its reference. With compute-then-correct the decoders and the fallback are separate resources, so the time follows the larger load, not their sum.
- Both versions read S2 on the mean per layer (open item); on the busiest layer S2 fails at the car in both.

The readings of section 4 (`results/criteria.md`) apply to both versions.
