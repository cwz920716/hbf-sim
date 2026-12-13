# Exit criteria (plan section 4), version one

Status: **uncalibrated**. Every device figure is a placeholder or an assumption (plan sections 3 and 7), so these verdicts are about the model, not about real parts. Gates 1 to 6 are the tests (`pytest`).

**Claim:** refuted as worded: S3, S4 fail (plan section 4: any failing criterion with gates 1 to 5 passing refutes the claim).
**Stop conditions:** X3 triggers.

## S1: sensing sets the time, and it pays off: holds

rho <= 1.15 and at least 3x the transfer baseline at every preset.

- phone: rho 1.044 (<= 1.15); 2.33 tokens/s against 0.297 for the transfer baseline at its best (d=1, Q x4, through DRAM, routing 1 layer ahead): 7.83x (>= 3.0x)
- drone: rho 1.058 (<= 1.15); 3.26 tokens/s against 0.519 for the transfer baseline at its best (d=1, Q x4, through DRAM, routing 1 layer ahead): 6.27x (>= 3.0x)
- car: rho 1.091 (<= 1.15); 6.52 tokens/s against 1.040 for the transfer baseline at its best (d=1, Q x4, through DRAM, routing 1 layer ahead): 6.27x (>= 3.0x)

## S2: L1 keeps the planes balanced, and is fastest: holds

holds at every preset; judged on the busiest layer instead, eta exceeds 1.05 somewhere.

- phone, L1, uniform: eta 1.011 per layer on average (<= 1.05); busiest of 120 layers 1.020
- phone, L1, Zipf 0.5: eta 1.010 per layer on average (<= 1.05); busiest of 120 layers 1.020
- phone, L1, Zipf 1: eta 1.010 per layer on average (<= 1.05); busiest of 120 layers 1.020
- phone, uniform: L1 429 ms; L2 no on-die sums 484 ms (1.13x); L2 on-die sums 440 ms (1.02x); L3 880 ms (2.05x)
- drone, L1, uniform: eta 1.016 per layer on average (<= 1.05); busiest of 120 layers 1.036
- drone, L1, Zipf 0.5: eta 1.018 per layer on average (<= 1.05); busiest of 120 layers 1.042
- drone, L1, Zipf 1: eta 1.016 per layer on average (<= 1.05); busiest of 120 layers 1.030
- drone, uniform: L1 307 ms; L2 no on-die sums 392 ms (1.28x); L2 on-die sums 318 ms (1.04x); L3 756 ms (2.47x)
- car, L1, uniform: eta 1.036 per layer on average (<= 1.05); busiest of 120 layers 1.074
- car, L1, Zipf 0.5: eta 1.032 per layer on average (<= 1.05); busiest of 120 layers 1.063
- car, L1, Zipf 1: eta 1.033 per layer on average (<= 1.05); busiest of 120 layers 1.063
- car, uniform: L1 154 ms; L2 no on-die sums 341 ms (2.22x); L2 on-die sums 184 ms (1.20x); L3 587 ms (3.82x)

## S3: ECC is cheap where the decoders keep up: FAILS

sigma_ecc exceeds 1.05 at some points with kappa <= 0.5.

- cfirst (judged): 213 points with kappa <= 0.5; worst sigma 1.181 (car, RBER 0.001, 8 decoders, t_dec 0.5 us, beta_p 0.5); 6 above 1.05
  - the points above 1.05 are at RBER 0.001, where up to 9.0% of pages hold an uncorrectable codeword and are sensed again; at the other RBERs the worst sigma is 1.025
- through (reported): 210 points with kappa <= 0.5; worst sigma 1.160 (car, RBER 0.001, 8 decoders, t_dec 0.5 us, beta_p 1); 6 above 1.05
  - the points above 1.05 are at RBER 0.001, where up to 9.0% of pages hold an uncorrectable codeword and are sensed again; at the other RBERs the worst sigma is 1.020

## S4: decoder throughput sets the ECC cost: FAILS

sigma_ecc strays more than 25% from kappa somewhere.

- inorder (judged): 138 points with kappa >= 2.0; sigma/kappa - 1 from -29.3% to +103.9%; 21 outside +-25%
  - 12 above with slow decoding (t_dec 10 us, 8 decoders per die, RBER 0.0001, 0.001): each codeword with errors stalls the datapath for a whole decode, so latency, not decoder throughput, sets the time
  - 6 above where most pages take the fallback (2048 B codewords, t 8, 16, RBER 0.001; up to 100% of pages): the datapath waits out each extra sense and the controller
  - 3 below: 512 B codewords with t 8, RBER 0.001; up to 60% of pages take the fallback, and in-order checking stops decoding a page at its first uncorrectable codeword, so the die's decoders do less than kappa counts
- cfirst (judged): 138 points with kappa >= 2.0; sigma/kappa - 1 from -5.1% to +5.7%; 0 outside +-25%
- inorder_early (reported): 90 points with kappa >= 2.0; sigma/kappa - 1 from -8.0% to +2.1%; 0 outside +-25%
- through (reported): 90 points with kappa >= 2.0; sigma/kappa - 1 from -5.6% to +4.7%; 0 outside +-25%

## X1: computing first adds nothing: does not trigger

judged as written against in-order checking with syndromes from the stream; where X1 is judged is open (x1_scope).

- against inorder (in order, syndromes from the stream): 261 of 417 grid points within 2%; inorder slower than cfirst by up to 137.7% (phone, RBER 0.001, 8 decoders, t_dec 2 us, beta_p 1), faster by up to 28.3% (drone, RBER 0.001, 2 decoders, t_dec 2 us, beta_p 0.5, 512 B codewords, t 8); on the token time, slower by up to 108.6%
  - as written (every grid point): does not trigger; at the presets' baselines only: phone -0.0%, drone +0.0%, car -0.1% -> triggers
- against inorder_early (in order, syndromes known at sense end): 285 of 360 grid points within 2%; inorder_early slower than cfirst by up to 22.6% (car, RBER 0.001, 8 decoders, t_dec 0.5 us, beta_p 1), faster by up to 4.1% (car, RBER 0.001, 2 decoders, t_dec 2 us, beta_p 0.5); on the token time, slower by up to 18.1%
  - as written (every grid point): does not trigger; at the presets' baselines only: phone -0.0%, drone -0.3%, car -0.6% -> triggers

## X2: flash is not the limit: does not trigger

the DRAM part is under half the token at phone, drone, car.

- DRAM share of the token: phone 26%, drone 28%, car 22%

## X3: the conclusion rests on an unknown: TRIGGERS

S1 flips across latches; S3 flips across latches; S1 flips across t_dec_us.

- latches = 1: S1 fails (phone rho 1.573 5.7x; drone rho 1.681 4.4x; car rho 1.738 4.3x); S3 fails (worst sigma 1.067 over 6 points with kappa <= 0.5)
- latches = 2: S1 holds (phone rho 1.049 7.8x; drone rho 1.067 6.2x; car rho 1.112 6.2x); S3 holds (worst sigma 1.009 over 6 points with kappa <= 0.5)
- latches = 3: S1 holds (phone rho 1.041 7.8x; drone rho 1.055 6.3x; car rho 1.088 6.3x); S3 holds (worst sigma 1.007 over 18 points with kappa <= 0.5)
- latches = 5: S1 holds (phone rho 1.028 7.9x; drone rho 1.034 6.4x; car rho 1.050 6.5x); S3 holds (worst sigma 1.005 over 6 points with kappa <= 0.5)
- decoders = 1: S1 holds (phone rho 1.041 7.8x; drone rho 1.060 6.3x; car rho 1.096 6.2x); S3 holds (worst sigma 1.001 over 3 points with kappa <= 0.5)
- decoders = 2: S1 holds (phone rho 1.041 7.8x; drone rho 1.055 6.3x; car rho 1.088 6.3x); S3 holds (worst sigma 1.007 over 18 points with kappa <= 0.5)
- decoders = 4: S1 holds (phone rho 1.041 7.8x; drone rho 1.053 6.3x; car rho 1.085 6.3x); S3 holds (worst sigma 1.005 over 6 points with kappa <= 0.5)
- decoders = 8: S1 holds (phone rho 1.041 7.8x; drone rho 1.053 6.3x; car rho 1.085 6.3x); S3 holds (worst sigma 1.004 over 6 points with kappa <= 0.5)
- t_dec_us = 0.5: S1 holds (phone rho 1.041 7.8x; drone rho 1.052 6.3x; car rho 1.082 6.3x); S3 holds (worst sigma 1.002 over 6 points with kappa <= 0.5)
- t_dec_us = 2: S1 holds (phone rho 1.041 7.8x; drone rho 1.055 6.3x; car rho 1.088 6.3x); S3 holds (worst sigma 1.007 over 18 points with kappa <= 0.5)
- t_dec_us = 10: S1 fails (phone rho 1.043 7.8x; drone rho 2.132 3.6x; car rho 2.234 3.5x); S3 holds (worst sigma 1.006 over 3 points with kappa <= 0.5)

## X4: the simulator adds nothing: does not trigger

the closed forms miss by more than 2% in some runs.

- 73 of 1830 runs within 2% of f_active x T_sweep x max(1, kappa, beta_p); largest departure +426.6% (layout: car)

## Reported, not judged: K2-phone and K3

- k2-phone on the phone, fill 1 (2 dies): 366 ms per token (2.73 tokens/s), flash 322 ms, DRAM share 12%, rho 1.015, 2.18x the transfer baseline
- k2-phone on the phone, fill 0.5 (4 dies): 206 ms per token (4.85 tokens/s), flash 162 ms, DRAM share 21%, rho 1.023, 3.88x the transfer baseline
- k3 on the car, fill 1 (32 dies, KDA state 2 B): 402 ms per token (2.49 tokens/s), flash 224 ms, DRAM share 44%, rho 1.092, 5.76x the transfer baseline
- k3 on the car, fill 1 (32 dies, KDA state 4 B): 403 ms per token (2.48 tokens/s), flash 223 ms, DRAM share 44%, rho 1.089, 5.74x the transfer baseline
- k3 on the car, fill 0.5 (64 dies, KDA state 2 B): 294 ms per token (3.40 tokens/s), flash 116 ms, DRAM share 60%, rho 1.132, 7.87x the transfer baseline

## Readings

- S1's transfer baseline "in its best case" is the fastest transfer run at the preset's own interface over the transfer sweep (prefetch depth, Q, stream-through), with routing known a layer ahead.
- S2's eta is defined per layer, and the plan does not say which statistic over layers is judged. The verdict uses the mean per layer, which is what the busiest plane costs in time on average; the busiest layer of two whole tokens (120 layers) is reported beside it. The busiest layer grows with the number of layers looked at.
- sigma_ecc is the expert part with ECC over the same run with ECC off. With common random numbers the run with ECC off shares the sensing times and the routing.
- kappa counts decoder time only, as the plan defines it. The uncorrectable fallback (one more sense per page and the controller's time) is not in kappa.
- X1 compares the expert part of the two variants, as sigma_ecc does, and also gives the token time. It is judged as written (every grid point) and at each preset's baseline only (open item x1_scope), against both in-order designs; the verdict is the one as written, against in-order checking with syndromes from the stream.
- X4's closed form is f_active x T_sweep x max(1, kappa, beta_p).
