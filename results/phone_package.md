# K2（1T）在手机封装和功耗限制下最快多少（从头重算，探索性，未校准）

由 `python -m hbf_sim phone-package` 生成。不按 plan 第 4 节评判。每行先用模拟器算每个 token 的时间（只受 die 数限制），再加功耗下限：每个 token 从闪存阵列感测（sense）的字节和经过 DRAM 的字节乘以每 bit 能耗，除以持续功耗（sustained power）预算。取两者较大的。主芯片、显示屏和键合 CMOS 里的计算都没算，所以功耗下限偏乐观。

## 每个 token 要读多少字节（只按模型形状算，不加任何手段）

- 一个专家（expert）：3 × 7168 × 2048 参数 × 4.5 bit = 24.77 MB；闪存里全部专家 572.2 GB
- 路由专家（routed）：60 层 × top-8 × 24.77 MB = 11.89 GB
- 共享专家（shared）：60 层 × 1 = 1.49 GB
- P1 闪存感测合计：**13.38 GB/token**
- P2 再把注意力（attention）3.47 GB、第 0 层稠密 FFN 0.22 GB、LM head 0.66 GB 放进闪存：**17.73 GB/token**
- KV cache 每 token 读 0.58 GB（上下文 8192）
- DRAM 每 token 读：P1 4.93 GB（INT4 权重加 KV），P2 0.58 GB（只有 KV）
- DRAM 要放下：P1 4.93 GB，加 8 GB 专家缓存是 12.93 GB（手机 16 GB）

投机解码（speculative decoding）不减少每 token 的感测量：5 个位置的专家并集约 39 个，平均每次只确认约 3.36 个 token。Zipf 路由加缓存把一部分字节从闪存挪到 DRAM。

## 用到的数和出处

- 手机单个封装 die 数：16（宽松：32）
- 闪存读能耗（read energy）：按 `hbf_sim/flash_energy.py` 逐项算（阵列 + 外围），随 die 的 plane 数、页大小和 tR 变；见下表“每 bit 能耗”
- DRAM：4 pJ/bit
- 持续功耗：6 / 3.5 / 2.2 W，全给内存（偏乐观）
- DRAM 带宽 84.8 GB/s，闪存到 SoC 的向量 I/O 4.64 GB/s
- 乐观 = 阵列低端 + 6 W；中间 = 阵列中间 + 3.5 W；悲观 = 阵列高端 + 2.2 W；旋钮 = 所有设计旋钮都用上 + 6 W（目标，不是器件）

- Samsung 1TB eUFS (2019), 16 dies: https://news.samsung.com/global/samsung-breaks-terabyte-threshold-for-smartphone-storage-with-industrys-first-1tb-embedded-universal-flash-storage
- Kioxia 32-die package (2025): https://www.kioxia.com/en-jp/business/topics/32die-assembly-technology-202509.html
- Kioxia UFS 4.1 (sizes, 4640 MB/s): https://www.kioxia.com/en-jp/business/memory/mlc-nand/ufs4.html
- iPhone 17 Pro Max 2 TB (2025): https://www.macrumors.com/2025/09/09/iphone-17-lineup-starts-256gb-storage/
- Frontgrade UT81NDQ512G8T datasheet (2022), ICC1 and tR: https://www.frontgrade.com/sites/default/files/documents/datasheet-ut81ndq512g8t.pdf
- imec review citing Kioxia ISSCC 2025, ~10 pJ/bit: https://imec-publications.be/server/api/core/bitstreams/c6fc0f40-0432-486b-bbdc-fb85f4e470e8/content
- Kioxia ISSCC 2025 summary (29% less read energy): https://www.kioxia.com/en-jp/rd/technology/topics/topics-83.html
- Samsung UFS 4.0, 6.0 MB/s per mA (package check): https://www.cnx-software.com/2022/05/04/samsung-ufs-4-0-storage-4200-mb-s-read-speeds-1tb-capacity/
- Micron LPCAMM2 brief, 4 pJ/bit: https://smtnet.com/library/files/upload/lpddr5x-camm2-technical-brief.pdf
- Electronics Cooling (2015), 2.2-3.8 W at 45 C: https://www.electronics-cooling.com/2015/11/a-figure-of-merit-for-smart-phone-thermal-management/
- Notebookcheck (2025), phones in games 5.4-7.2 W: https://www.notebookcheck.net/Apple-iPhone-16-Pro-Max-outshines-Galaxy-S25-Ultra-in-gaming-efficiency-and-thermals-with-Wuthering-Waves-and-Genshin-Impact.957565.0.html
- Snapdragon 8 Elite Gen 5 brief (LPDDR5X 5300 MHz, 24 GB, UFS 4.1): https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/Snapdragon-8-Elite-Gen-5-product-brief.pdf

## 查过但没找到的

- Kioxia ISSCC 2025 原文（read energy 的绝对值）：IEEE Xplore 要付费，ResearchGate 没有全文，Kioxia 官网只给相对值 29%。10 pJ/bit 是 imec 综述转引的。
- 200 层以上 die 的读电流（ICC1）：Micron、Samsung、SK hynix、Kioxia 的数据手册都不公开。能公开下载的最新一份是 Frontgrade 的（标注 B17A，推测是 Micron 64 层）。
- 手机持续功耗（sustained power）的正式测量：没找到近两年的论文。评测给的是游戏时整机功耗，不写测多久；TechPowerUp、ComputerBase、AnandTech 的页面抓不下来。
- UFS 4.1 封装里有几个 die：Kioxia、Samsung、SK hynix 的产品页都不写。16 die 是 2019 年 Samsung 1TB eUFS 公布的数。
- 手机里闪存到 SoC 比 UFS 更快的链路：没有在售产品。UFS 5.0 规格是 10.8 GB/s，还没上市。

## 每种组合

| 组合 | die 数 | SLC TB | 只看 die（ms） | 感测 GB/token | DRAM GB/token | 每 bit 能耗（pJ，乐观 / 中间 / 悲观 / 旋钮） | 乐观 / 中间 / 悲观 / 旋钮（ms） | 20 ms 需要的闪存能耗（pJ/bit，6 W / 3.5 W） |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| k2 · QLC 20 µs · P1 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 16 | 1.10 | 165 | 10.9 | 4.0 | 6.6 / 10.2 / 19.5 / 2.09 | 165 / 289 / 828 / 165 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P2 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 16 | 1.10 | 173 | 12.4 | 2.5 | 6.6 / 10.2 / 19.5 / 2.09 | 173 / 310 / 912 / 173 | 0.41 / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 无投机 · Zipf 1 + 缓存 8 GB | 16 | 1.10 | 177 | 8.5 | 10.0 | 6.6 / 10.2 / 19.5 / 2.09 | 177 / 289 / 749 / 177 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P2 · 无投机 · Zipf 1 + 缓存 8 GB | 16 | 1.10 | 196 | 12.9 | 5.6 | 6.6 / 10.2 / 19.5 / 2.09 | 196 / 352 / 997 / 196 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 投机 m=4（草稿免费） · 均匀路由 | 16 | 1.10 | 235 | 16.3 | 1.7 | 6.6 / 10.2 / 19.5 / 2.09 | 235 / 395 / 1180 / 235 | 0.50 / 0.12 |
| k2 · QLC 20 µs · P1 · 无投机 · 均匀路由 | 16 | 1.10 | 240 | 13.5 | 5.0 | 6.6 / 10.2 / 19.5 / 2.09 | 240 / 361 / 1032 / 240 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 16 | 1.10 | 241 | 16.3 | 2.2 | 6.6 / 10.2 / 19.5 / 2.09 | 241 / 399 / 1188 / 241 | 0.38 / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P2 · 投机 m=4（草稿免费） · 均匀路由 | 16 | 1.10 | 243 | 17.8 | 0.2 | 6.6 / 10.2 / 19.5 / 2.09 | 243 / 416 / 1264 / 243 | 0.79 / 0.44 |
| k2 · QLC 20 µs · P2 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 16 | 1.10 | 249 | 17.8 | 0.7 | 6.6 / 10.2 / 19.5 / 2.09 | 249 / 420 / 1272 / 249 | 0.68 / 0.33 |
| k2 · QLC 20 µs · P2 · 无投机 · 均匀路由 | 16 | 1.10 | 260 | 17.9 | 0.7 | 6.6 / 10.2 / 19.5 / 2.09 | 260 / 423 / 1280 / 260 | 0.69 / 0.34 |
| k2 · ro 3 µs · P2 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 29 | 13.3 | 1.7 | 1.9 / 5.4 / 14.8 / 0.66 | 43 / 180 / 736 / 29 | 0.63 / 0.16 |
| k2 · ro 3 µs · P1 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 39 | 11.8 | 3.1 | 1.9 / 5.4 / 14.8 / 0.66 | 47 / 175 / 677 / 39 | 0.21 / 到不了（光 DRAM 就超） |
| k2 · ro 3 µs · P2 · 投机 m=4（草稿免费） · 均匀路由 | 32 | 1.10 | 35 | 17.9 | 0.2 | 1.9 / 5.4 / 14.8 / 0.66 | 47 / 225 / 963 / 35 | 0.79 / 0.44 |
| k2 · ro 3 µs · P2 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 32 | 1.10 | 41 | 17.9 | 0.7 | 1.9 / 5.4 / 14.8 / 0.66 | 50 / 229 / 970 / 41 | 0.68 / 0.33 |
| k2 · ro 3 µs · P2 · 无投机 · 均匀路由 | 32 | 1.10 | 42 | 18.0 | 0.7 | 1.9 / 5.4 / 14.8 / 0.66 | 50 / 230 / 977 / 42 | 0.68 / 0.34 |
| k2 · ro 3 µs · P1 · 投机 m=4（草稿免费） · 均匀路由 | 32 | 1.10 | 46 | 16.4 | 1.7 | 1.9 / 5.4 / 14.8 / 0.66 | 51 / 219 / 904 / 46 | 0.50 / 0.12 |
| k2 · ro 3 µs · P1 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 32 | 1.10 | 52 | 16.4 | 2.2 | 1.9 / 5.4 / 14.8 / 0.66 | 54 / 224 / 911 / 52 | 0.38 / 到不了（光 DRAM 就超） |
| k2 · ro 3 µs · P2 · 无投机 · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 41 | 16.5 | 2.2 | 1.9 / 5.4 / 14.8 / 0.66 | 54 / 225 / 917 / 41 | 0.39 / 0.01 |
| k2 · ro 5 µs · P2 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 41 | 12.7 | 2.2 | 2.6 / 6.1 / 15.5 / 0.87 | 56 / 199 / 748 / 41 | 0.50 / 0.01 |
| k2 · ro 5 µs · P1 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 49 | 11.3 | 3.6 | 2.6 / 6.1 / 15.5 / 0.87 | 59 / 191 / 685 / 49 | 0.04 / 到不了（光 DRAM 就超） |
| k2 · ro 5 µs · P2 · 投机 m=4（草稿免费） · 均匀路由 | 32 | 1.10 | 53 | 17.9 | 0.2 | 2.6 / 6.1 / 15.5 / 0.87 | 63 / 253 / 1008 / 53 | 0.79 / 0.44 |
| k2 · ro 5 µs · P1 · 投机 m=4（草稿免费） · 均匀路由 | 32 | 1.10 | 62 | 16.4 | 1.7 | 2.6 / 6.1 / 15.5 / 0.87 | 66 / 245 / 945 / 62 | 0.50 / 0.12 |
| k2 · ro 5 µs · P2 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 32 | 1.10 | 59 | 17.9 | 0.7 | 2.6 / 6.1 / 15.5 / 0.87 | 66 / 257 / 1015 / 59 | 0.68 / 0.33 |
| k2 · ro 5 µs · P2 · 无投机 · 均匀路由 | 32 | 1.10 | 61 | 18.0 | 0.7 | 2.6 / 6.1 / 15.5 / 0.87 | 66 / 259 / 1022 / 61 | 0.68 / 0.34 |
| k2 · ro 5 µs · P1 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 32 | 1.10 | 68 | 16.4 | 2.2 | 2.6 / 6.1 / 15.5 / 0.87 | 69 / 250 / 952 / 68 | 0.38 / 到不了（光 DRAM 就超） |
| k2 · ro 5 µs · P2 · 无投机 · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 58 | 16.5 | 2.2 | 2.6 / 6.1 / 15.5 / 0.87 | 69 / 251 / 959 / 58 | 0.39 / 0.01 |
| k2 · ro 3 µs · P1 · 无投机 · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 80 | 12.1 | 6.5 | 1.9 / 5.4 / 14.8 / 0.66 | 80 / 210 / 743 / 80 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · ro 3 µs · P1 · 无投机 · 均匀路由 | 32 | 1.10 | 81 | 13.6 | 5.0 | 1.9 / 5.4 / 14.8 / 0.66 | 81 / 215 / 803 / 81 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · ro 5 µs · P1 · 无投机 · Zipf 1 + 缓存 8 GB | 32 | 1.10 | 92 | 12.1 | 6.5 | 2.6 / 6.1 / 15.5 / 0.87 | 92 / 229 / 774 / 92 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · ro 5 µs · P1 · 无投机 · 均匀路由 | 32 | 1.10 | 95 | 13.6 | 5.0 | 2.6 / 6.1 / 15.5 / 0.87 | 95 / 237 / 837 / 95 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 32 | 2.20 | 96 | 10.9 | 4.0 | 6.6 / 10.2 / 19.5 / 2.09 | 118 / 290 / 831 / 96 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P2 · 投机 m=4（草稿免费） · Zipf 1 + 缓存 8 GB | 32 | 2.20 | 94 | 12.4 | 2.5 | 6.6 / 10.2 / 19.5 / 2.09 | 123 / 311 / 915 / 94 | 0.41 / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 无投机 · Zipf 1 + 缓存 8 GB | 32 | 2.20 | 127 | 9.3 | 9.2 | 6.6 / 10.2 / 19.5 / 2.09 | 132 / 301 / 794 / 127 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P2 · 无投机 · Zipf 1 + 缓存 8 GB | 32 | 2.20 | 116 | 13.7 | 4.9 | 6.6 / 10.2 / 19.5 / 2.09 | 147 / 363 / 1042 / 116 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 无投机 · 均匀路由 | 32 | 2.20 | 152 | 13.6 | 5.0 | 6.6 / 10.2 / 19.5 / 2.09 | 152 / 362 / 1036 / 152 | 到不了（光 DRAM 就超） / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P1 · 投机 m=4（草稿免费） · 均匀路由 | 32 | 2.20 | 131 | 16.4 | 1.7 | 6.6 / 10.2 / 19.5 / 2.09 | 154 / 396 / 1185 / 131 | 0.50 / 0.12 |
| k2 · QLC 20 µs · P1 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 32 | 2.20 | 137 | 16.4 | 2.2 | 6.6 / 10.2 / 19.5 / 2.09 | 157 / 401 / 1192 / 137 | 0.38 / 到不了（光 DRAM 就超） |
| k2 · QLC 20 µs · P2 · 投机 m=4（草稿免费） · 均匀路由 | 32 | 2.20 | 129 | 17.9 | 0.2 | 6.6 / 10.2 / 19.5 / 2.09 | 159 / 417 / 1269 / 129 | 0.79 / 0.44 |
| k2 · QLC 20 µs · P2 · 投机 m=4（草稿 0.5 GB） · 均匀路由 | 32 | 2.20 | 135 | 17.9 | 0.7 | 6.6 / 10.2 / 19.5 / 2.09 | 162 / 422 / 1276 / 135 | 0.68 / 0.33 |
| k2 · QLC 20 µs · P2 · 无投机 · 均匀路由 | 32 | 2.20 | 143 | 18.0 | 0.7 | 6.6 / 10.2 / 19.5 / 2.09 | 163 / 424 / 1284 / 143 | 0.69 / 0.34 |
