# 专用 NAND：按 LLM 推理特性逐条改（探索性，未校准）

由 `python -m hbf_sim llm-nand` 生成。不按 plan 第 4 节评判。基线是手机 32 颗读优化 die（tR 3 µs、每颗 16 个 plane、4 KiB 页）、P2、字线四条优化（`phone_package` 的“加字线”三端）。每条改动按一阶比例作用在感测字节、每 bit 能耗和闪存时间上，token 时间取模拟时间和功耗下限（读能耗 ÷ 持续功耗）中较大的。乐观 = 阵列低端 + 6 W，中间 = 阵列中间 + 3.5 W，悲观 = 阵列高端 + 2.2 W。外围电流、位线、读重试、ECC 由另一项工作在算，这里不动。

## 一阶比例和模拟器对照（只看 die 的时间，ms）

| 改动 | 按比例 | 模拟器重跑 |
| --- | --- | --- |
| tR × 0.75 | 23.6 | 24.4 |
| plane × 2 | 18.4 | 19.9 |

## 投机解码 + Zipf 路由 + 8 GB 缓存

每 token 感测：路由专家 11.26 GB、共享专家 0.50 GB、P2 其余 1.50 GB；DRAM 1.65 GB；只看 die 28.8 ms（其中闪存部分 20.7 ms）；连读页数 6。

| 改动 | 档 | 感测 GB/token | 只看 die（ms） | 每 bit 能耗 pJ（乐观 / 中间 / 悲观） | token 时间 ms（乐观 / 中间 / 悲观） | 中间档 token/s |
| --- | --- | --- | --- | --- | --- | --- |
| 基线（baseline） |  | 13.26 | 28.8 | 1.40 / 2.52 / 5.30 | 34 / 91 / 280 | 10.9 |
| 位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision） | 可达 | 11.47 | 26.0 | 1.40 / 2.52 / 5.30 | 30 / 81 / 245 | 12.3 |
| 位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision） | 激进 | 10.13 | 23.9 | 1.40 / 2.52 / 5.30 | 28 / 73 / 219 | 13.6 |
| 按 token 选专家个数和位宽（joint expert count and precision） | 可达 | 5.65 | 16.9 | 1.40 / 2.52 / 5.30 | 19 / 48 / 133 | 21.0 |
| 按 token 选专家个数和位宽（joint expert count and precision） | 激进 | 4.92 | 15.7 | 1.40 / 2.52 / 5.30 | 18 / 43 / 119 | 23.0 |
| 按激活稀疏跳页（activation-sparsity page skipping） | 可达 | 12.28 | 27.2 | 1.40 / 2.52 / 5.30 | 32 / 86 / 261 | 11.7 |
| 按激活稀疏跳页（activation-sparsity page skipping） | 激进 | 11.69 | 26.3 | 1.40 / 2.52 / 5.30 | 31 / 82 / 249 | 12.1 |
| 放宽感测时序（relaxed sensing timing） | 可达 | 13.26 | 23.6 | 1.14 / 2.26 / 5.04 | 29 / 84 / 267 | 12.0 |
| 放宽感测时序（relaxed sensing timing） | 激进 | 13.26 | 21.7 | 1.05 / 2.17 / 4.95 | 27 / 81 / 263 | 12.4 |
| 每颗 die 更多 plane（more planes per die） | 可达 | 13.26 | 18.4 | 1.14 / 2.26 / 5.04 | 29 / 84 / 267 | 12.0 |
| 每颗 die 更多 plane（more planes per die） | 激进 | 13.26 | 13.2 | 1.01 / 2.13 / 4.91 | 27 / 80 / 261 | 12.6 |
| 简化感测放大器（simpler sense amplifier） | 可达 | 13.26 | 28.8 | 1.40 / 2.39 / 5.18 | 34 / 88 / 274 | 11.4 |
| 简化感测放大器（simpler sense amplifier） | 激进 | 13.26 | 28.8 | 1.40 / 2.29 / 5.08 | 34 / 85 / 269 | 11.8 |
| 降低导通电压（lower pass voltage） | 可达 | 13.26 | 28.8 | 1.40 / 2.51 / 5.30 | 34 / 91 / 279 | 11.0 |
| 降低导通电压（lower pass voltage） | 激进 | 13.26 | 28.8 | 1.40 / 2.50 / 5.28 | 34 / 91 / 279 | 11.0 |
| 预充电和计算重叠（precharge overlapped with compute） | 可达 | 13.26 | 25.7 | 1.40 / 2.52 / 5.30 | 34 / 91 / 280 | 10.9 |
| 预充电和计算重叠（precharge overlapped with compute） | 激进 | 13.26 | 23.6 | 1.40 / 2.52 / 5.30 | 34 / 91 / 280 | 10.9 |
| 全部（模型侧 + 芯片侧） | 可达 | 10.64 | 13.3 | 0.95 / 1.93 / 4.72 | 22 / 62 / 206 | 16.1 |
| 全部（模型侧 + 芯片侧） | 激进 | 8.98 | 9.8 | 0.79 / 1.67 / 4.45 | 18 / 49 / 169 | 20.3 |
| 只改芯片（模型不动） | 可达 | 13.26 | 15.8 | 0.95 / 1.93 / 4.72 | 26 / 74 / 252 | 13.6 |
| 只改芯片（模型不动） | 激进 | 13.26 | 11.5 | 0.79 / 1.67 / 4.45 | 23 / 66 / 239 | 15.2 |
| 全部，降精度换成按 token 选个数和位宽 | 可达 | 5.30 | 10.7 | 0.95 / 1.93 / 4.72 | 16 / 39 / 115 | 25.9 |
| 全部，降精度换成按 token 选个数和位宽 | 激进 | 4.46 | 8.9 | 0.79 / 1.67 / 4.45 | 14 / 32 / 96 | 31.1 |
| 全部可达 + 加 PR #9 位线远端（另一项工作在细算） | 可达 | 10.64 | 13.3 | 0.77 / 0.86 / 1.08 | 20 / 36 / 66 | 27.7 |

基线中间档每 bit：位线 1.01、单元电流 0.09、字线 0.058、感测放大器 0.33、固定外围 0.52、plane 偏置 0.52，合计 2.52 pJ。

## 无投机、均匀路由、无缓存

每 token 感测：路由专家 12.10 GB、共享专家 1.49 GB、P2 其余 4.42 GB；DRAM 0.67 GB；只看 die 42.3 ms（其中闪存部分 28.4 ms）；连读页数 6。

| 改动 | 档 | 感测 GB/token | 只看 die（ms） | 每 bit 能耗 pJ（乐观 / 中间 / 悲观） | token 时间 ms（乐观 / 中间 / 悲观） | 中间档 token/s |
| --- | --- | --- | --- | --- | --- | --- |
| 基线（baseline） |  | 18.01 | 42.3 | 1.40 / 2.52 / 5.30 | 42 / 110 / 357 | 9.1 |
| 位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision） | 可达 | 16.08 | 39.3 | 1.40 / 2.52 / 5.30 | 39 / 99 / 320 | 10.1 |
| 位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision） | 激进 | 14.64 | 37.0 | 1.40 / 2.52 / 5.30 | 37 / 90 / 292 | 11.1 |
| 按 token 选专家个数和位宽（joint expert count and precision） | 可达 | 9.82 | 29.4 | 1.40 / 2.52 / 5.30 | 29 / 63 / 199 | 16.0 |
| 按 token 选专家个数和位宽（joint expert count and precision） | 激进 | 9.04 | 28.2 | 1.40 / 2.52 / 5.30 | 28 / 58 / 184 | 17.2 |
| 按激活稀疏跳页（activation-sparsity page skipping） | 可达 | 16.87 | 40.5 | 1.40 / 2.52 / 5.30 | 41 / 103 / 335 | 9.7 |
| 按激活稀疏跳页（activation-sparsity page skipping） | 激进 | 16.19 | 39.5 | 1.40 / 2.52 / 5.30 | 39 / 99 / 322 | 10.1 |
| 放宽感测时序（relaxed sensing timing） | 可达 | 18.01 | 35.2 | 1.14 / 2.26 / 5.04 | 35 / 99 / 340 | 10.1 |
| 放宽感测时序（relaxed sensing timing） | 激进 | 18.01 | 32.7 | 1.05 / 2.17 / 4.95 | 33 / 95 / 334 | 10.5 |
| 每颗 die 更多 plane（more planes per die） | 可达 | 18.01 | 28.1 | 1.14 / 2.26 / 5.04 | 31 / 99 / 340 | 10.1 |
| 每颗 die 更多 plane（more planes per die） | 激进 | 18.01 | 21.1 | 1.01 / 2.13 / 4.91 | 28 / 94 / 331 | 10.7 |
| 简化感测放大器（simpler sense amplifier） | 可达 | 18.01 | 42.3 | 1.40 / 2.39 / 5.18 | 42 / 105 / 349 | 9.6 |
| 简化感测放大器（simpler sense amplifier） | 激进 | 18.01 | 42.3 | 1.40 / 2.29 / 5.08 | 42 / 100 / 342 | 10.0 |
| 降低导通电压（lower pass voltage） | 可达 | 18.01 | 42.3 | 1.40 / 2.51 / 5.30 | 42 / 110 / 357 | 9.1 |
| 降低导通电压（lower pass voltage） | 激进 | 18.01 | 42.3 | 1.40 / 2.50 / 5.28 | 42 / 109 / 356 | 9.2 |
| 预充电和计算重叠（precharge overlapped with compute） | 可达 | 18.01 | 38.1 | 1.40 / 2.52 / 5.30 | 38 / 110 / 357 | 9.1 |
| 预充电和计算重叠（precharge overlapped with compute） | 激进 | 18.01 | 35.2 | 1.40 / 2.52 / 5.30 | 37 / 110 / 357 | 9.1 |
| 全部（模型侧 + 芯片侧） | 可达 | 15.11 | 21.5 | 0.95 / 1.93 / 4.72 | 23 / 73 / 269 | 13.7 |
| 全部（模型侧 + 芯片侧） | 激进 | 13.28 | 16.5 | 0.79 / 1.67 / 4.45 | 18 / 57 / 225 | 17.6 |
| 只改芯片（模型不动） | 可达 | 18.01 | 24.6 | 0.95 / 1.93 / 4.72 | 26 / 86 / 319 | 11.7 |
| 只改芯片（模型不动） | 激进 | 18.01 | 18.6 | 0.79 / 1.67 / 4.45 | 22 / 75 / 301 | 13.4 |
| 全部，降精度换成按 token 选个数和位宽 | 可达 | 9.37 | 18.7 | 0.95 / 1.93 / 4.72 | 19 / 48 / 170 | 21.0 |
| 全部，降精度换成按 token 选个数和位宽 | 激进 | 8.42 | 15.6 | 0.79 / 1.67 / 4.45 | 16 / 38 / 146 | 26.2 |
| 全部可达 + 加 PR #9 位线远端（另一项工作在细算） | 可达 | 15.11 | 21.5 | 0.77 / 0.86 / 1.08 | 22 / 36 / 69 | 27.9 |

基线中间档每 bit：位线 1.01、单元电流 0.09、字线 0.058、感测放大器 0.33、固定外围 0.52、plane 偏置 0.52，合计 2.52 pJ。

## 每条的说明和出处

- 位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision）（可达）：HOBBIT：Mixtral 上 30% 专家用低精度、3% 跳过，GSM8K 和 TruthfulQA 掉不到 1%
- 位平面存储 + 按门控分数降精度（bit-plane layout + gate-score precision）（激进）：MatMoE：路由专家平均 2.75 bit，高位切片（MSB slicing）
- 按 token 选专家个数和位宽（joint expert count and precision）（可达）：Lee 等 arXiv 2612.31103：Qwen3-30B-A3B，预算 10 bit 平均 3.31 个专家，比 BF16 掉 1.3 到 3.0 个百分点；和门控分数降精度不叠加
- 按 token 选专家个数和位宽（joint expert count and precision）（激进）：预算 8 bit，专家个数按比例假设 2.65（占位）
- 按激活稀疏跳页（activation-sparsity page skipping）（可达）：TEAL 25% 稀疏，只跳阶段 B
- 按激活稀疏跳页（activation-sparsity page skipping）（激进）：TEAL 40% 稀疏，只跳阶段 B
- 放宽感测时序（relaxed sensing timing）（可达）：Park 等 ASPLOS 2021：预充电（tPRE）减 40%，tR 减 25%（12 个月保持、2K 次写擦的最坏情况）
- 放宽感测时序（relaxed sensing timing）（激进）：同一篇：tPRE 最多减 54%，按 tPRE 占 tR 62.5% 折算 tR 减 34%
- 每颗 die 更多 plane（more planes per die）（可达）：16 到 32 个 plane；XL-FLASH 是 16 个 plane、4 KB 页
- 每颗 die 更多 plane（more planes per die）（激进）：16 到 64 个 plane，占位
- 简化感测放大器（simpler sense amplifier）（可达）：325 降到 200 fJ，占位
- 简化感测放大器（simpler sense amplifier）（激进）：降到 100 fJ，占位
- 降低导通电压（lower pass voltage）（可达）：Cai 等 DSN 2015：保持时间不到 4 天时 V_pass 可降约 4%（3.5 V 降到 3.36 V）
- 降低导通电压（lower pass voltage）（激进）：降到 3.0 V，占位
- 预充电和计算重叠（precharge overlapped with compute）（可达）：占位：下一页预充电和这一页的感测或 MAC 重叠，flash 时间省 15%，不省能耗
- 预充电和计算重叠（precharge overlapped with compute）（激进）：占位：省 25%

## 出处链接

- HOBBIT (Tang et al. 2024), mixed-precision expert offloading: https://arxiv.org/abs/2411.01433
- MatMoE (2026), Matryoshka MoE, bit-plane nested experts: https://arxiv.org/abs/2611.01704
- Matryoshka Quantization (Nair et al. 2025), MSB slicing int8/int4/int2: https://arxiv.org/abs/2502.06786
- Any-Precision LLM (Park et al. ICML 2024), bit-plane layout: https://arxiv.org/abs/2402.10517
- Lee, Kim, Han (arXiv 2612.31103), joint expert count and precision per token: https://arxiv.org/abs/2612.31103
- TEAL (Liu et al. ICLR 2025), training-free activation sparsity: https://arxiv.org/abs/2408.14690
- LLM in a flash (Alizadeh et al. 2023), sparsity to read less from flash: https://arxiv.org/abs/2312.11514
- Park et al. ASPLOS 2021, read timing reduction (tPRE -40%, tR -25%): https://arxiv.org/abs/2104.09611
- Cai et al. DSN 2015, V_pass tuning (-4% at <4 days retention): https://arxiv.org/abs/1805.03283
- TechInsights on Kioxia XL-FLASH (16 planes, 4 KB pages): https://www.techinsights.com/blog/memory/kioxias-new-xl-flash-ultra-low-latency-nand-application

状态：uncalibrated。模型侧改动（降精度、激活稀疏）没在 K2 上验证精度。
