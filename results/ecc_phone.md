# 手机 1T K2：ECC 扫描（2026-12-27）

探索性结果，未校准（UNCALIBRATED）。基准：3 µs die、P2、全部手段、32 die；中间端加字线优化（mid_wl，3.5 W）与乐观端加字线优化（opt_wl，6.0 W）。每 die 的解码器数量自动加到解码负载 κ ≤ 0.4。ECC 能耗 = 每个感测位的校验子检查（syndrome check）+ 每个完整解码的码字位 × 解码能耗。

无 ECC（none，只靠模型容错）：只看 die 29 ms，中间加字线 91 ms，乐观加字线 34 ms。

## 1. 原始误码率（RBER）× ECC 方式（t_dec 2 µs，t = 16）

| RBER | 方式 | 码字出错率 | 每 token 不可纠码字 | 每 die 解码器 | 只看 die (ms) | ECC pJ/bit 中间 | 中间加字线 (ms) | 乐观加字线 (ms) | 推测修补成立 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1e-06 | inorder | 0.00838 | 1.9e-43 | 1 | 29 | 0.05 | 93 | 34 | — |
| 1e-06 | cfirst | 0.00838 | 1.9e-43 | 1 | 29 | 0.05 | 93 | 34 | — |
| 1e-06 | through | 0.00838 | 1.9e-43 | 1 | 29 | 0.05 | 93 | 34 | 是 |
| 1e-05 | inorder | 0.0807 | 1.8e-26 | 9 | 29 | 0.09 | 94 | 34 | — |
| 1e-05 | cfirst | 0.0807 | 1.8e-26 | 9 | 29 | 0.09 | 94 | 34 | — |
| 1e-05 | through | 0.0807 | 1.8e-26 | 9 | 29 | 0.09 | 94 | 34 | 是 |
| 0.0001 | inorder | 0.569 | 8.1e-10 | 61 | 49 | 0.33 | 104 | 49 | — |
| 0.0001 | cfirst | 0.569 | 8.6e-10 | 61 | 29 | 0.33 | 102 | 35 | — |
| 0.0001 | through | 0.569 | 8.6e-10 | 61 | 29 | 0.33 | 102 | 35 | 是 |
| 0.0003 | inorder | 0.92 | 0.022 | 99 | 63 | 0.51 | 109 | 63 | — |
| 0.0003 | cfirst | 0.92 | 0.023 | 99 | 29 | 0.50 | 107 | 36 | — |
| 0.0003 | through | 0.92 | 0.023 | 99 | 29 | 0.50 | 107 | 36 | 否 |
| 0.001 | inorder | 1 | 7.3e+04 | 107 | 94 | 0.55 | 110 | 94 | — |
| 0.001 | cfirst | 1 | 7.7e+04 | 107 | 38 | 0.54 | 108 | 38 | — |
| 0.001 | through | 1 | 7.7e+04 | 107 | 34 | 0.54 | 108 | 37 | 否 |
| 0.003 | inorder | 1 | 1.2e+07 | 107 | 352 | 0.55 | 352 | 352 | — |
| 0.003 | cfirst | 1 | 1.2e+07 | 107 | 133 | 0.55 | 133 | 133 | — |
| 0.003 | through | 1 | 1.2e+07 | 107 | 126 | 0.55 | 126 | 126 | 否 |

## 2. 解码延迟（decode latency）

| RBER | 方式 | t_dec (µs) | 每 die 解码器 | 只看 die (ms) | 中间加字线 (ms) |
| --- | --- | --- | --- | --- | --- |
| 1e-06 | cfirst | 0.5 | 1 | 29 | 93 |
| 1e-06 | cfirst | 2 | 1 | 29 | 93 |
| 1e-06 | cfirst | 10 | 5 | 29 | 93 |
| 1e-06 | through | 0.5 | 1 | 29 | 93 |
| 1e-06 | through | 2 | 1 | 29 | 93 |
| 1e-06 | through | 10 | 5 | 29 | 93 |
| 0.0001 | cfirst | 0.5 | 16 | 29 | 102 |
| 0.0001 | cfirst | 2 | 61 | 29 | 102 |
| 0.0001 | cfirst | 10 | 304 | 40 | 103 |
| 0.0001 | through | 0.5 | 16 | 29 | 102 |
| 0.0001 | through | 2 | 61 | 29 | 102 |
| 0.0001 | through | 10 | 304 | 39 | 103 |

## 3. 码强度（每 1 KB 码字可纠 t 位；through）

| RBER | t | 校验位占比 | 每 token 不可纠码字 | 只看 die (ms) | 中间加字线 (ms) | 推测修补成立 |
| --- | --- | --- | --- | --- | --- | --- |
| 0.0001 | 8 | 1.3% | 3.2 | 29 | 102 | 否 |
| 0.0001 | 16 | 2.7% | 8.6e-10 | 29 | 102 | 是 |
| 0.0001 | 32 | 5.2% | 4.9e-33 | 29 | 102 | 是 |
| 0.0001 | 64 | 9.9% | 1e-87 | 29 | 103 | 是 |
| 0.001 | 8 | 1.3% | 5.5e+06 | 123 | 123 | 否 |
| 0.001 | 16 | 2.7% | 7.7e+04 | 34 | 108 | 否 |
| 0.001 | 32 | 5.2% | 0.0027 | 29 | 109 | 是 |
| 0.001 | 64 | 9.9% | 3.4e-26 | 29 | 109 | 是 |
| 0.003 | 8 | 1.3% | 1.2e+07 | 126 | 126 | 否 |
| 0.003 | 16 | 2.7% | 1.2e+07 | 126 | 126 | 否 |
| 0.003 | 32 | 5.2% | 1.2e+06 | 74 | 110 | 否 |
| 0.003 | 64 | 9.9% | 0.0073 | 29 | 109 | 是 |

## 解码器能耗与面积（来源）

- 完整解码 pJ/bit：乐观 0.1、中间 0.4、悲观 2.74。悲观 2.74 是 65 nm 实测；中间按 C×V² 缩到 16 nm 级；乐观是占位值。
- 校验子检查 pJ/bit（每个感测位）：0.01 / 0.05 / 0.2，占位值。
- 每个解码器面积 0.12 mm²（16 nm 硬判决 LDPC 实测），BCH 没找到面积。

- BCH decoder 2.74 pJ/bit, 17.7 Gb/s, 65 nm (measured)：Lee et al., IEEE JSSC 48(10):2531-2540, 2013 (concatenated BCH for MLC NAND)
- LDPC bit-flipping decoder 0.120 mm^2, 19.3 Gb/s, 16 nm, 4 KB：Liu, Liao, Chang, UP-GDBF, IEEE OJCAS 3:228-236, 2022, doi 10.1109/OJCAS.2022.3209152
- LDPC decoder 2.97 mm^2, 38.64 Gb/s at RBER 1.456%, 28 nm, 2 KB：A 38.64-Gb/s Large-CPM 2-KB LDPC Decoder for NAND Flash, IEEE OJCAS 2022 (DOAJ record)
- decode latency range 0.5-10 µs：4 KB at 19.3 Gb/s is 1.7 µs and 1 KB at 17.7 Gb/s is 0.46 µs (throughput time, above); soft-decision decoding needs extra senses (several µs each): 10 µs end is a placeholder
- model tolerance: random bit flips at BER 3e-4 collapse about 3-5% of trials：Liu and Chen, Rotated Robustness (LLM weights, random bit-flip injection)

没找到：energy per bit of a hard-decision LDPC decoder for NAND (both LDPC papers give area and throughput only)；syndrome-check energy on its own；a decoder built on the CMOS bonded under a NAND array。
