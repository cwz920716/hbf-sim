# 手机每秒 50 个 token：最省组合扫描（探索性，未校准）

写于 2026-12-22，用户要求（“如何在手机上达到50”，然后“开线程扫一下”）。每秒 50 个 token
就是每个 token 20 ms。这是探索，不按 plan 第 4 节评判，也不改变已记录的结果。**所有器件
数字都是占位假设（placeholder），没有校准。**

完整结果在 `results/phone_target.md` 和 `results/phone_target.csv`，代码在
`hbf_sim/phone_target.py`，命令是 `python -m hbf_sim phone-target`。

## 2026-12-23：手机用 1T 标准 K2，先算手机放不放得下

用户决定手机用标准 K2，不用缩小版（“那就用标准版本，不要缩小版”），所以下文 K2-phone 的
结果只作对照，不再做它的层数和质量评估。随后用户要先算手机到底放不放得下（“那就先算这个”）：
把 16 颗 die 的占位换成有出处的数，并把功耗算进去。代码在 `hbf_sim/phone_package.py`，命令是
`python -m hbf_sim phone-package`，完整结果在 `results/phone_package.md`。

**结论：在手机的封装和功耗限制下，K2 最快约 170 ms/token（约 6 token/s），这还是乐观估计；
悲观时约 3.8 s/token。20 ms 差了一个数量级。** 两个限制都卡：

1. **封装（package）放不下读优化 die。** 手机只有一个存储封装，最多叠 16 颗 die。K2 光放下
   就要 17 颗读优化 die，所以只能用大容量 QLC die 当 pSLC：16 颗 2 Tb QLC die 是 1.1 TB
   pSLC，够放 K2，但每个 token 约 168 ms（P1 + 投机解码 + Zipf + 缓存，全乐观）。
2. **功耗（power）也不够。** 每个 token 要从闪存阵列感测（sense）约 9 到 18 GB。即使按找到的
   最低读能耗（read energy）8 pJ/bit，K2 到 20 ms 时闪存感测就要约 50 到 60 W，而手机持续
   功耗（sustained power）只有约 6 W。手机里用 6 W 能做到的每个 token 时间约 140 到 200 ms，
   跟 die 数关系不大。要在 6 W 下到 20 ms，闪存读能耗要降到约 0.4 到 0.8 pJ/bit，比找到的
   最低值低 10 到 20 倍，而且 DRAM 流量要很小（P2）。

| 情形 | 封装 die 上限 | 闪存读能耗 | 给内存的功耗 | K2 最快 | 那一行的组合 |
| --- | --- | --- | --- | --- | --- |
| 乐观 | 16（一个封装） | 8 pJ/bit | 6 W | 168 ms（约 6 token/s） | 16 颗 QLC 当 pSLC，P1，投机（草稿免费），Zipf + 8 GB 缓存；功耗约 5 W，没超 |
| 乐观，两个封装 | 32 | 8 pJ/bit | 6 W | 138 ms（约 7 token/s） | 32 颗 QLC，同上；功耗封顶 |
| 只看 die，不管功耗 | 32 | — | — | 27 ms | 32 颗读优化 die（tR 3 µs），P2，全乐观；这时闪存要 33 到 408 W |
| 悲观 | 16 | 102 pJ/bit | 3 W | 约 3.8 s（约 0.27 token/s） | 16 颗 QLC，P1，不用投机，均匀路由，无缓存；功耗封顶 |

- 能耗两端都有出处，但差了 13 倍：8 pJ/bit 出自一篇 2026 年的 HBF 论文（引 2025 年 ISSCC
  的 1 Tb 3D 闪存），102.4 pJ/bit 出自 2010 年的 FlashPower 模型。键合 CMOS 上每个 plane
  直接算、不出 die 的感测能耗可能更低，但没有数据。**这是现在最关键、最没校准的数。**
- 按 6 W 算偏乐观：主芯片、显示屏、键合 CMOS 里的乘加（MAC）计算都没算进去；DRAM 按
  LPDDR5X 4 pJ/bit 算了。
- P1 不用投机解码、或用了专家缓存时，DRAM 每个 token 要搬 4 到 10 GB，光 DRAM 能耗就超过
  6 W × 20 ms（0.12 J），这些组合在任何闪存能耗下都到不了 20 ms。

### 用到的数和出处

| 数 | 值 | 出处 |
| --- | --- | --- |
| 手机封装里叠的 die 数 | 16 | [Samsung 1TB eUFS（2019）](https://news.samsung.com/global/samsung-breaks-terabyte-threshold-for-smartphone-storage-with-industrys-first-1tb-embedded-universal-flash-storage)：16 层 512 Gb V-NAND，11.5 × 13.0 mm |
| 宽松上限 | 32 | [Kioxia 32 颗 die 封装（2025）](https://www.kioxia.com/en-jp/business/topics/32die-assembly-technology-202509.html)：高不到 2 mm，用在 SSD，不是手机 |
| 手机封装高度 | 约 1 mm | [Samsung UFS 4.0（2022）](https://www.cnx-software.com/2022/05/04/samsung-ufs-4-0-storage-4200-mb-s-read-speeds-1tb-capacity/)：13 × 11 × 1 mm |
| 手机最大存储 | 2 TB | [iPhone 17 Pro Max（2025）](https://www.macrumors.com/2025/09/09/iphone-17-lineup-starts-256gb-storage/) |
| die 面积 | 1 Tb TLC 约 34 mm²，2 Tb QLC 约 54 mm²（由密度算） | Kioxia 第 10 代 [1 Tb TLC 29 Gb/mm²](https://www.kioxia.com/en-jp/rd/technology/topics/topics-83.html)、[2 Tb QLC 37.6 Gb/mm²](https://www.kioxia.com/en-jp/rd/technology/topics/topics-92.html)；都放得进 9 × 13 mm 的封装 |
| 闪存读能耗（低） | 8 pJ/bit | [HBFWeave（arXiv 2611.39751）](https://arxiv.org/html/2611.39751) |
| 闪存读能耗（高） | 102.4 pJ/bit | FlashPower（DATE 2010），经 [arXiv 2508.06978](https://arxiv.org/pdf/2508.06978) 引用 |
| DRAM 能耗 | 4 pJ/bit | [Micron LPCAMM2（LPDDR5X）技术简介](https://smtnet.com/library/files/upload/lpddr5x-camm2-technical-brief.pdf) |
| 手机持续功耗 | 约 6 W | [Wccftech（2025）](https://wccftech.com/new-results-show-smartphone-thermal-capabilities-have-hit-a-wall-in-cooling-chipsets/)，转述 Reddit 帖子，**出处弱** |
| 给内存的功耗（悲观） | 3 W | 占位：6 W 的一半，其余给主芯片和屏幕 |

- 成本只算到容量：K2 要 16 颗 2 Tb QLC die（4 TB 的 QLC 硅片），是现在最大手机存储（2 TB）
  的两倍，约 870 mm² 硅片。零售价不代表器件成本，所以没有换算成钱。
- 读优化 die（34.4 GB、16 plane）的面积和能耗没有真实器件对照，按占位值。

## 结论（2026-12-22，扫描最少 die 数）

1. **1T 的 K2 在手机上到 20 ms，最少要 62 个读优化 die（read-optimized die），2.13 TB 的
   SLC。** 这要同时用上读延迟（read latency，tR）3 µs、放置方案 P2、免费草稿的投机解码
   （speculative decoding）、Zipf 路由局部性（routing locality）和 8 GB 的 DRAM 专家缓存
   （expert cache）。不靠局部性和缓存要 74 个 die。草稿模型（draft model）如果每个草稿
   token 从 DRAM 读 0.5 GB，要 134 个 die。手机放不下（见下文）。
2. **K2-phone（15 层，约 242B）便宜得多，同样的杠杆下所需 die 数只有 K2 的六分之一到十分之一。** 下表是能到
   20 ms 的几个代表组合，都用 DRAM INT4 和读优化 die：

   | 组合 | die 数 | SLC | ms/token | DRAM 部分占比 | 额外依赖的乐观假设 |
   | --- | --- | --- | --- | --- | --- |
   | tR 3 µs + P2 + 投机（草稿免费）+ Zipf 1 + 8 GB 缓存 | 7 | 0.24 TB | 19.5 | 4% | 全部 |
   | tR 3 µs + P2 + 投机（草稿免费） | 12 | 0.41 TB | 19.1 | 4% | 投机 α=0.8，草稿免费 |
   | tR 3 µs + P2 + 8 GB 缓存（无投机） | 14 | 0.48 TB | 19.1 | 12% | 缓存 |
   | tR 3 µs + P2（无投机） | 15 | 0.52 TB | 19.5 | 11% | 最少 |
   | tR 3 µs + P2 + 投机（草稿 0.5 GB） | 19 | 0.65 TB | 19.6 | 38% | 投机 α=0.8 |
   | tR 5 µs（读优化 die 自己的值）+ P2（无投机） | 26 | 0.89 TB | 19.3 | 12% | 不需要 tR 3 µs |
   | QLC 当 pSLC 用（20 µs）+ P2 + 投机（草稿免费） | 55 | 3.78 TB | 19.7 | 4% | 不需要新 die |

   假设最少的组合是第四行：15 个 tR 3 µs 的读优化 die，P2，不用投机解码，不用缓存。
3. **P2 或投机解码至少要有一个。** 不用 P2 也不用投机解码时，DRAM 部分自己就超过
   20 ms：K2-phone 25.4 ms，K2 67 ms。这时加多少 die 都到不了。
4. **专家缓存省得不多。** 手机 DRAM 只有 75 GB/s，而 12 个读优化 die 的 plane 总读带宽约
   260 GB/s，所以缓存最多给闪存加三成左右的带宽。均匀路由（uniform routing）下省 1 个
   die，Zipf s = 1 下省 3 个（K2-phone，投机解码时）。K2 每层只放得下 5 个专家（含共享专家），省得更少。
5. **最大的风险是草稿模型的代价和读延迟。** 草稿从 DRAM 读会让 DRAM 部分占到 38% 到 49%，
   die 数多出五到八成。tR 从 3 µs 放到 5 µs，die 数多七成左右。

## 悲观估计（2026-12-23 补）

用户问“悲观估计呢”。悲观组合：读优化 die 用它自己的读延迟（read latency）5 µs，不用 Zipf 路由
局部性（routing locality），不用专家缓存（expert cache），投机解码（speculative decoding）取
草稿模型（draft model）每个草稿 token 从 DRAM 读 0.5 GB，或者不用投机解码，哪个差取哪个。
DRAM 权重仍是 INT4。

| 模型 | 放置 | 到 20 ms 要几个 die | SLC | 到不了时最快 |
| --- | --- | --- | --- | --- |
| K2-phone | P2 | 26（不用投机解码）；32（投机 α=0.8，草稿 0.5 GB） | 0.89 TB；1.10 TB | |
| K2-phone | P1 | 到不了 | | 不用投机解码约 27 ms（约 37 token/s），DRAM 部分 25.4 ms 已封顶；用草稿 0.5 GB 的投机解码要约 71 个 die 才勉强到 20.2 ms |
| K2 | P2 | 256 个以内到不了 | | 约 22.7 ms（约 44 token/s），要 256 个 die、8.8 TB |
| K2 | P1 | 到不了 | | 约 38 ms（约 26 token/s），DRAM 部分 29.5 ms |

- 接受率（acceptance）α 降到 0.6 时，K2-phone P2 加草稿 0.5 GB 要 64 个 die（2.2 TB），比
  不用投机解码（26 个）差得多。所以悲观情形下应关掉投机解码，按 26 个 die 算。
- 连读优化 die 也不用、只用现有那种 QLC die 当 pSLC 用（20 µs）时，K2-phone P2 不用投机解码要
  80 个 die（5.5 TB SLC）。
- 悲观情形里只有 K2-phone 加 P2 能到 20 ms，而且 26 个 die 已超过手机封装约 16 个 die 的占位
  假设。

## 规律：闪存时间约等于要读的专家字节除以 plane 总读带宽

在闪存内计算（compute in flash）里，每个 token 的闪存时间大约是“这个 token 要感测
（sense）的专家字节”除以“所有 plane 加起来的读带宽”。读带宽跟 die 数成正比。

- 所以模型小了，die 也跟着少了，单看速度并不变快。K2-phone 的基线是 365 ms，K2 是 429 ms，
  因为两者每个 token 读的比例一样（384 个专家里选 8 个），die 数却从 9 个降到 2 个。
- K2-phone 的好处是每个 token 读得少：只有 14 个 MoE 层，K2 有 60 个。到 20 ms 时，
  K2-phone 每个 token 感测约 3.2 GB 专家权重，要约 330 GB/s 的 plane 读带宽（15 个 tR 3 µs
  的读优化 die，每个约 22 GB/s）。K2 每个 token 读的是它的四倍多，而且 DRAM 和 I/O 占掉的
  时间更多，留给闪存的更少，所以 die 数是六倍以上。
- 到了很多 die 以后，不随 die 变的部分会封顶：DRAM 部分、向量 I/O（vector I/O）和草稿。
  K2 在 P2、无投机解码时最快只能到 21.1 ms（DRAM 9.0 ms，I/O 5.0 ms）。

## 为什么 K2 在手机上放不下

- INT4 的 K2 专家权重约 560 GB。SLC 每个存储单元存 1 bit，QLC 存 4 bit，所以同一块硅片当
  SLC 用，容量只有当 QLC 用的四分之一。
- 光是放下 K2 就要 17 个读优化 die（0.58 TB SLC），或者 9 个 2 Tb 的 QLC die 当 pSLC 用。
- 到 20 ms 要 62 到 74 个读优化 die（2.1 到 2.5 TB SLC）。按 SLC 和 QLC 一比四算，这相当于
  8 到 10 TB QLC 的硅片（这是我的粗估，没算 die 面积差别）。现在高端手机的存储是 1 到 2 TB。
- 手机的存储封装最多叠 16 个 die（2026-12-23 查到出处，见上文）。K2 的所有组合都远超这个，
  K2-phone 能到 20 ms 的 50 个组合里，有 15 个在 16 个以内。
- 功耗 2026-12-23 补算了（见上文），比 die 数更紧。面积和成本仍只粗估。

## DRAM 部分的占比

“DRAM 部分”是主芯片受 DRAM 带宽限制的时间，加上草稿读取，加上专家缓存拖慢的时间。

- P2 加免费草稿：K2-phone 4%，K2 15%。剩下的主要是 KV 缓存（KV cache）和路由器（router）。
- P2 不用投机解码：约 11% 到 12%（K2-phone）。
- 草稿从 DRAM 读：K2-phone 38%，K2 49%。
- P1（注意力在 DRAM）：K2-phone 44% 起，没有投机解码时 87% 到 95%。
- 专家缓存跟闪存同时算，所以 DRAM 忙的时间可以到每个 token 的 27% 到 81%，但每层按两边
  差不多同时结束来分配，几乎不拖慢 token。

## 新加的两个杠杆（lever）

- **固定 die 数**（`Levers.n_dies`）：给定 die 数，按容量算填充率（fill），模型必须放得下。
- **DRAM 专家缓存**（`Levers.cache_GB`）：每个 MoE 层分到 `cache_GB` 的一份，先放共享专家
  （shared expert），再按热门程度放路由专家，用闪存里的同一种格式。路由之后，主芯片从 DRAM
  算一部分命中的专家，plane 同时算其余的。每层选的命中个数让两边中较长的一边最短：plane 的
  时间用不缓存时的模拟结果按最忙 plane 的页数缩放，DRAM 的时间是命中字节除以带宽。闪存里
  仍有副本，所以 die 数不变。没有缓存时结果和原来完全一样。

## 扫描方法

- 144 个场景：模型（K2、K2-phone）× die（读优化 3 µs、读优化 5 µs、QLC 20 µs）× P1 或 P2 ×
  投机解码（无、m = 4 草稿免费、m = 4 草稿 0.5 GB）× 路由和缓存（均匀或 Zipf 1，有无 8 GB
  缓存）。DRAM 权重一律 INT4。
- 每个场景从刚好放得下的 die 数开始，按“时间约与 die 数成反比”往上找，再二分，找出
  ≤ 20 ms 的最少 die 数，上限 256 个。
- 每次模拟 6 个 MoE 层再按层数放大，跟原来的探索一样。我用全部层复核了六个代表点，差别不到
  0.1 ms。die 很多时，每个 plane 的页数是整数，时间会跳台阶，最少 die 数在这些点上不精确。

## 没校准的假设

除了模拟器原有的占位假设（plan 第 3 节和第 7 节），这次的结果还依赖：

- **读优化 die**：16 个 plane、4 KB 页、32 GB SLC，读延迟 5 µs；3 µs 是更快的假设，都没有
  对应的真实器件。数据通路（datapath）要跟上 tR（`t_mac` = 0.5 × tR）。
- **K2-phone**：15 层是我的提议（plan 第 7 节仍未决），质量完全没评估，现在也没有这样的模型。
- **P2**：把注意力投影、第 0 层 FFN 和 LM head 放进闪存按 INT4 算，质量没评估。
- **投机解码**：接受率 α = 0.8，各位置独立路由；草稿免费是最乐观的情形。
- **路由局部性**：Zipf s = 1 是合成的，K2 真实的路由局部性没量过。
- **专家缓存**：假设手机 16 GB DRAM 里有 8 GB 能给缓存用。
- **手机参数**：DRAM 75 GB/s、16 GB，向量 I/O 8 GB/s，主芯片 40 TOPS，都是占位。
- **封装**：2026-12-23 换成有出处的 16 颗（见上文）。
- **能耗和功耗**：闪存读能耗 8 到 102.4 pJ/bit（两端差 13 倍），手机持续功耗约 6 W（出处弱）。

## 可以接着决定的

- ~~要不要把 K2-phone 当作手机的主要模型来评判~~：2026-12-23 用户定了用标准 K2。
- 闪存感测能耗按哪个数定。它决定功耗下限，是手机上 K2 最快能到多少的关键。
- 读优化 die 的读延迟和容量按哪个真实器件定。
- 用 K2 的真实路由记录测局部性，替换 Zipf 假设，这决定专家缓存和投机解码值多少。
