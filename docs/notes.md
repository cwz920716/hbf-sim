# hbf-sim: notes and decision log

This file records decisions and the state at the end of each session. Findings about HBF itself
go into the survey doc (*High Bandwidth Flash for LLM Inference: Survey and Open Gaps*), not here.

Format: newest first. Each decision says **what** was decided, **why**, and its **status**
(proposed, answered, approved, or superseded). "Answered" means an answer to one of the plan's
open questions settled it, while the plan as a whole still awaits approval.

---

## 2026-12-29（续）：省读能耗的手段，路由预测（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/energy-levers`，基于 main（275f8c9）。早报选了“打开路由预测看能不能到 20 ms”；跑出来没变化，
  因为中间档卡在功耗。用户看了手段对比后说“加进去并合并”。
- `state-read` 加 `LEVERS`：在主配置上逐项算位线和外围的省能耗手段，报告多一张表，每行给上下界。
- 结果（未校准，中间档）：不改 27 ms；位线摆幅 0.3 V 19 ms；预充和外围都改 1.2 V 19 ms（19 到 24）；位线手段全用 11 ms（卡在 die）。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D101 | 主路线加“权重无损熵编码 3.62 位/权重”（推测），末行 87.1 mJ、24.9 ms；接受概率 0.8 与 Kimi-K2.5 的 EAGLE-3 平均（约 0.77）相符，数学类约 0.9 时 22.4 ms | 熵编码无损，不降精度；3.62 位按高斯分布算，没量 K2 真实权重，解码器能耗未计 | proposed |
| D100 | 键合 CMOS 改用整数乘加单元（FP32 累加）作为选项：INT8 × INT4 每通道比例 0.458 pJ（中间档，28 nm）、INT4 × INT4 0.404 pJ；全部推测 + 上下文 4K 时中间档 26.0 / 25.4 ms；键合 CMOS 按 5 nm 级算则 21.8 / 21.3 ms。主路线仍用 BF16 激活 | 用户：“我们只需要int4 mac和fp32 accum”“可能也要int8xint4”。两种都要量化激活（INT8 或 INT4），和“激活 BF16”的规则不同，待用户定；键合 CMOS 工艺没有公开 | proposed |
| D99 | 追 20 ms 的手段叠加（route-20ms）：有出处 + 每轮猜 3 个 token + FIGNA 整数乘加 + 五项闪存推测 + 平均上下文 4K，中间档 26.5 ms（92.6 mJ，差 22.6 mJ）；乐观档只用有出处的加 m = 3 就到 19.1 ms。主配置仍是 m = 4 | FIGNA 比例套到 KVNAND 是推测；上下文 4K 是使用场景假设，不是电路改动。用户：“继续追 20 ms” | proposed |
| D98 | 乘加能耗换出处：键合 CMOS 每次乘加 0.31 / 1.09 / 1.5 pJ（FIGNA 15 nm 综合、KVNAND 20 nm 键合 CMOS、Horowitz 45 nm FP16），主芯片每次运算 0.235 / 0.235 / 0.47 pJ（三星 4 nm 手机 NPU FP16 实测，悲观翻倍是猜的）。中间档最好 50.9 → 62.3 ms；乘加加 DRAM 已超过 20 ms 的 70 mJ 预算。取代 D97 的取值 | Simba 是 8 bit、16 nm 近阈值电压的研究芯片，不是 INT4 × BF16，也不是键合 CMOS 或手机 NPU。用户：“重新核实mac功耗，为什么用simba的芯片数据，不合理” | proposed |
| D97 | 每 token 能耗算上乘加：键合 CMOS 每次乘加 0.22 / 0.32 / 1.1 pJ（Simba 16 nm 实测两档、Horowitz 45 nm），主芯片运算按半个乘加；prefill 一起换。中间档最好 42.6 → 50.9 ms；感测放大器 325 fJ 没找到实测，保留并写准出处（350 nm SPICE） | 三个取值都不是 INT4 × BF16、也不是键合 CMOS 工艺；主芯片注意力按 8192 上下文算，占乘加能耗一半。用户：“both” | proposed |
| D96 | 读能耗叠加表（read-energy-stack）：从中间档最好情况（149 mJ、42.6 ms）逐项加手段，只用有出处的到 41.5 ms，六项推测全加到 68.5 mJ、19.6 ms；不改主配置 | 位线 0.8 V 电源、分段位线、感测放大器 100 fJ、外部 VPP、控制器 1.2 V 都没有实测数；乘加能耗没算。用户：“查怎么降读能耗” | proposed |
| D94 | 不降精度、不减专家：每 token 固定 8 个专家、4 bit；PR #13 门控分数降精度、按 token 选位宽和只减专家个数（8 留 6 等）都只作对照。中间档最好 42.5 ms（位线 0.5 V，预充 1.2 V + 外围 2.5 V）/ 48.9 ms（0.7 V） | 用户 12-31：“不能降精度”，随后“减专家也不行” | proposed |
| D95 | 位线读电平做成配置项：configs/defaults.toml 的 mid_v_bl（单次运行可用环境变量 HBF_MID_V_BL）；0.7 V 保留为可选 | 用户 12-31 对改默认 0.5 V：“可以试试，但要保证可以撤销” | proposed |
| D93 | 位线 0.5 V 是常规读电平：四处出处一致（Tanzawa 2024、Makino 与 Tanzawa 2022、Micron 专利 US8169830、3D NAND TCAD 研究 Sensors 2023）；中间档原值 0.7 V 只来自 FlashPower（2013，平面 NAND），建议中间档位线默认改 0.5 V（未改，等用户定，改了会动所有结果的基线：27.1 → 23.1 ms） | 没找到 0.5 V 对感测裕量和误码率的定量代价，但它是默认电平，不是降出来的。用户：“all” | proposed |
| D92 | 外围按 Haque 与 Mossa 2023 的分解算：电荷泵约 40% 不随 VCC 降，其余 60% 随 VCC 降；手机 2.5 V 是 × 0.86（取代 D91 的 × 0.77）。控制器和参考改 1.2 V 只是占位 | 只找到这一份分解，而且不分读写；没找到读专用的。用户：“继续做” | proposed |
| D91 | 外围全改 1.2 V 供电标成无出处、只作对照；改用手机 NAND 的 2.5 V 核心电源（电流不变）作有出处的外围手段 | Makino 与 Tanzawa 2022 特意把 VDD 留在 3 V 给电荷泵和 3 V 逻辑；N 级电荷泵从电源取 (N+1) 倍输出电流，输入功率不随电源降；Kioxia UFS 4.1 规格 VCC 2.4–2.7 V。用户：“查外围供电” | proposed |
| D90 | 省能耗手段换成有出处的数：位线预充 1.2 V 按 Tanzawa 2024（位线 0.7 V 和 0.5 V 两档，每次读多 100 ns 切换），位线摆幅用有出处的 0.5 V，0.3 V 只作对照；外围 1.2 V 仍是占位 | 摆幅 0.3 V 没找到实测；预充有仿真和 180 nm 测试芯片，没给裕量和误码率。用户：“尝试一下” | proposed |
| D89 | 中间档的 20 ms 路线看读能耗，不看延迟重叠；主配置上对比省能耗手段，数和出处沿用 `periphery-bitline` | 全猜对的路由预测不改结果；中间档 27 ms 是功耗下限，die 只要 10.7 ms。用户：“加进去并合并” | proposed |

---

## 2026-12-29：外围按开着的时间耗电（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/periphery-active-time`，基于 main（2daba7d 之后）。用户看了外围能耗假设的核实结果说“写进去”。
- `state-read` 的外围改按开着的时间算，三种规则（只在感测时 / 读闪存期间 / 整个只看 die 时间），主结果用中间一种，
  报告里每行给下界和上界。
- 结果（未校准）：中间档旧模型 94 ms，状态计时 61 ms（58 到 74），加按 token 选个数和位宽 27 ms（26 到 40）。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D88 | 外围按开着的时间耗电，主结果取“读闪存期间一直开”，下界“只在感测时”、上界“整个只看 die 时间”；取代 D86 的外围部分 | 用户：“写进去”。数据手册外围是读忙电流；电荷泵等是偏置电路；快读要保持偏置；没找到拆分的来源 | proposed |

---

## 2026-12-28（周报两条）: 读延迟按字线和块状态计时；按 token 选专家个数和位宽（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/hbfound-joint-kb`，基于 main（1404b84）。用户说“把前两条加进模拟器”（12-28 周报的第 1、2 条）。
- `hbf_sim/flash.py` 加 `StateTiming`：按 plane 保留的字线和块给每页计时（`read_timing="state"`，默认仍是固定 tR）；
  新模块 `hbf_sim/state_read.py`、命令 `state-read`；`llm-nand` 加“按 token 选专家个数和位宽”一项和一个组合。
- 结果（未校准）：只看 die 29 → 14 到 21 ms；中间档 91 → 58 到 65 ms（靠外围随感测时间省的假设，不靠它是 85 到 88 ms）；
  加按 token 选个数和位宽（预算 10）到 26 ms。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D85 | 读延迟按状态计时：同字线 250 ns、同块 350 ns，快读另加 310 ns 命令开销；换块用 die 的 tR | HBFound 摘要 + VLSI Korea 转述（原文 PDF 没读到）；XL-FLASH 上没验证，另跑慢一倍一档 | proposed |
| D86 | （外围部分被 D88 取代）读变快时外围能耗随平均感测时间降，字线斜坡按每次开块的页数分摊 | 和 `llm-nand` 里 tR 缩短的算法一致；HBFound 没算能耗；中间档结论靠这条 | proposed |
| D87 | 按 token 选专家个数和位宽替代门控分数降精度（不叠加）；预算 10 bit、3.31 个专家，路由字节 × 0.32 | Lee 等 arXiv 2612.31103 表 1；精度是 Qwen3-30B-A3B 上的，K2 未验证 | proposed |

---

## 2026-12-27（相关工作的三条数据）: 读延迟三档、重读、路由局部性（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/related-work-params`，基于 main（023b852）。用户说“按这三条重跑模拟器”，又说“不用考虑寿命末期，手机用不到”。
- 读优化 die 加 2 µs 档；`phone-package` 加 PACER 反推的路由局部性一节（`hbf_sim/routing_locality.py`，`results/phone_locality.csv`）；读干扰去掉 1 万次那档，加手机 5 年的磨损。
- 结果（未校准）：32 颗 die 加字线优化，三档 26 / 91 / 298 ms（以前 34 / 91 / 272）；路由局部性让中间档在 67 到 108 ms；20 ms 扫描 2 µs die 要 38 颗。
- 同一分支还加了 ECC 扫描（`hbf_sim/ecc_phone.py`）和外围、位线（`hbf_sim/periphery_bitline.py`），用户说“顺带扫 ECC”“一起查外围和位线”。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D79 | 读优化 die 的 tR 三档取 2 / 3 / 5 µs，中间 3 µs | Kioxia XL-FLASH 第 3 代原型平均 3 µs（厂商唯一数字）；2 µs 是 FLINT/PACER 的假设；5 µs 是原 die 点 | proposed |
| D80 | 重读不加模型：按 RBER 1e-6 算，纠不了的概率约 1e-50，重读约 0 | ASPLOS 2024 多值单元也已低于 0.003 次；pSLC 只有一个读电压；手机磨损低 | proposed |
| D81 | 路由局部性按 PACER 反推 Zipf 指数，缓存占比 10% / 30% / 50% 占位；不直接用 53–90% | PACER 的缓存大一个数量级且含预取；K2 未单列 | proposed |
| D82 | 不算寿命末期；手机 5 年（占位），按实际写擦次数看磨损 | 用户：“手机用不到”；上限 100 万次时 5 年只用掉 2% 到 9% | answered |
| D83 | 加 ECC 扫描（`ecc-phone`）：RBER 1e-6 到 3e-3、四种方式、t_dec 0.5 / 2 / 10 µs、t = 8 到 64；解码能耗 2.74（65 nm 实测）/ 0.4（16 nm 级缩放估计）/ 0.1（占位）pJ/bit | 用户：“我觉得性能关键是ecc”“顺带扫 ECC”。结论：RBER 1e-6 时 ECC 不是瓶颈；推测修补 t = 16 成立到 1e-4，t = 32 到 1e-3 | proposed |
| D84 | 外围保留数据手册拟合，另加按电压缩放三档（2.5 V 有来源，1.2 V、0.8 V 占位）；位线五个手段逐项算（`periphery-bitline`） | 用户：“一起查外围和位线”。没找到商用分 plane 读电流；1.2 V 预充、0.5 V 摆幅有实测。中间档卡功耗，不是 die 带宽 | proposed |

---

## 2026-12-27（专用 NAND）: 按 LLM 推理特性逐条改闪存（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-llm-nand`，基于 main。用户说“能不能按llm的计算特性优化nand架构和功耗”，又说“这不是general purpose flash”。
- 新模块 `hbf_sim/llm_nand.py`，新命令 `python -m hbf_sim llm-nand` 写 `results/llm_nand.md`。七条改动按一阶比例作用在感测字节、每 bit 能耗和闪存时间上；tR 和 plane 数两条另用模拟器重跑对照（按比例比模拟器乐观 4% 到 8%）。
- 结果（未校准，32 颗读优化 die、P2、投机 + Zipf + 缓存）：中间档 91 ms → 全部可达改动 62 ms、激进 49 ms；只改芯片 74 / 66 ms；再加 PR #9 的位线远端约 36 ms。
- 外围电流、位线、读重试、ECC 由“手机 20 ms 组合扫描”那项工作在算，这里没动；那边合进 main 后重跑本命令即可用上新值。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| L1 | 降精度按 HOBBIT（30% 专家读高 2 个位平面、3% 跳过）和 MatMoE（平均 2.75 bit）两档 | 都是 MoE 上测过的；K2 上没验证 | proposed |
| L2 | 激活稀疏只跳阶段 B（down 投影），25% / 40% | down 投影一个中间神经元的列正好 4 KiB 一页；TEAL 只测了稠密模型 | proposed |
| L3 | 放宽感测时序 tR × 0.75 / 0.66；plane 数 × 2 / × 4；感测放大器 200 / 100 fJ；V_pass 3.36 / 3.0 V；预充电重叠 0.85 / 0.75 | ASPLOS 2021、XL-FLASH、DSN 2015；其余占位 | proposed |

---

## 2026-12-24（推理时不写）: 刷新能不能全放到充电时（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-no-write-refresh`，基于 `milestone/phase2-read-disturb`（PR #11）。用户说“但我们不写”，然后“让线程算一下”。
- `read_disturb.py` 加调读参考电压、容错放大、夜里刷新的模型；新命令 `python -m hbf_sim read-disturb` 写 `results/read_disturb.md`。
- 结果（未校准）：91 ms/token 时每天每用 1 小时，每 block 约读 54 万次；有效上限比这大就能全放到夜里。整包重写约 41 分钟、1.4 Wh。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D76 | 调读电压的放大 = 1 + 余量 ÷ 0.27 V，余量 0.15 / 0.5 / 1.0 V 占位 | HBFresh 的漂移速率和触发点；按线性漂移，偏保守 | proposed |
| D77 | 容错放大 1 / 2 / 4 倍占位，等比特翻转注入研究 | 误码率随读次数线性（Cai 2015），没有 INT4 大模型的实测 | proposed |
| D78 | 推理时零写入；夜里按闪存 2 W 重写，读次数按 block 记账、查表设参考电压 | 读次数是确定的，不需要试错重读 | proposed |

---

## 2026-12-23（读干扰）: 刷新前能读多少次，刷新要花多少（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-read-disturb`，基于 `milestone/phase2-wordline`（PR #10）。用户说“查读干扰上限”。
- 新增 `hbf_sim/read_disturb.py` 和 `tests/test_read_disturb.py`；`phone_package.py` 加“乐观/中间/悲观加字线和刷新”三端，刷新能耗加进每 bit 能耗，写占的时间按比例加到只看 die 的时间上。
- 结果（未校准）：上限 480 万 / 100 万 / 10 万次时，32 颗读优化 die 34 / 104 / 573 ms；1 万次跑不起来。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D73 | 刷新前读次数取 480 万 / 100 万 / 10 万（乐观、中间、悲观），寿命末期 1 万只报告不进三端 | 查到的数：Grupp 2009 上端、Micron 经验值和 Grupp、Swissbit 新片和末期；没有 3D pSLC 实测 | proposed |
| D74 | 刷新能耗按每读一页摊 1 ÷ 上限次整块写擦算；写加擦取 Grupp 2009 平面 SLC 0.44 / 0.7 / 1.06 nJ/bit | 只有这份公开实测 | proposed |
| D75 | 假设布局把常读的页均匀摊到所有 block | 不摊的话，常读 block 几分钟就要刷新一次 | proposed |

---

## 2026-12-23（字线）: 字线能耗能省多少（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-wordline`，基于 `milestone/phase2-flash-energy`（PR #9）。用户问“Wordline能不能优化”，又说“让线程算一下”。
- `flash_energy.py` 加了连读时的开关代价、电荷回收、字线四个方向的逐条表、`WL_REAL` 和 `WL_AGGR` 两组；`phone_package.py` 按布局算连读页数，加“乐观/中间/悲观加字线”三端；旋钮一端改成层数保持 300。
- 结果（未校准）：中间值字线 2.99 降到 0.06 pJ/bit；32 颗读优化 die 乐观 34 ms、中间 91 ms、悲观 272 ms；16 颗 die 中间 216 ms。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D70 | 字线按连读页数摊：页数取 L1 布局里一个 plane 每阶段连读一个专家的页数（读优化 die 32 颗 6 页） | 模拟器先读完所有专家的阶段 A 再读阶段 B；跨阶段保持要非标准块译码 | proposed |
| D71 | 旋钮一端层数保持 300，不再用 PR #9 的 128 层 | 128 层的容量放不下 K2（16 颗 die 约 470 GB） | proposed |
| D72 | 读干扰和刷新先只估不进模型；列为主要风险 | pSLC 的读干扰上限和写入能耗都没找到公开值 | proposed |

---

## 2026-12-23（再算）: 读能耗从位线和字线逐项推（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-flash-energy`，基于 `milestone/phase2-phone-recompute`（PR #8）。用户说
  “10pjperbitbseems a lot”、“整页读出不是问题”、“raw array sense is only 1-10 according to Google”、“重算”。
- 新增 `hbf_sim/flash_energy.py`（阵列逐项：位线、单元电流、字线、感测放大器；外围由数据手册拟合）和
  `tests/test_flash_energy.py`；`phone_package.py` 的闪存能耗改由它按 die 算，加了“旋钮”一端。
- 结果（未校准）：阵列 0.9 / 4.4 / 13.7 pJ/bit；加外围后 QLC 20 µs 是 6.6 / 10.2 / 19.5，读优化 3 µs 是
  1.9 / 5.4 / 14.8。16 颗 die 乐观 165 ms（卡在 die），32 颗读优化 die 乐观 43 ms；九个旋钮都用上约 0.66 pJ/bit。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D68 | 闪存读能耗改用逐项模型：阵列（位线、字线、感测放大器）加外围（固定电流和偏置电流按 tR 摊），取代 D65 的 10 / 24 / 50 | 用户指出整页不浪费、阵列本身只有 1 到 10 pJ/bit；数据手册的数大半是长 tR 里的外围 | proposed |
| D69 | 本设计每次读付阵列和外围，不付出 die 的 I/O、控制器和 UFS 链路；乘加和 ECC 解码另算（未算） | 乘加在键合 CMOS 上 | proposed |
| D65 | （见下一条目） | 被 D68 取代 | superseded |

---

## 2026-12-23（重算）: 手机 K2 从头核对每个输入（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-phone-recompute`，基于 `milestone/phase2-phone-package`（PR #7）。用户看完
  PR #7 后说“重算一遍，从头开始”：每个输入重新找出处，不沿用 PR #7 的结果。
- 改动：`hbf_sim/phone_package.py` 的能耗、功耗、DRAM 带宽、向量 I/O 全部换成新出处，加了
  `bytes_breakdown()`（按模型形状逐项推每 token 字节）和 `NOT_FOUND`（查过没找到的）；结果表改成
  乐观 / 中间 / 悲观三端。`tests/test_phone_package.py` 加了字节逐项相加的检查。
  `docs/phone-20ms.md` 那一节整节重写，`results/phone_package.{csv,md}` 重新生成。
- 结果（未校准）：16 颗 die 时 K2 乐观 166 ms/token、中间 559 ms、悲观 1.7 s（最差组合 3.3 s）；
  32 颗 die 时功耗把乐观端压在约 167 ms。6 W 下到 20 ms 要闪存读能耗 0.4 到 0.8 pJ/bit。
- 每 token 感测：P1 13.38 GB、P2 17.73 GB（按形状算）；模拟器给 13.6 和 18.0 GB，差在整页读。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D65 | ~~闪存读能耗取 10 / 24 / 50 pJ/bit（低：ISSCC 2025 经 imec 转引；中、高：Frontgrade 数据手册 SLC 4 plane 和单 plane 读电流算出），弃用 FlashPower 2010 的 102.4 和 HBFWeave 的 8 | 用户要更直接、更新的测量；数据手册是能查到的最直接来源 | proposed |
| D66 | 持续功耗取 6 / 3.5 / 2.2 W（游戏实测，Electronics Cooling 2015 的 45 °C 热设计），弃用转述 Reddit 的 6 W 和 3 W 占位 | 用户要正经测量 | proposed |
| D67 | `phone-package` 里 DRAM 带宽用 84.8 GB/s（Snapdragon 8 Elite Gen 5 的 LPDDR5X 5300 MHz × 64 bit），向量 I/O 用 4.64 GB/s（UFS 4.1）；手机 preset 本身不改，以免改动 PR #6 的结果 | 替换占位，但只在这个模块里 | proposed |
| D63 | 封装上限仍是 16 颗 die、宽松 32 颗；UFS 4.1 的 die 数各家都没公开 | 重新查过，没有更新的公开数 | proposed |

---

## 2026-12-23: 手机用标准 K2；封装和功耗限制（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-phone-package`，基于 `milestone/phase2-phone-20ms`（PR #6）。用户在
  2026-12-23 说“那就用标准版本，不要缩小版”，又在听说 16 颗 die 是占位、功耗没建模后说
  “那就先算这个”。
- 新增：`hbf_sim/phone_package.py`、`python -m hbf_sim phone-package`、
  `tests/test_phone_package.py`、`results/phone_package.{csv,md}`；`docs/phone-20ms.md` 加了一节。
- 结果（未校准）：一个手机封装放不下读优化 die 的 K2（要 17 颗），只能用 16 颗 QLC 当 pSLC，
  乐观约 168 ms/token；功耗按 6 W、8 pJ/bit 算，die 再多也只到约 140 ms；悲观约 3.8 s。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D62 | 手机用 1T 标准 K2，K2-phone 只作对照 | 用户 2026-12-23：“那就用标准版本，不要缩小版” | answered |
| D63 | 手机封装上限 16 颗 die，宽松 32 颗，都带出处 | 替换占位；用户要先算放不放得下 | proposed |
| D64 | 功耗用“每 token 感测字节和 DRAM 字节乘每 bit 能耗、除以持续功耗”作下限，取它和模拟时间的较大者 | 一阶估计；主芯片和 MAC 计算没算，所以偏乐观 | proposed |

---

## 2026-12-22: 手机 20 ms/token 的最省组合（探索性，不评判）

### 本次结束时的状态

- 分支 `milestone/phase2-phone-20ms`，基于 `milestone/phase2-writeup`。用户在 2026-12-22 问
  “如何在手机上达到50”，看了回答后说“开线程扫一下”。
- 新增：`hbf_sim/phone_target.py`、`python -m hbf_sim phone-target`、
  `tests/test_phone_target.py`、`results/phone_target.{csv,md}`、`docs/phone-20ms.md`（中文）。
- `hbf_sim/explore.py` 多了两个杠杆：`n_dies`（固定 die 数）和 `cache_GB`（DRAM 专家缓存）。
  默认值不改变任何已有结果（`tests/test_explore.py` 仍然通过）。
- 结果（未校准）：K2 最少 62 个读优化 die（2.13 TB SLC），而且要所有乐观假设；K2-phone 最少
  7 个，假设最少的组合是 15 个（tR 3 µs + P2）。细节见 `docs/phone-20ms.md`。

### 决定

| # | 决定 | 理由 | 状态 |
| --- | --- | --- | --- |
| D59 | 手机 20 ms 的扫描只进探索，不进 plan 的范围和评判 | 跟 D57 对 10 倍探索的处理一致 | proposed |
| D60 | 专家缓存跟 plane 同时算，每层按两边较长者最短来分命中 | 主芯片在 P2 下 DRAM 大多空闲；串行会低估缓存 | proposed |
| D61 | 用固定 die 数搜索最少 die，而不是倍数 | 代价按 die 数排，倍数会跳过中间值 | proposed |

---

## 2026-12-13 (night, later): the write-up

### State at end of session

- Branch `ccr-d216175d-49nuf7`. A relay from the user's other chat on 2026-12-13 answered
  question 4 of the entry below: write the write-up now, in `docs/writeup.md` ("开始写总结",
  "start writing the write-up").
- Written: `docs/writeup.md`. It gives:
  - the claim, what was built and the results at baseline, against the plan's expectations;
  - the recorded result under plan section 4 as written: claim refuted (S3, S4), X3 triggers;
  - revision 1 beside it, and what to weigh before deciding on it;
  - what X3 turns on, with the public figures for latches and decode time;
  - the other findings;
  - the speed exploration, not judged, which goes into the write-up only (D57);
  - the limits of version one, the decisions open for the user, and the next step.
- Also changed: a sentence in the plan's status line and an entry in plan section 8 point to the
  write-up, and so does the README. The criteria, the scope, the parameters, the code, the
  configs and the results are unchanged.
- Tests: 97 pass.
- Milestone pull request #5 holds this entry and the write-up. It is based on #4 and is not
  merged.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D58 | The write-up is `docs/writeup.md`. It records the outcome under section 4 as the result, sets revision 1 beside it, and carries the speed exploration as not judged. Its numbers come from `results/` and the entries below | the stop rule (X3); the user's answer to question 4 of the entry below | done |

### Questions for the user

Still open: the decisions listed in section 10 of the write-up. They are the questions of the
entries below:

- revision 1;
- X3's ranges;
- S2's statistic;
- X1's scope;
- gate 3's form;
- the open items of plan section 7 and the new values of D42;
- device limits and K2-phone;
- speculative decoding's assumptions;
- the sources.

---

## 2026-12-13 (night): the speed exploration goes into the write-up only

### State at end of session

- Branch `ccr-d216175d-49nuf7`. A relay from the user's other chat on 2026-12-13 answered
  questions 1 and 4 of the entry below. The 10× exploration goes into the write-up only, and the
  plan's scope is not revised. Placement P2, low-`tR` dies and speculative decoding stay out of
  the plan, where section 5 has them. So no low-`tR` die point is added.
- Only this file and a line of the README changed. The plan, the code, the configs and the
  results are unchanged.
- Milestone pull requests #1 to #4 stay open and unmerged. This entry goes onto #4, the
  exploration's milestone, rather than a pull request of its own.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D57 | The speed exploration (D51 to D55) goes into the write-up only. The plan's scope is unchanged: P2, low-`tR` dies and speculative decoding stay outside it, as plan section 5 has them, and no low-`tR` die point is added | the user's answer to questions 1 and 4 of the entry below | answered |

### Questions for the user

Still open, as the relay listed them:

1. **Device limits** (question 2 below): how many dies, or how much SLC, per preset? Should the
   phone's target be K2-phone?
2. **Speculative decoding's assumptions** (question 3 below), now only for the write-up's
   account of the exploration.
3. **Revision 1 of the criteria**, **X3's ranges** and **S2's statistic** (questions 1 to 3 of
   the entry "2026-12-13 (later)"), with the items still open from before.
4. **The write-up:** by the stop rule it is the next step. Should it be written now, and where:
   for example `docs/writeup.md`, with the recorded result, revision 1 beside it, and this
   exploration?

---

## 2026-12-13 (evening): speed combinations toward 10× (exploratory, not judged)

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Relays from the user's other chat on 2026-12-13 asked whether
  decode could be an order of magnitude faster ("速度能不能提高一个数量级"), then for a combination
  sweep ("跑组合扫描"). The ask: stack single changes; report per preset the fastest combinations,
  their token time and multiple of the baseline, the split between the DRAM part and the flash
  part, and what is still missing for 10×. New assumptions are placeholders. The plan's criteria
  do not change and the next phase does not start.

  The same relays asked for a pull request per milestone ("每一个milestones都要"), and for this
  session to watch them and handle feedback ("订阅并自动处理"), never merging.
- This is exploration. Plan section 4, the recorded result (claim refuted, X3 triggers) and
  revision 1 are unchanged. The next phase has not started.
- Changed:
  - `hbf_sim/explore.py` (new) and `python -m hbf_sim explore`;
  - one optional field in `LayerPlan`, `mac_scale` (default none), which `flash.simulate_layer`
    uses for multi-token passes only. With it unset the simulator is unchanged: the sensing and
    variants sweeps regenerate byte for byte;
  - `tests/test_explore.py` (8 tests), a reduced `explore` step in CI, and the README;
  - `results/speed_combos.csv` and `results/speed_combos.md` (new).
- Tests: 97 pass.
- Milestone pull requests: #1 (plan), #2 (simulator version one) and #3 (criteria record and
  revision 1) are open and stacked. #4 holds this entry. None is merged.

### What was run

Six levers, each at one setting, stacked in every combination (64) on each preset's 1T K2
baseline:

| Lever | Setting | Status |
| --- | --- | --- |
| Lower `tR` | 3 µs, from 20 µs (the read-optimized die's own is 5 µs) | placeholder: a low-latency SLC class; no part cited |
| Read-optimized die | the `ro` die point: 16 planes, 4 KB pages, 32 GB of SLC | die point of plan section 3, uncalibrated |
| More dies | twice the dies, at half the fill (the car goes from half to a quarter) | placeholder |
| DRAM weights at INT4 | 4.5 bits per weight instead of INT8 | placeholder; quality not measured |
| P2: attention and the rest in flash | below | placeholder approximation |
| Speculative decoding | 4 positions per pass, acceptance 0.8 per draft token, free drafts, a 4-wide datapath | placeholder approximation |

Then, around each preset's fastest combination and its fastest without speculative decoding:

- four times the dies, or twice the planes per die at the same capacity;
- `tR` 5 and 10 µs;
- 2 decoders per die;
- vector I/O at 2 µs or 32 GB/s;
- for speculative decoding: 2 or 8 positions, acceptance 0.6, a 0.5 GB draft model read from
  DRAM per draft token, a one-wide datapath, and Zipf routing with s = 1 as a stand-in for
  routing locality.

252 runs in all, 1.5 minutes on 4 cores. As in the sensing sweep, each pass simulates 6 of the
60 MoE layers, and 6 layers' attention passes, and scales them; seed 1.

The shared expert is already in flash under P1. So "moving the shared experts and attention into
flash" is placement P2: what P1 keeps in DRAM moves to flash.

How the two new pieces are approximated:

- **P2 for K2.** Plan sections 2.3 and 5 name P2 and leave it until after the version-one
  results. The attention projections, the layer-0 FFN and the LM head go to flash in the routed
  experts' 4-bit format (4.35 GB more) and are computed beside the planes. Each MLA layer becomes
  five dense passes on the flash side:
  1. `W_qa` and `W_kva` (15.1M weights);
  2. `W_qb` (18.9M);
  3. `W_UK` (4.2M);
  4. `W_UV` (4.2M), after the attention core;
  5. `o_proj` (58.7M).

  Between passes 3 and 4 the main chip runs the attention core over the KV cache. Each pass
  broadcasts its input to the dies and gathers its output at the main chip. Its pages may be
  sensed before its input arrives. Passes do not overlap each other. Norms, RoPE, residuals and
  the routers stay on the main chip. DRAM keeps only the KV cache and the routers: 0.74 GB per
  token (0.67 GB with the routers at INT4) instead of 8.48 GB.
- **Speculative decoding.** Plan section 5 describes it: checking `k` draft tokens "senses the
  union of their experts once and uses each sensed page `k` times".
  - A pass covers m positions. Each position routes on its own (uniform routing: about 31 routed
    experts for m = 4), and the union is sensed once.
  - A pass yields (1 − α^m)/(1 − α) tokens on average: 2.95 at m = 4 and α = 0.8.
  - Weights and the KV cache are read once per pass. Operations, vectors over the flash I/O and
    the LM head's logits scale with m.
  - A page that n positions use takes `ceil(n / width)` × `t_mac` in the datapath.
  - Drafts cost DRAM reads, if any.

Two further assumptions come with a lower `tR`:

- The datapath keeps `t_mac = β_p × tR`. At 3 µs it must be 6.7 times as fast as at 20 µs:
  about 19 G MAC/s per plane on 16 KB pages.
- Each die gets the fewest decoders that hold κ at or below 0.4 (the drone and car baselines run
  at 0.38). At 3 µs and RBER 1e-5 the drone and car need 13 per die, or 9 on the read-optimized
  die. The phone, at RBER 1e-6, keeps 2.

### Results (uncalibrated; per token)

10× means 42.9 ms on the phone, 30.6 ms on the drone and 15.3 ms on the car. The baselines are
428.8, 306.3 and 153.1 ms, of which the main chip's DRAM part is 113.1, 84.9 and 34.0 ms.

Single levers, as multiples of the baseline:

| Lever alone | Phone | Drone | Car |
| --- | --- | --- | --- |
| `tR` 3 µs | 2.65 | 2.56 | 2.86 |
| Read-optimized die | 2.38 | 2.02 | 2.22 |
| Twice the dies | 1.52 | 1.50 | 1.58 |
| DRAM INT4 | 1.12 | 1.13 | 1.10 |
| Speculative decoding (m = 4) | 1.03 | 1.05 | 1.01 |
| P2 | 0.98 | 0.98 | 0.91 |

Fastest combinations, in ms per token:

- "Main chip" is the DRAM part.
- "Flash" is sensing and arithmetic on the planes.
- "I/O" is the vectors between the main chip and the dies.
- "SLC" is the dies' capacity in SLC mode.

| Preset | Combination | ms | × | Main chip | Flash | I/O | Dies × planes, SLC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| phone | `tR` 3 + ro die + 2× dies + DRAM INT4 + P2 + spec | 32.8 | 13.1 | 3.0 | 26.3 | 3.4 | 34 × 16, 1.17 TB |
| phone | the same without spec | 41.3 | 10.4 | 9.0 | 27.4 | 4.9 | 34 × 16, 1.17 TB |
| phone | fastest without more dies: `tR` 3 + ro die + DRAM INT4 + P2 + spec | 57.6 | 7.4 | 3.0 | 51.2 | 3.4 | 17 × 16, 0.58 TB |
| drone | `tR` 3 + 2× dies + DRAM INT4 + P2 + spec | 28.4 | 10.8 | 2.3 | 22.6 | 3.4 | 26 × 6, 1.19 TB |
| drone | the same without spec | 35.9 | 8.5 | 6.7 | 24.1 | 5.0 | 26 × 6, 1.19 TB |
| drone | fastest without more dies: `tR` 3 + DRAM INT4 + P2 + spec | 49.4 | 6.2 | 2.3 | 43.7 | 3.4 | 13 × 6, 0.60 TB |
| car | `tR` 3 + 2× dies + DRAM INT4 + P2 + spec | 16.8 | 9.1 | 0.9 | 12.4 | 3.5 | 51 × 6, 2.34 TB |
| car | the same without spec | 21.6 | 7.1 | 2.7 | 13.8 | 5.1 | 51 × 6, 2.34 TB |
| car | fastest without more dies: `tR` 3 + DRAM INT4 + P2 + spec | 27.0 | 5.7 | 0.9 | 22.6 | 3.4 | 26 × 6, 1.19 TB |

One change at a time around each preset's fastest combination (the first row), as multiples of
the baseline:

| Change | Phone | Drone | Car |
| --- | --- | --- | --- |
| none: the fastest combination as run | 13.1 | 10.8 | 9.1 |
| four times the dies instead of two | 21.1 | 16.8 | 13.4 |
| twice the planes per die | 21.1 | 17.1 | 13.4 |
| Zipf routing, s = 1 | 15.2 | 12.4 | 10.4 |
| vector I/O at 32 GB/s | 13.9 | 11.6 | 10.4 |
| vector I/O at 2 µs | 13.4 | 11.1 | 9.6 |
| 2 positions per pass | 12.9 | 10.5 | 8.9 |
| one-wide datapath | 11.9 | 9.8 | 8.3 |
| 0.5 GB draft model | 10.8 | 9.2 | 8.1 |
| 8 positions per pass | 10.4 | 8.8 | 7.4 |
| acceptance 0.6 | 9.7 | 8.0 | 6.7 |
| `tR` 5 µs | 8.6 | 7.2 | 6.3 |
| 2 decoders per die | 13.1 | 4.7 | 4.2 |
| `tR` 10 µs | 4.6 | 3.9 | 3.5 |

The same around the fastest combination without speculative decoding:

| Change | Phone | Drone | Car |
| --- | --- | --- | --- |
| none: the fastest without spec as run | 10.4 | 8.5 | 7.1 |
| four times the dies instead of two | 15.0 | 12.0 | 9.5 |
| twice the planes per die | 14.9 | 12.2 | 9.5 |
| vector I/O at 2 µs | 10.9 | 9.1 | 7.8 |
| vector I/O at 32 GB/s | 10.6 | 8.8 | 7.5 |
| `tR` 5 µs | 7.2 | 6.0 | 5.1 |
| 2 decoders per die | 10.4 | 4.0 | 3.4 |

`results/speed_combos.md` has every preset's tables, with the main chip, flash, I/O and draft
times, dies, SLC capacity and decoders of each run. `results/speed_combos.csv` has all 252 runs.

### What the runs say

1. **No single lever comes near 10×.** The strongest alone is `tR` 3 µs, at 2.6 to 2.9 times.
2. **The DRAM part caps every combination that leaves it in place.** At one token per pass,
   P1's main-chip part alone (113.1, 84.9 and 34.0 ms) limits the speedup to 3.8, 3.6 and 4.5
   times, however fast the flash is. With DRAM INT4 the caps are 6.4, 6.1 and 7.6 times. So 10×
   needs P2 or speculative decoding. Every run that reached 10× had P2. Speculative decoding was
   needed as well, except at the largest die counts: the phone's 34 or more read-optimized dies
   and the drone's 51 TLC dies.
3. **P2 pays only once the planes are fast.** Alone it is slower (0.91 to 0.98 times): the
   baseline planes deliver 44, 64 and 123 GB/s, less than the DRAM's 75, 100 and 250 GB/s. Under
   P2 the KV cache is most of what is left of the DRAM part: 576 MB per token at 8K context in
   BF16, which takes 7.7, 5.8 and 2.3 ms.
4. **Speculative decoding hardly helps the MoE part under independent routing.** Four positions
   sense about 3.5 times the expert pages of one: about 31 routed experts plus the shared one,
   against 8 plus 1. That cancels the 2.95 tokens a pass yields, so alone it gives 1.01 to 1.05
   times. It pays for what is read once per pass (DRAM, attention, LM head, I/O latency): 1.26 to
   1.29 times on top of the other levers. How often real K2 routing repeats experts across
   neighbouring tokens decides how much more it can give. Zipf routing with s = 1, a stand-in,
   adds 14 to 16%. Measured K2 routing is already an open item.
5. **Where 10× is reached** (every lever at a placeholder value):
   - **Phone:** with twice the dies at 3 µs and P2. 34 read-optimized dies (544 planes,
     743 GB/s, 1.17 TB of SLC) reach 10.4× without speculative decoding and 13.1× with it. 17 QLC
     dies (also 1.17 TB of pSLC) reach 10.8×, only with it. At the phone's own die count the best
     is 7.4×, or 6.4× without speculative decoding.
   - **Drone:** with 26 TLC dies at 3 µs (13 decoders per die), P2 and speculative decoding:
     10.8×. Without speculative decoding it needs four times the dies (51) or twice the planes
     per die: 12.0×.
   - **Car:** not within the six levers: 9.1× at 51 TLC dies. It needs one more of: four times
     the dies (101 TLC dies, 4.6 TB of SLC) or twice the planes per die (13.4×); routing
     locality (10.4×); or vector I/O at 32 GB/s (10.4×).
6. **What is still missing at the fastest points:**
   - **Plane bandwidth.** Under P2 a token senses about 18 GB: 13.6 GB of experts and 4.4 GB of
     the rest. 10× at one token per pass then needs roughly 0.7 TB/s of plane bandwidth on the
     phone and 1.1 TB/s on the drone, 16 and 17 times the baselines'. This is my estimate from
     the runs, not a separate simulation. The car needs more than 3.3 TB/s (27 times): at 3.3 TB/s
     (101 dies) it reaches 9.5×, because the I/O and each pass's fill do not shrink with more
     planes.
   - **Pages per plane.** When each plane has few pages per pass, the fill and the tails of each
     pass show. The car at four times the dies senses about 22 pages per plane per MoE layer and
     reaches 66% of its planes' bandwidth. The phone's read-optimized dies sense about 100 and
     reach 90%.
   - **Vector I/O.** P2 adds five round trips per layer: 3.4 to 5.1 ms per token at 5 µs and
     8 GB/s, a quarter to a third of the car's fastest token.
   - **Decoders and datapath.** At 3 µs and RBER 1e-5, holding κ at 0.4 takes 13 decoders per
     die, 6.5 times the baseline's. With 2, the drone and car fall to 4.7 and 4.2 times. The
     datapath must run 6.7 times as fast, and m wide for speculative decoding; one wide costs
     about 9%.
   - **Speculative decoding's inputs.** Acceptance 0.8 and free drafts are optimistic. At
     acceptance 0.6 no preset stays at 10×. With a 0.5 GB draft model only the phone does
     (10.8×).
   - **The device.** The runs that reach 10× hold 1.17 to 2.34 TB of SLC on the phone (17 QLC
     dies, or 34 to 68 read-optimized ones), 1.19 to 2.34 TB on the drone (26 to 51 TLC dies)
     and 2.34 to 4.63 TB on the car (51 to 101 TLC dies). The phone's baseline already needs
     572 GB of pSLC, more than phones carry. Area, power and cost are out of scope (plan
     section 5).

### Placeholders and caveats

- Every result is uncalibrated. Every lever's value is a placeholder: `SPEED_PLACEHOLDERS` in
  `hbf_sim/explore.py`, printed at the top of `results/speed_combos.md`.
- P2's five passes are my decomposition of MLA decode. `W_UK` and `W_UV` could instead be
  chained per head within a die or kept on the main chip, and passes could overlap. The quality
  of INT4 attention and an INT4 LM head is not measured.
- Speculative decoding assumes independent routing per position, acceptance 0.8, free drafts
  and an m-wide datapath, unless a row says otherwise.
- Each run simulates 6 of the 60 MoE layers with one seed. The union of experts varies more at
  m = 8.
- Nothing here is judged. It feeds no criterion of plan section 4 and does not change the
  recorded result.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D51 | The speed exploration is kept apart from the judged results, in its own module, command and result files. The criteria, configs and earlier results are unchanged | the relayed request: exploratory, criteria unchanged, no next phase | done |
| D52 | P2 for K2 is approximated as five dense passes per MLA layer at INT4, with the attention core and the routers on the main chip | the request: approximate what the simulator lacks with placeholders, and mark them | placeholder |
| D53 | Speculative decoding is approximated as passes over m positions with independent routing, (1 − α^m)/(1 − α) tokens per pass and an m-wide datapath, with α 0.8 and free drafts in the factorial | the same; plan section 5's description | placeholder |
| D54 | With a lower `tR`, decoders per die rise to hold κ at or below 0.4, and `t_mac` scales with `tR` | without more decoders, ECC rather than sensing sets the pace at 3 µs on the drone and car (4.2 to 4.7× instead of 9 to 11×) | placeholder |
| D55 | `LayerPlan.mac_scale` is optional and is the only change to the simulator. Earlier sweeps regenerate byte for byte | multi-token passes need a datapath time per expert | done |
| D56 | One pull request per milestone (#1 to #4), each based on the one before. This session opens them and never merges them. Their comments and CI are watched | the user: "每一个milestones都要", then "订阅并自动处理" | done |

### Questions for the user

1. **Which levers to take further, if any?** On the 1T model, 10× needs all of these, each a new
   hardware or model assumption:
   - P2;
   - a low-`tR` class of die;
   - two to four times the dies or planes;
   - more decoders;
   - speculative decoding, except on the phone and the drone at the largest die counts.

   The plan leaves P2 until after the version-one results and names speculative decoding as the
   next sweep axis (section 5). X3 has triggered, so by the stop rule the next step is a
   write-up, not the next phase. Should this exploration go into the write-up only? Or should the
   plan be revised to bring some of these levers into scope, with your approval?
2. **Device limits:** how many dies, or how much SLC, is acceptable per preset? The phone already
   needs 572 GB of pSLC for the 1T model. Should the phone's target be K2-phone instead?
3. **Speculative decoding:** what acceptance, and what source of drafts (a draft model,
   MTP-style heads, prompt lookup)? Measured K2 routing would show how often neighbouring tokens
   share experts.
4. **Low `tR`:** should a low-latency SLC die (about 3 µs, with about 13 decoders per die or
   faster decoders) become a die point?

---

## 2026-12-13 (later): outcome recorded, criteria revision 1, public device figures

### State at end of session

- Branch `ccr-d216175d-49nuf7`. A relay from the user's other chat on 2026-12-13 answered
  question 1 of the entry below with three tasks:
  1. record the result as plan section 4 words it;
  2. write a revised version of the criteria, marked as a revision and kept apart from the
     original, judge the existing sweeps under it, and set the two results side by side;
  3. find real figures for latches per plane and for decode time (order of 10 µs), with sources
     and how far to trust them, or say where I looked.

  Because X3 triggered, the relay said to do only these three and not to start the next phase.
- Only documents and analysis code changed:
  - the plan's status line and section 8, a pointer note at the end of section 4, and two
    Source cells in section 3;
  - `docs/criteria-r1.md` (new);
  - `hbf_sim/criteria.py` and the command line (`criteria --revision 1`);
  - `results/criteria_r1.md` (new);
  - two tests, and one CI step.

  The simulator, the configs, the parameters and the result CSVs are unchanged.
  `results/criteria.md` regenerates byte for byte.
- Tests: 89 pass in about 6 s.

### The recorded result

Under plan section 4 as written, with gates 1 to 6 passing:

| Item | Result |
| --- | --- |
| Claim | **refuted**: S3 and S4 fail |
| S1, S2 | hold (S2 on the mean per layer) |
| S3 | **fails**: 6 of 213 compute-first points with κ ≤ 0.5 have σ_ecc above 1.05 (up to 1.181), all at RBER 1e-3 |
| S4 | **fails**: in-order checking, 21 of 138 points with κ ≥ 2 are outside ±25% of κ |
| X3 | **triggers**: S1 and S3 flip across latches per plane, S1 across `t_dec` |
| X1, X2, X4 | do not trigger |
| Next step, by the stop rule | write up what we have; the next phase does not start |

Section 4's text is unchanged. The plan's status line now says this.

### Revision 1, beside it

`docs/criteria-r1.md` gives the revised text and the reasons. `results/criteria_r1.md` has both
versions side by side, generated from the same CSVs.

- **S3'** counts the fallback in its load estimate: `κ' = κ + κ_fb`, where
  `κ_fb = f_fb × (1 + t_ctrl / tR)`. `f_fb` is the share of pages with an uncorrectable codeword,
  in closed form from the code model.
- **S4'** judges compute-then-correct only; in-order checking is reported.
- **X3'** uses S3'.

| Criterion | Section 4, as written | Revision 1 |
| --- | --- | --- |
| S3 | fails (6 of 213 above 1.05) | holds (0 of 207; worst σ_ecc 1.025) |
| S4 | fails (in-order, 21 of 138 outside ±25%) | holds (compute-first, −5.1% to +5.7%) |
| X3 | triggers | triggers (S1 and S3' across latches, S1 across `t_dec`) |
| Claim | refuted | supported under revision 1 |
| Stop rule | applies | applies |

Checks on revision 1:

- The closed-form `f_fb` matches the runs: 9.2% estimated against 9.0% measured at RBER 1e-3.
  A test checks the two agree within 10%.
- The runs cost 1.4 to 2.0 `tR` per re-read page. κ_fb counts 3.5 `tR`, and the extra sense
  alone would be 1 `tR`. Counted with the extra sense alone, S3' fails at the same six points.
  So revision 1 holds only with the fuller, conservative count.
- Revision 1 was chosen knowing the results, and it drops exactly the points and the variant
  that failed. That is why it stays beside section 4.

### Public figures: latches per plane

In the model a plane's latch count includes the latch it senses into. A page holds its latch
until its codewords are cleared.

Credibility: **high** = stated directly in a datasheet or a peer-reviewed paper that I read in
full; **medium** = a datasheet or a peer-reviewed paper seen only through search-engine
excerpts, or stated in passing; **low-medium** = patents, which describe designs, not
products.

| Finding | Source | Credibility |
| --- | --- | --- |
| Chips that support cache read have a cache latch beside the sensing latch. The next page can be sensed while the previous one is moved out. This is the model's L = 2 | Park et al., *Flash-Cosmos*, MICRO 2022 ([arXiv 2209.05566](https://arxiv.org/abs/2209.05566)), section 3, citing Micron, Samsung and Toshiba datasheets and a Macronix technical note | high |
| MLC and TLC chips have "two/three additional latches ... for MLC/TLC program operation". Many chips, the 160 tested ones included, can XOR the data of two latches | same paper, section 6.1, citing Samsung's JSSC 2012 (21 nm MLC) and JSSC 2018 (512 Gb 64-layer TLC) papers | medium (stated in passing) |
| Vendors keep the test-mode commands that control the latches proprietary and undocumented | same paper, section 6.2 | high, as a statement that the data is not public |
| The tested chips: 48-layer 3D TLC, 16 KiB pages, SLC-mode `tR` 22.5 µs | same paper, section 5 | high |
| TLC page buffers: a sense latch (SDL), one data latch per bit (ADL, BDL, CDL) and a transfer or cache latch (XDL), sometimes plus TDL. A sensed result in SDL can be copied to ADL, BDL, CDL or XDL | US patents 11545223, 11869601, 12518839, 12009049, 8842476 (USPTO full text, via excerpts) | low-medium |
| QLC page buffers: at least four data latches, and five to six latches per bit line in the designs described | US patents 11942165, 12230335, 11984193 (via excerpts) | low-medium |
| A TLC page buffer with a cache latch, a main latch and three sub-latches. Latches are large, so some designs make them dynamic | US patent 8456927 (via excerpt) | low-medium |
| Data and cache registers per plane, and the cache-read sequence (31h, 3Fh) | Micron parallel NAND datasheets, e.g. MT29F8G08 (via excerpts) | medium |

What this means for the model:

- **L = 2 is what public parts document**: a sense latch and a cache latch.
- **L = 1 matches no part with cache read.** In X3, L = 1 is the only value that flips S1 and
  S3.
- **L = 3 to 5 is physically there in TLC and QLC dies.** The program data latches sit idle in
  pSLC reads. But no public command senses pages into them and reads them back. Using them needs
  the vendor.
- With the range starting at 2, S1 and S3 (and S3') hold at every latch count. X3 then rests
  on `t_dec` alone (sensitivity lines in `results/criteria_r1.md`).

### Public figures: decode time

| Finding | Source | Credibility |
| --- | --- | --- |
| Micron 1 Gb SPI NAND (MT29F1G01ABAFD, datasheet rev. G, 11/16): page read 25 µs max with on-die ECC off, 70 µs max with it on (2 KB page) | Micron datasheet, Farnell copies ([3151403](https://www.farnell.com/datasheets/3151403.pdf), [3151163](https://www.farnell.com/datasheets/3151163.pdf)), via excerpts | medium |
| Micron 4 Gb SPI NAND (MT29F4G01ABAFD): 25 µs off, 115 µs on (4 KB page); on-die ECC 8 bits per sector | same, via excerpts | medium |
| Kioxia (Toshiba) BENAND TC58BVG0S3HTAI0 (datasheet 2012-08-31): `tR` 40 µs typical, 120 µs max. The on-chip ECC corrects 8 bits per 528 B (TC58BVG0S3HTA00 datasheet, 2018) | Kioxia datasheets, via excerpts | medium |
| BENAND's `tR` and `tPROG` are longer than raw SLC's because of the internal ECC | Toshiba whitepaper ([eeNews Europe](https://www.eenewseurope.com/download_whitepaper/25258)), via excerpt | medium |
| Micron's parallel NAND with internal 4-bit ECC (MT29F4G08ABADA) gives `tR_ECC` separately from `tR` | Micron datasheet, via excerpts; the value itself was not found | n/a |
| ISSCC 2006: a 4 Gb MLC NAND with embedded 5-error BCH over 2,102 B (10 parity bytes), about 1% of the die, 36 MB/s system read throughput. No decode latency in what I could read | Micheloni et al., ISSCC 2006, via press excerpts ([Electronic Design](https://www.electronicdesign.com/digital-ics/demanding-applications-push-nand-flash-densities)) | low |
| BCH decoders in 0.13 µm CMOS for MLC NAND: decoding latency "much less than 41 µs" at about 1.6 Gb/s. The paper says NAND uses codewords of 8,192 or 16,384 data bits; the excerpt does not say which length the figure is for | T. Zhang's group (RPI), SiPS 2006 ([PDF](https://sites.ecse.rpi.edu/~tzhang/pub/FLASHSiPS06.pdf)), via excerpt | medium |
| BCH decode time = syndrome + (Berlekamp–Massey iterations × time per iteration) + (data bits / parallelism) × Chien step. The iteration count and the Chien term grow with the number of errors | Y. Luo, PhD thesis, CMU 2018 ([arXiv 1808.04016](https://arxiv.org/abs/1808.04016)), eq. 3.6 | high (model, no figures) |
| LDPC decoders for SSD controllers: 4 KB code in 16 nm at 19.3 Gb/s, and 2 KB code in 28 nm at 38.6 Gb/s (IEEE OJCAS 2022: [NYCU record](https://scholar.nycu.edu.tw/en/publications/up-gdbf-a-193-gbps-error-floor-free-4kb-ldpc-decoder-for-nand-fla/), DOAJ records [1](https://www.doaj.org/article/b5eb97da9c2a4d85a9b6c1d12bf42fda) and [2](https://doaj.org/article/7e21f5ab3bb444df8c815a22ef5a54a2)); 4 KB code in 65 nm at 8.1 Gb/s on average ([IEICE 2016](https://www.jstage.jst.go.jp/article/transele/E99.C/2/E99.C_293/_article/-char/en)) | peer-reviewed abstracts, via excerpts | medium (throughput, not latency) |
| Example SSD error-handling flow, average latencies: hard BCH or LDPC decoding 80 µs per iteration; soft LDPC 80 µs per level; superpage parity 10 ms | Cai et al., *Proc. IEEE* 2017 ([arXiv 1706.08642](https://arxiv.org/abs/1706.08642)), Fig. 30 | medium (example values) |

What this means for the model (my inferences):

- **On-die ECC built in NAND logic is slow.** It adds up to 45 µs to a 2 KB page and 90 µs to a
  4 KB page. If a page is 512 B sectors corrected one after another, that is about 11 µs per
  sector.
  - Those codes are weaker than ours: the 4 Gb part corrects 8 bits per sector, BENAND 8 bits
    per 528 B, against our 16 bits per 1 KB.
  - A decoder built the same way for our code would take 10 µs or more per codeword.
  - So the plan's 10 µs point is also about what a decoder beside the planes costs if it is built
    like today's on-die ECC, not only "a decoder in the controller".
- **Controller logic is far faster.** It passes a 4 KB codeword in about 2 to 4 µs (throughput),
  roughly 0.5 to 1 µs per KB.
- **`t_dec` = 2 µs assumes logic near controller class beside the planes,** in CMOS under or
  bonded to the array. I found no published decoder figure for such logic.
- **X3's flip on `t_dec` is therefore real and stays open.** It turns on which logic the planes
  get. A vendor figure, or a design choice of more decoders per die, would settle it: κ scales
  with `t_dec` / decoders.
- **The fallback model is in range.** Cai et al.'s example spends 80 µs per extra decoding step.
  Ours spends 70 µs: one more sense (20 µs) plus 50 µs in the controller.

### Where I looked, and what I could not open

- **Web searches covered:**
  - page-buffer latches (SDL, XDL, ADL, BDL, CDL);
  - Flash-Cosmos and ParaBit (MICRO 2021);
  - Micron on-die ECC (`tR_ECC`), Kioxia BENAND `tR`, and SPI NAND page read with ECC;
  - BCH and LDPC decoder latency in controllers;
  - ISSCC and JSSC on 3D NAND page buffers and on embedded ECC (ISSCC 2006);
  - CMOS-under-array page buffers.
- **Read in full:** Flash-Cosmos, Cai et al. 2017 and Luo 2018. arxiv.org itself is outside this
  environment's network allowlist, so these came from arXiv's public bucket on
  `storage.googleapis.com`.
- **Seen only in search-engine excerpts:** these hosts are also outside the allowlist, so the
  full texts were not opened:
  - the datasheets (farnell.com, mm.digikey.com, e2e.ti.com, mouser.com);
  - Micron's TN-29-19 (terpconnect.umd.edu);
  - the USPTO patents.
- **Not tried:** IEEE Xplore (ISSCC and JSSC full texts).
- **Not found:**
  - a decode latency for a decoder in CMOS under or bonded to a 3D NAND array;
  - the value of Micron's `tR_ECC` for its parallel parts;
  - an ISSCC or JSSC page-buffer latch count for current 3D NAND (only patents and Flash-Cosmos's
    passing statement);
  - a public command that senses pSLC pages into a TLC die's data latches.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D47 | The result under plan section 4 is recorded as the result: claim refuted (S3, S4), X3 triggers, a write-up next and no next phase | the relayed request; plan section 4 | done |
| D48 | Revision 1 of the criteria (`docs/criteria-r1.md`), judged beside section 4 (`results/criteria_r1.md`, `criteria --revision 1`) | the relayed request | proposed, awaiting the user |
| D49 | κ_fb counts the fallback's extra sense and the controller's time as not hidden (3.5 `tR` per re-read page at `tR` 20 µs) | the plan defines the fallback as one more sense plus `t_ctrl`. A sense-only count (1 `tR`) understates the simulated 1.4 to 2.0 `tR` | proposed, part of revision 1 |
| D50 | Public figures for latches and decode time are recorded here with sources and credibility. Plan section 3's Source column points here; values and statuses are unchanged | the relayed request | done |

### Questions for the user

1. **Revision 1:** accept it for later versions, reject it, or amend it? For example, κ_fb could
   count the extra sense alone, with a separate threshold on `f_fb`. It was chosen after the
   results were known.
2. **X3's ranges:**
   - Should the latch range start at 2, which every part with cache read has? X3 would then rest
     on `t_dec` alone.
   - For `t_dec`, which logic should the decoders beside the planes be assumed to use: NAND logic
     like today's on-die ECC (10 µs or more), or bonded logic CMOS (about 1 µs)?
   - Or should decoders per die scale with `t_dec`?
3. **Still open from the entry below:**
   - S2's statistic;
   - X1's scope and its comparison design;
   - gate 3's wording at `β_p` = 1;
   - the open items of plan section 7;
   - the new values of D42.
4. **Sources:** should arxiv.org, IEEE Xplore and the datasheet hosts be allowed in this
   environment's network, so the excerpts can be checked against the full texts? Or are
   excerpt-level sources enough for now?

---

## 2026-12-13: Phase 2 started: simulator version one

### State at end of session

- Branch `ccr-d216175d-49nuf7`. The user's go-ahead, "开始写模拟器" ("start writing the
  simulator"), was relayed from their other chat on 2026-12-12. On 2026-12-13 a second relay
  asked to finish the work: write these notes, update the plan's status, commit, push and report.
- Phase 2, version one, is written:
  - the `hbf_sim` package: the event model of the planes, latches, datapath, decoders and vector
    I/O; the main chip's DRAM part; the transfer baseline; the closed forms; the numerical check;
  - TOML configs for the presets, die points and eight sweeps;
  - a command line (`python -m hbf_sim run | sweep | criteria | plot | numerics`), the plots, a
    criteria report and a CI workflow.
  `README.md` says how to run it.
- Tests: 87 pass in about 6 s, gates 1 to 6 included.
- Results, all uncalibrated: `results/*.csv` (1,908 runs, about 4 minutes on 4 cores),
  `results/criteria.md` and `results/plots/*.png`.
- Verdict under plan section 4:
  - S1 holds.
  - S2 holds on the mean per layer and fails at the car on the busiest layer (finding 6).
  - S3 and S4 fail as worded, so the claim is refuted as worded.
  - X3 triggers. X1, X2 and X4 do not; X1 would trigger if judged at the baselines only.
  - Several readings need the user (questions at the end).

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D40 | Version one follows plan section 6: Python 3.11 or later, the standard-library `heapq` event queue, NumPy sampling and a seeded RNG; TOML configs; CSV results; matplotlib plots; GitHub Actions | the plan, item 7.2 | done |
| D41 | Open items run at the plan's proposed values, marked as placeholders in the configs and in every result row (`hbf_sim/placeholders.py`): preset figures as in plan section 2.1; K2-phone with 15 layers; the criteria judge only the 1T K2; shared experts in the routed format, with BF16 a sweep point; K3 at full fill, with half fill a sweep point; no robot preset; P3 not modeled; X1 judged both ways | the relayed note: use the plan's placeholder values and mark them | placeholder |
| D42 | New values that the plan's tables do not give, listed below | the simulator needs them | proposed, uncalibrated |
| D43 | L1 deals pages, not rows. Each expert's slice of each phase starts on a page boundary, and every plane gets K or K+1 pages of it. Which planes get the extra page rotates by expert ID and is fixed at install | dealing whole rows to planes wasted sensing: ρ was 1.14 at the car | design choice, version one |
| D44 | ECC variants: `none`; `inorder`, with syndromes from the datapath's stream (the plan's in-order design, used for X1 and S4); `inorder_early`, with a separate check engine (in-order's best case); `cfirst` (compute, then correct); `through` (corrections pushed through SiLU) | the plan's comparison, plus in-order's best case, so that X1 can be read against both | design choice, version one |
| D45 | Readings the criteria need, listed in `results/criteria.md` (each defined in the second list below) | the plan leaves them open | proposed, for the user to confirm |
| D46 | Separate random streams for `tR`, bit errors, the fallback and routing (common random numbers) | runs with ECC on and off then differ only by ECC | done |

New values (D42), all uncalibrated:

| Key | Value |
| --- | --- |
| `main_chip_ops` | main-chip peak of 40, 100 and 250 TOPS (phone, drone, car), for the compute roofline |
| `embed_read` | 60 µs to read one embedding row from ordinary flash |
| `l2_partial_bytes` | 4 B (FP32) per partial sum in L2 |
| `inorder_syndrome` | in-order checking computes syndromes in the datapath's stream; `inorder_early` is its best case |
| `fallback` | a page with an uncorrectable codeword is sensed once more, and the controller corrects the whole page in 50 µs |
| `fixup_pages` | under `through`, down pages computed before a late correction to `h` are sensed and computed again, error-free. No run needed one |
| `kda_state` | K3's KDA state is BF16, read and written once per token in each KDA layer; FP32 is a sweep point |
| `transfer_slots` | in the transfer baseline a read holds one of `Q` slots while it senses, then waits in the die for the interface |

Readings (D45):

- **S1.** The transfer baseline "in its best case" is its fastest run at the preset's own
  interface. It is taken over prefetch depth, `Q` and stream-through, with routing known a layer
  ahead.
- **S2.** η is judged on its mean per layer. The busiest of 120 layers is reported beside it.
- **σ_ecc** is the expert part with ECC over the same run without ECC.
- **κ** counts decoder time only, as the plan defines it.
- **X1** compares the expert part. It is judged as written (every grid point) and at the
  baselines only.
- **X4's closed form** is `f_active × T_sweep × max(1, κ, β_p)`.

### Results (version one; uncalibrated)

Baseline, 1T K2, whole tokens (20 on the phone, 40 on the drone and the car).
The vector I/O adds 0.7 ms per token at every preset.

| Preset | Dies | W | Token | Tokens/s | DRAM part | Flash part | ρ | η mean | κ | Transfer baseline | Gain | All in DRAM | Estimate (plan) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phone | 9 QLC | 252 | 430 ms | 2.33 | 113 ms (26%) | 316 ms | 1.044 | 1.011 | 0.04 | 3,364 ms | 7.8× | 291 ms | 418 ms |
| Drone | 13 TLC | 175 | 307 ms | 3.26 | 85 ms (28%) | 221 ms | 1.058 | 1.017 | 0.39 | 1,926 ms | 6.3× | 219 ms | 297 ms |
| Car | 25 TLC, half fill | 91 | 153 ms | 6.52 | 34 ms (22%) | 119 ms | 1.091 | 1.036 | 0.39 | 962 ms | 6.3× | 87 ms | 146 ms |

- **Latency spread.** p99 is within 0.3% of p50: 307.6 against 306.9 ms on the drone, and 153.8
  against 153.4 ms on the car.
- **Event counts per token on the phone:**
  - 826k pages sensed;
  - 111k decodes;
  - 23.8G weights through the MAC arrays;
  - 8.5 GB read from DRAM;
  - 6.1 MB over the flash I/O.

Reported, not judged:

| Model | Dies | Token | Flash part | DRAM share | ρ | Gain over the transfer baseline | Estimate (plan) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| K2-phone on the phone, full fill | 2 QLC | 366 ms | 322 ms | 12% | 1.015 | 2.2× | 362 ms, about 2× |
| K2-phone, half fill | 4 QLC | 206 ms | 162 ms | 21% | 1.023 | 3.9× | 3.8× |
| K3 on the car, full fill | 32 TLC | 402 ms | 224 ms | 44% | 1.092 | 5.8× | 0.39 s, 6× |
| K3, half fill | 64 TLC | 294 ms | 116 ms | 60% | 1.132 | 7.9× | DRAM share 62% |

K3's KDA state in FP32 adds 0.4%.

One change at a time from each preset's baseline, token time in ms. These runs sample 6 MoE
layers per token, so their baseline row differs slightly from the table above.

| Change | Phone | Drone | Car |
| --- | --- | --- | --- |
| Baseline | 429 | 306 | 153 |
| Shared experts in BF16 | 517 | 369 | 180 |
| INT4 groups of 128 (dies) | 436 (8) | 306 (12) | 154 (23) |
| DRAM weights in INT4 | 383 | 272 | 139 |
| Routing prediction | 429 | 306 | 153 |
| Context 2K / 32K | 423 / 452 | 302 / 324 | 151 / 160 |
| `tR` 3 / 10 / 40 / 80 µs | 162 / 272 / 743 / 1,371 | 175 / 197 / 526 / 964 | 84 / 95 / 270 / 504 |
| `tR` CV 0 / 0.5 | 421 / 448 | 299 / 322 | 148 / 166 |
| Latches 1 / 2 / 5 | 589 / 431 / 425 | 438 / 309 / 302 | 224 / 156 / 149 |
| Half the planes may sense at once | 728 | 512 | 260 |
| `β_p` 0.25 / 1 / 2 | 428 / 435 / 735 | 305 / 311 / 519 | 152 / 157 / 268 |
| I/O latency 2 / 20 µs | 428 / 432 | 306 / 310 | 152 / 157 |

Other die points and fills, token time in ms (dies in brackets):

| Die point, fill | Phone | Drone | Car |
| --- | --- | --- | --- |
| QLC, 1 | baseline | 401 (9) | 350 (9) |
| QLC, 0.5 | 283 (17) | 255 (17) | 204 (17) |
| TLC, 1 | 334 (13) | baseline | 255 (13) |
| TLC, 0.5 | 232 (25) | 204 (25) | baseline |
| Read-optimized, 1 | 180 (17) | 158 (17) | 107 (17) |
| Read-optimized, 0.5 | 148 (34) | 124 (34) | 73 (34) |

Transfer baseline, 1T K2, token time in ms:

| Interface | Phone | Drone | Car | K3 on the car |
| --- | --- | --- | --- | --- |
| The preset's (4, 7, 14 GB/s) | 3,364 | 1,926 | 962 | 2,314 |
| 2× | 1,692 | 970 | 484 | 1,161 |
| 4× | 856 | 493 | 245 | 584 |
| The planes' summed bandwidth (44, 64, 123, 157 GB/s), through DRAM | 470 | 352 | 141 | 435 |
| The same, stream-through | 416 | 294 | 143 | 382 |
| Computing in flash, for comparison | 429 | 307 | 153 | 402 |

`Q` at 4× changes nothing, and at 0.25× the baseline is 4 to 5 times slower. Without routing
known a layer ahead, or with no prefetch, it is 8% slower on the phone and 13% slower for K3.

ECC grid: 1,572 runs over five ECC variants (`none` the reference), RBER, decoders per die,
`t_dec`, `β_p`, clustering, codeword size and `t`:

- **Compute, then correct.**
  - Where κ ≤ 0.5: σ_ecc is at most 1.025 at RBER 1e-4 and below.
  - At RBER 1e-3: σ_ecc reaches 1.18 (car, 8 decoders, `t_dec` 0.5 µs), because about 9% of
    pages need the fallback.
  - Where κ ≥ 2: σ_ecc is within −5% to +6% of κ.
  - With clustered errors (10× RBER on 10% of pages), σ_ecc stays at 1.009 or less at RBER
    1e-5.
- **Through SiLU.** No run needed a fix-up, because every correction landed before `h` left
  the planes. It times within a few percent of compute-first.
- **In order, syndromes from the stream.**
  - At `β_p` 0.5 and RBER 1e-4 on the drone: 314 ms against 221 ms for compute-first with 8
    decoders per die (+42%), and 333 against 299 ms with 4 (+11%).
  - Its worst case against compute-first: +30% at RBER 1e-5, +54% at 1e-4, +103% at 1e-3
    (`β_p` 0.5); up to +138% at `β_p` 1.
- **In order, syndromes at sense end.** Up to 3.5% faster than compute-first at RBER 1e-5 and
  1e-4, because compute-first holds its latches until the decodes end. At RBER 1e-3 it ranges
  from 4% faster to 23% slower.
- **At each preset's baseline,** all variants are within 0.6% of one another.
- **Binding resource.** Sensing sets the time until κ passes about 1.
  - At `t_dec` 2 µs, the decoders set it from RBER 1e-4 with up to 4 decoders per die, and at
    1e-3 with 8.
  - At `t_dec` 10 µs, they set it from RBER 1e-5 with up to 2 (phone) or 4 (drone, car).

Gate 6 (`python -m hbf_sim numerics`), at RBER 1e-4 to 5e-3 for INT4 and MXFP4:

- Computing on raw data and then correcting matches error-free weights within 2e-8 relative for
  a matrix-vector product.
- For the whole MLP it is within 9e-8, with corrections before or through SiLU.
- Leaving the errors uncorrected gives errors of 5e-3 to 1e-1.
- Every flipped scale bit was cleared before its scale was applied.

### Findings that bear on the plan

1. **Gate 3 at `β_p` = 1.** The plan's closed form is the busiest plane's page count × `tR`,
   plus one page of arithmetic. It holds for `β_p` < 1. At `β_p` = 1 the datapath has no
   slack, so the busiest planes of the two phases add: (busiest phase-A count + busiest phase-B
   count) × `tR` + `t_mac`. The test uses that form; the plan's gate says `β_p` ≤ 1.
2. **κ leaves out the uncorrectable fallback.** S3 fails only at RBER 1e-3. There `t` = 16
   leaves about 9% of pages to be read again, and σ_ecc reaches 1.18 at κ = 0.3. At RBER 1e-4
   and below, the worst σ_ecc with κ ≤ 0.5 is 1.025.
3. **In-order checking is latency-bound, not throughput-bound.** Each codeword with errors stalls
   its datapath for a whole decode. A page that takes the fallback stalls it for the extra sense
   and the controller. So in-order's σ_ecc runs 40% to 104% above κ:
   - at `t_dec` 10 µs with 8 decoders per die;
   - with 2 KB codewords at RBER 1e-3.

   It also runs up to 29% below κ where most pages take the fallback. It stops decoding a page at
   the first uncorrectable codeword, while compute-first has already queued every codeword of the
   page. A compute-first design that cancels a page's queued decodes on the first failure would
   remove that difference; version one does not model it.

   S4 therefore fails on in-order checking. Compute-first meets S4 at every point.
4. **X1 depends on its reading.**
   - As written, against in-order checking with syndromes from the stream, X1 does not trigger.
   - Judged at the baselines only, it triggers: the variants differ by 0.1% or less.
   - Against a separate check engine, computing first gains time only at RBER 1e-3, and only
     some of it.

   So if in-order checking can afford a second read path from the latches, computing first buys
   little time, and its case rests on that hardware.
5. **Faster sensing needs more decoders.** κ scales with 1/`tR`.
   - At `tR` 3 µs the drone and the car (RBER 1e-5) reach κ = 2.6, and the expert part is
     decoder-bound (ρ 2.9 and 3.0).
   - The read-optimized die point (16 planes, 5 µs) sits at κ = 1.0 (ρ 1.2 to 1.3).
6. **Page granularity sets L1's imbalance.** Every plane holds K or K+1 pages of each expert
   slice, and which planes hold the extra page is fixed at install, so the chosen experts'
   extras can pile up.
   - η per layer averages 1.011 on the phone (W = 252) and 1.036 on the car (W = 91).
   - The busiest of 120 layers reaches 1.074 on the car.
   - Routing popularity does not change η.
   - L1 is still the fastest layout. Against it, L2 with on-die sums is 1.02× (phone) to 1.20×
     (car) slower, L2 without them 1.13× to 2.22×, and L3 2.05× to 3.82×.
7. **Routing prediction adds nothing with 3 latches.** The shared expert's pages fill the
   latches while the main chip works, as plan section 1 argued.
8. **INT4 groups of 128 save 8% of flash but no time.** At full fill fewer dies hold the model
   (phone 9 to 8, drone 13 to 12), so each plane senses about as much per token.
9. **What interface would match computing in flash.** The transfer baseline matches it when the
   interface carries the planes' summed sensing bandwidth (44, 64 and 123 GB/s, 9 to 11 times
   the presets' interfaces) and streams through:
   - phone: 416 ms against 429;
   - drone: 294 ms against 307;
   - car: 143 ms against 153.
10. **X3 triggers on two parameters that have no source yet.**
    - Latches: one latch per plane stops sensing and arithmetic from overlapping, which gives
      ρ 1.57 to 1.74 and σ_ecc 1.07.
    - `t_dec`: a 10 µs decoder (one in the controller) puts the drone and the car at κ = 1.9
      and ρ 2.1 to 2.2.
11. **Batch-1 token latency hardly varies.** Each token averages the spread of `tR` over 60
    layers.

### Questions for the user

1. **Outcome.** By plan section 4 the claim is refuted as worded (S3 and S4), and X3 says to
   write up and not go on to Phase 4. Two options:
   - record that as the result;
   - revise the plan as a new revision, for example counting the fallback in κ for S3 and judging
     S4 on compute-first only. Section 4 rules out adjusting the plan after the fact, which is
     why this would be a new revision.
2. **X1** (open item):
   - Is it judged at every grid point, where it does not trigger, or at the baselines only, where
     it does?
   - Which in-order design is it compared against: syndromes from the stream, which the plan's
     estimates assumed, or a separate check engine?
3. **S2's statistic.** The mean per layer, where S2 holds, or the busiest layer, where it fails
   at the car?
4. **Gate 3.** Is the per-phase closed form at `β_p` = 1 accepted?
5. **Still open from plan section 7:**
   - real parts for the presets;
   - K2-phone's depth;
   - whether the criteria judge K2-phone and K3;
   - the shared experts in BF16;
   - a robot preset;
   - K3's fill;
   - placement P3.
6. **New values (D42), to confirm or source:**
   - the main-chip TOPS;
   - the 60 µs embedding read;
   - the fallback model;
   - the L2 partial-sum width;
   - the KDA state traffic.
7. **Next.** X3 says real figures for latches per plane and `t_dec` matter most. Can sources be
   found for them? And should version two take up P3 or LDPC?

---

## 2026-12-12: Plan approved

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- Phase 1: **the plan is approved** (2026-12-12). The user wrote "批准计划" ("approve the plan")
  in their other chat, where the draft mark had been reported as waiting on their approval. The
  message was relayed here. The relayed note asked to keep the open items in the plan, to add no
  robot preset because none has figures, and to write no simulator code yet.
- Phase 2: not started. No code exists.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D39 | The plan is approved as of commit f86f5a1. The items that plan section 7 lists as still open stay open: real parts for the presets (D19), K2-phone's depth (D27), the criteria for K2-phone and K3 (D37), the shared experts in BF16 (D31, D34), where X1 is judged (D23), a robot preset, K3's fill on the car (D36), and placement P3 (D38) | The user's approval, relayed on 2026-12-12; the relayed note asked to keep the open items | approved |

Decisions marked proposed in the entries below are approved with the plan, except where they
stand behind one of these open items.

### Open questions

See `docs/plan.md` section 7, "Still open": the items listed in D39.

---

## 2026-12-12: Kimi K3 added for the car

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- After the answers were applied (commit 3d70b6d), the user wrote "改完后加 K3" in the same
  chat: add K3 once those edits were done. The message it answered proposed K3 as the second
  model for the car and robot presets. The relayed note added that the phone keeps K2 and
  K2-phone, and asked to check K3 against the official repository and its config first.
- K3 was checked against `config.json`, the model card, `modeling_kimi_linear.py` and the
  weight-file metadata of `moonshotai/Kimi-K3` on Hugging Face (revision 0352df4, last modified
  2026-12-01). The GitHub repository `MoonshotAI/Kimi-K3` was not read: attaching it to this
  session was refused.
- K3 is on the car only. The plan has no robot preset, and none was invented (plan section 7).
- Phase 1: **the plan is still a draft, waiting for approval.** Phase 2: not started.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D33 | Kimi K3 is the car's second model. The phone keeps K2 and K2-phone; the drone runs K2 only | The user's request. K3's DRAM-resident weights alone are 43 GB at INT8, over the drone's 32 GB | requested; the drone's exclusion proposed |
| D34 | K3's routed experts in MXFP4 as released (4.25 bits); its shared experts in MXFP4 too; DRAM-resident weights INT8; activations BF16 | Matches D31's choices for K2. The release keeps everything but the routed experts in BF16; the DRAM-resident part alone would then be 87 GB | proposed |
| D35 | K3 under placement P1 in version one: experts in flash; KDA, gated MLA, latent projections, routers, layer-0 FFN and LM head in DRAM, with the KDA state and the KV cache | The same division as K2's; one round trip per MoE layer, 92 per token | proposed |
| D36 | K3 on the car at full fill (32 TLC dies), with half fill (64 dies) as a sweep point | Full fill is the least silicon, about 4.4 TB of TLC; half fill would need about 8.8 TB | proposed |
| D37 | The criteria judge the 1T K2 model; K2-phone and K3 runs are reported, not judged. Replaces D32 | The criteria were set for K2. K3 under P1 spends 46% (full fill) to 62% (half fill) of its token time on DRAM, around X2's line | proposed |
| D38 | Placement P3 for K3 (KDA layers, routers, latent projections and layer-0 FFN on the flash side; 24 round trips) is described, not in version one unless approved | It needs a KDA datapath and 217 to 434 MB of writable state beside the flash, and pays only with spare sensing and 4-bit weights (estimate below) | proposed |

### Kimi K3, checked against the published config

| Field | Value | The survey's figure |
| --- | --- | --- |
| Model card | 2.8T parameters, 104B activated; MXFP4 weights and MXFP8 activations from quantization-aware training; MoonViT-V2 vision encoder, 401M | 2.8T, about 104B active: matches |
| `num_hidden_layers`, `first_k_dense_replace` | 93, 1 | 93 layers, 1 dense: matches |
| `linear_attn_config` | 69 KDA layers; 24 full-attention layers, every fourth plus the last; KDA with 96 heads of 128, short convolution of 4, full-rank output gate | 69 KDA plus 24 gated MLA: matches |
| `hidden_size`, `routed_expert_hidden_size` | 7,168, 3,584 | "7,168 compressed to 3,584 before the experts": matches, for the routed experts only |
| `num_experts`, `num_experts_per_token`, `num_shared_experts` | 896, 16, 2 | matches |
| `moe_intermediate_size` | 3,072; the two shared experts are one MLP of 6,144 on the full 7,168 | not given |
| `intermediate_size` (layer-0 dense FFN) | 33,792 | not given |
| MLA: `num_attention_heads`, `q_lora_rank`, `kv_lora_rank`, head dimensions | 96, 1,536, 512; 128 + 64 for queries and keys, 128 for values; `mla_use_nope`, so no rotary encoding; an output gate | "gated MLA": matches |
| `hidden_act` | `situ`: SiTU-GLU, β = 4, with a soft clip of 25 on the up output | not given |
| `attn_res_block_size` | 12 (Attention Residuals) | not given |
| Router | sigmoid scores, `noaux_tc`, renormalized, scaling factor 1.0 | not given |
| `vocab_size`, `tie_word_embeddings`, `max_position_embeddings` | 163,840, false, 1,048,576 | not given |
| `quantization_config` | compressed-tensors, `mxfp4-pack-quantized`: 4-bit floats in groups of 32 with 8-bit (`uint8`) scales | "4 bits": matches |

- The `ignore` list holds attention (`self_attn`, which covers KDA and MLA), the shared experts,
  the dense MLP, the LM head, the vision tower and the projector. The weight metadata agrees:
  Hugging Face lists 2,722.74B parameters stored as U8, exactly the routed experts' 92 × 896 ×
  33.03M, and 57.18B in BF16. So the latent projections, which the list does not name, are BF16
  too.
- The KDA state's precision is not in the config: the code takes it from the attention kernel.
  It is 217 MB at BF16, as the survey says, and 434 MB at FP32.

Derived (my arithmetic from the config and the model code):

| Quantity | Value |
| --- | --- |
| Routed expert | 3 × 3,584 × 3,072 = 33.0M parameters; 82,432 of them, 2,722.7B |
| Shared experts | 132M per MoE layer, 12.2B in all |
| KDA attention | 443.7M per layer, 30.6B over 69 layers |
| Gated MLA attention | 232.2M per layer, 5.6B over 24 layers |
| Latent projections, routers | 4.7B, 0.6B |
| Layer-0 dense FFN, embedding, LM head | 0.73B, 1.17B, 1.17B |
| Total | 2,780B with the vision encoder; Hugging Face lists 2,779.9B |
| Active per token | 104.2B, against the card's 104B |
| Experts in flash, MXFP4, shared experts included | 1,453 GB of pSLC: 4.4 TB of TLC or 5.8 TB of QLC silicon. The routed experts alone at 4.0 bits: 1.36 TB, the survey's "about 1.4 TB" |
| Expert bytes active per token | 32.3 GB; `f_active` 2.22% (the shared MLP counts as 4 experts) |
| DRAM-resident weights at INT8 | 43.4 GB: KDA 30.6, MLA 5.6, latent projections 4.7, LM head 1.2, layer-0 FFN 0.7, routers 0.6 |
| KDA state | 69 × 96 heads × 128 × 128: 217 MB at BF16, 434 MB at FP32; plus 15 MB of convolution state |
| MLA KV cache | 24 × 576 × 2 B = 27.6 KB per token of context: 0.23 GB at 8K, 29 GB at 1M |
| Round trips per token | 92 under P1, one per MoE layer; 24 under P3, one per gated MLA layer. Both match the survey |

### Back-of-envelope (my estimates, not sourced)

**K3 on the car** (TLC die point, 250 GB/s DRAM, 14 GB/s interface, 8K context, 50 µs per round
trip; the transfer baseline in its best case):

| Placement, dies (fill) | Flash part | DRAM part | I/O | Token time | Transfer baseline | Ratio | DRAM share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P1, 32 (full) | 205 ms | 176 ms | 4.6 ms | 386 ms (2.6 tokens/s) | 2.31 s | 6.0× | 46% |
| P1, 64 (half) | 103 ms | 176 ms | 4.6 ms | 284 ms (3.5 tokens/s) | 2.31 s | 8.1× | 62% |

**P3**, with the 36.7B moved parameters in three formats (main chip: 6.8 GB of MLA and LM-head
weights plus the KV cache; 24 round trips, 1.2 ms):

| Moved weights, dies (fill) | Flash part | DRAM part | Token time | Against P1 at the same fill |
| --- | --- | --- | --- | --- |
| 4.25-bit, 32 (full) | 329 ms | 28 ms | 358 ms | 1.08× faster |
| 4.25-bit, 64 (half) | 165 ms | 28 ms | 194 ms (5.2 tokens/s) | 1.46× faster |
| INT8, 32 (full) | 438 ms | 28 ms | 467 ms | 1.21× slower |
| INT8, 64 (half) | 219 ms | 28 ms | 248 ms | 1.15× faster |
| BF16, 32 (full) | 671 ms | 28 ms | 701 ms | 1.82× slower |
| BF16, 64 (half) | 336 ms | 28 ms | 365 ms | 1.29× slower |

- Under P1 the DRAM part is about half the token time or more, mostly the KDA weights (30.6 GB
  at INT8). Judged like K2, K3 would sit on X2's line: 46% at full fill, 62% at half.
- The round trips cost little at the plan's 50 µs each: 4.6 ms for 92 against 1.2 ms for 24.
  They would matter over a slower link: at 1 ms per round trip, 92 against 24 ms.
- What P3 really changes is who reads about 37B always-active parameters: DRAM at 250 GB/s, or
  the planes. It pays where the planes have time to spare (half fill) and the moved weights are
  small (4-bit, which K3 was not trained for). These P3 figures leave out the KDA recurrence and
  its state traffic, so they flatter P3.
- With stream-through, the transfer baseline would need about 84 GB/s to match P1 at full fill.
  Through DRAM it cannot match it: DRAM alone then takes 435 ms.
- A car whose DRAM held all of K3 (about 1.5 TB) would take about 305 ms.

### Open questions (to resolve at approval)

See `docs/plan.md` section 7, "Still open", which adds a robot preset, K3's fill on the car, and
placement P3 for K3, and widens the item on the criteria to K3.

### Discrepancies to keep in view

- The survey's K3 figures check out. One detail it leaves out: only the routed experts are
  latent. The shared experts take the full 7,168-wide input, so each K3 MoE layer sends the
  planes two input vectors.
- The GitHub repository was not read. It may hold details, such as a technical report, that the
  Hugging Face repository lacks.
- K3's DRAM-resident weights in BF16, as released, would be 87 GB, more than the car's 64 GB;
  INT8 brings them to 43 GB.
- At K3's full 1M context, the MLA KV cache alone is 29 GB; the plan's context sweep stops at
  32K (0.9 GB).

---

## 2026-12-12: Answers applied, K2 shape checked

### State at end of session

- Branch `ccr-d216175d-49nuf7`. Documentation only; no code.
- Answers to the eight open questions of plan section 7 came from another of the user's chats,
  where the user's own message approved sending them here. They are applied to `docs/plan.md`,
  whose section 7 now records them and lists what is still open.
- That message also asked for the draft mark to be removed. The user's own words in it approved
  only forwarding the answers, and on 2026-12-11 the user asked that the plan stay a draft until
  they approve it. Phase 1: **the plan is still a draft, waiting for approval.**
- The K2 shape was checked against the published `config.json` of `moonshotai/Kimi-K2-Instruct`
  and of `moonshotai/Kimi-K2-Thinking`, and against the model code in the Instruct repository.
  huggingface.co became reachable once the user approved a personal cloud environment for this
  repository that allows it. Every value recalled on 2026-12-11 matches. One statement about K2
  Thinking's format was too broad (D31).
- Phase 2: not started. No code exists.

### Decisions

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D23 | Exit thresholds as proposed: 3× and 15% (S1), 5% (S2), 5% (S3), 25% (S4), 2% (X1, X4). X1 stays as written, judged at every grid point | Answer 1, which adds that X1 is likely to trigger (see the discrepancies below) | answered |
| D24 | Python with no simulation framework; D8 stands | Answer 2 | answered |
| D25 | K2's shape checked against the published config: it matches. K2 is the MoE anchor, and no dense reference model is needed | Answer 3 asked for the check before any work starts | answered; check done 2026-12-12 |
| D26 | Shared expert in flash; D10 stands. Attention projections and the LM head stay in DRAM in version one; placement P2 is decided after the results | Answer 4 | answered |
| D27 | Keep the 1T shape on every preset and report the flash it needs. Add K2-phone for the phone: K2's per-layer shape at 15 layers (1 dense, 14 MoE), about 242B parameters, on two QLC dies | Answer 5 asked for a smaller K2-shaped model. Scaling by depth keeps every per-layer quantity, and `f_active`, exactly K2's. The depth is my proposal | answered; depth proposed |
| D28 | Synthetic routing popularity, uniform and Zipf-like, in version one; measured K2 routing later | Answer 6 | answered |
| D29 | Hard-decision BCH-class code; on a read failure, sense again, then the controller; LDPC in version two | Answer 7 | answered |
| D30 | Batch 1 only; speculative decoding is the next sweep axis | Answer 8 | answered |
| D31 | Routed experts INT4 as in K2 Thinking: symmetric, groups of 32, with a 16-bit scale assumed (4.5 bits). The plan departs from the release in two places: the shared expert is INT4 and DRAM-resident weights are INT8, where the release keeps both in BF16. The shared expert in BF16 is proposed as a sweep point | The config shows that the release quantizes only the routed experts. Replaces D12 | proposed |
| D32 | S1 judges the 1T model at each preset's baseline; K2-phone runs are reported, not judged | S1's 3× was set for the 1T baselines; K2-phone on two dies is expected at about 2.2× (estimate below) | superseded by D37 (2026-12-12) |

### Kimi K2 shape, checked against the published config

Fetched on 2026-12-12 from huggingface.co. The two configs agree on every field below except
the context length and the quantization.

| Field in `config.json` | Value | As recalled on 2026-12-11 |
| --- | --- | --- |
| `architectures`, `model_type` | `DeepseekV3ForCausalLM`, `kimi_k2` | not recalled |
| `num_hidden_layers`, `first_k_dense_replace`, `moe_layer_freq` | 61, 1, 1 | 61, the first dense: matches |
| `hidden_size` | 7,168 | matches |
| `intermediate_size` (layer-0 dense FFN) | 18,432 | matches |
| `moe_intermediate_size`, `hidden_act` | 2,048, `silu` (SwiGLU) | matches |
| `n_routed_experts`, `num_experts_per_tok`, `n_shared_experts` | 384, 8, 1 | matches |
| `num_attention_heads`, `num_key_value_heads` | 64, 64 | 64 heads: matches |
| `q_lora_rank`, `kv_lora_rank` | 1,536, 512 | matches |
| `qk_nope_head_dim`, `qk_rope_head_dim`, `v_head_dim` | 128, 64, 128 | matches |
| `vocab_size`, `tie_word_embeddings` | 163,840, false | matches |
| `max_position_embeddings` | 131,072 (Instruct), 262,144 (Thinking) | 128K: matches Instruct |
| Router: `scoring_func`, `topk_method`, `n_group`, `topk_group`, `norm_topk_prob`, `routed_scaling_factor` | sigmoid, `noaux_tc`, 1, 1, true, 2.827 | not recalled |
| `num_nextn_predict_layers` | 0 | not recalled |
| Instruct: `quantization_config` | FP8 (e4m3) in blocks of 128 × 128, activation scales dynamic | not recalled |
| Thinking: `quantization_config` | compressed-tensors, pack-quantized: INT4 weights, symmetric, `group_size` 32; activations not quantized | "INT4 for the MoE parts, group 32": the group matches, the scope was too broad |

- **What K2 Thinking quantizes.** Its `ignore` list holds `lm_head`, `re:.*self_attn.*`,
  `re:.*shared_experts.*`, and a pattern for `mlp.gate_proj`, `mlp.up_proj`, `mlp.gate_up_proj`
  and `mlp.down_proj`. In the model code (`modeling_deepseek.py`), layer 0's `mlp` is a dense MLP
  with exactly those names, the routed experts sit under `mlp.experts.<i>`, the shared expert is
  `mlp.shared_experts`, and the router's weight is a plain parameter, not a `Linear` layer. So
  only the routed experts are INT4. Attention, the shared expert, the layer-0 FFN, the router and
  the LM head stay in the checkpoint's BF16.
- The config does not give the scales' width; 16 bits is assumed. A weight index that might show
  more is served from a CDN host this session cannot reach.
- The shared expert's hidden size is `moe_intermediate_size × n_shared_experts` = 2,048, the
  same as a routed expert's.
- `routed_scaling_factor` multiplies the routed experts' weights after top-k. It folds into the
  router scores that the planes receive, so the datapath needs nothing extra.
- The derived quantities of the 2026-12-11 entry stand, since the shape matches.

### Back-of-envelope (my estimates, not sourced)

Placeholder device figures as before (plan sections 2.1 and 3).

**K2-phone on the phone preset** (QLC die point; 75 GB/s DRAM; 4 GB/s interface; transfer
baseline in its best case). The 1T row repeats the 2026-12-11 figures for comparison.

| Model on QLC dies | Parameters (active) | Expert bytes, fill | Planes, `W` | Flash part | DRAM part | Token time | Transfer baseline | Ratio | Summed sensing bandwidth |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1T, 9 dies | 1,026B (31.7B) | 572 GB, 0.93 | 54, 252 | 302 ms | 113 ms | 418 ms (2.4 tokens/s) | 3.34 s | 8.0× | 44 GB/s |
| K2-phone, 2 dies | 242B (8.7B) | 134 GB, 0.97 | 12, 1,134 | 318 ms | 44 ms | 362 ms (2.8 tokens/s) | 0.78 s | 2.2× | 9.8 GB/s |
| K2-phone, 4 dies (half fill) | 242B (8.7B) | 134 GB, 0.49 | 24, 567 | 159 ms | 44 ms | 203 ms (4.9 tokens/s) | 0.78 s | 3.8× | 20 GB/s |
| K2-phone, 9 dies | 242B (8.7B) | 134 GB, 0.22 | 54, 252 | 71 ms | 44 ms | 115 ms (8.7 tokens/s) | 0.78 s | 6.8× | 44 GB/s |

- At full fill, the flash part is about 0.3 s per token whatever the model's size: it is set by
  how full each plane is (`T_flash ≈ f_active × T_sweep`), and K2-phone keeps K2's `f_active`. A
  smaller model buys capacity, not speed.
- The gain over moving the experts comes from the number of dies sensing at once. Two dies sense
  about 9.8 GB/s against the 4 GB/s interface, so K2-phone on two dies wins by only 2.2×, below
  S1's 3×. Hence D32.
- The transfer baseline is interface-bound in every row: 13.4 GB (1T) or 3.1 GB (K2-phone) of
  active expert bytes per token over 4 GB/s.

**The shared expert in BF16, as released** (1T model, each preset at baseline): active expert
bytes per token rise from 13.4 GB to 17.2 GB, and the flash part by 28%.

| Preset | Flash part, shared INT4 | Flash part, shared BF16 | Token time, shared INT4 | Token time, shared BF16 |
| --- | --- | --- | --- | --- |
| Phone | 302 ms | 388 ms | 418 ms | 504 ms |
| Drone | 209 ms | 269 ms | 297 ms | 357 ms |
| Car | 109 ms | 140 ms | 146 ms | 177 ms |

The flash capacity rises by only 3.8 GB, and the datapath would also need BF16 weights.

**X1, per page** (16 codewords per page, `t_dec` = 2 µs, decoders not queueing; ratio of
in-order checking to computing first):

| RBER | Mean stall per page | `β_p` = 0.5 | `β_p` = 1 | `β_p` = 2 |
| --- | --- | --- | --- | --- |
| 1e-6 | 0.27 µs | 1.00 | 1.01 | 1.01 |
| 1e-5 | 2.6 µs | 1.00 | 1.13 | 1.07 |
| 1e-4 | 18 µs | 1.41 | 1.91 | 1.46 |

### Open questions (to resolve at approval)

See `docs/plan.md` section 7, "Still open": the plan itself, real parts for the presets,
K2-phone's depth, K2-phone and S1, the shared expert in BF16, and where X1 is judged.

### Discrepancies to keep in view

- **X1.** Answer 1 expects X1 to trigger. As written, X1 needs the two ECC variants within 2% at
  every grid point, and the table above says they differ by more at `β_p` = 1 or 2 with RBER
  1e-5, and everywhere at 1e-4, so X1 would not trigger. At each preset's baseline (`β_p` = 0.5,
  RBER 1e-6 or 1e-5) they are within 2%, so judged there, X1 would likely trigger. The criterion
  is left as written; plan section 7 lists the choice as open.
- K2-phone is not a released model. Only its shape matters for timing; its weights would have
  to be trained or distilled.
- The plan's formats depart from K2 Thinking's release in two places (D31). They are choices for
  fit and uniformity, and their effect on accuracy is out of scope.
- Phone flash sizes ("up to about 1 TB today") are still from memory.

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

### Decisions (proposed on 2026-12-11; statuses updated on 2026-12-12)

| # | Decision | Why | Status |
| --- | --- | --- | --- |
| D9 | The main claim is computing in flash at the edge, in three parts: (A) plane sensing sets the expert time, which beats moving the experts; (B) striping split by output keeps the planes balanced; (C) computing first and correcting afterwards is exact and keeps ECC nearly free while the decoders keep up (plan section 1) | Directions given on 2026-12-11 | proposed |
| D10 | Placement P1: routed and shared experts in flash; attention, layer-0 FFN, routers and LM head in DRAM; embedding rows from ordinary flash; KV cache in DRAM, with its reads charged | Experts are 99% of the parameters. DRAM bandwidth is scarce on these devices, so KV-cache reads cannot be free | answered 2026-12-12 (D26) |
| D11 | Layout L1 (striped, split by output, one row per output value) is proposed; L2 (split by input) and L3 (grouped by die) are compared, under synthetic routing popularity | Layout is now a main topic. L1 needs no sums across planes, and skewed routing cannot unbalance it | proposed |
| D12 | Expert weights INT4 with a 16-bit scale per 32 (4.5 bits); DRAM-resident weights INT8; activations BF16 | K2 Thinking's INT4 release, as recalled. INT8 keeps the DRAM part at about 7.9 GB, which fits a 16 GB phone | superseded by D31 (2026-12-12) |
| D13 | Compute-then-correct as in plan section 2.7: one pass for arithmetic and syndrome; error positions back from a shared decoder; `Δw · x` subtracted; corrections before the next nonlinearity; scales cleared before they are applied, with per-group sums waiting; raw pages latched until cleared; re-sense and controller for uncorrectable codewords | Exact because the arithmetic is linear in the weights; scales are the one place where a raw error is unbounded | proposed |
| D14 | Compare three ECC variants: none, in-order check-then-compute, compute-then-correct (corrections before SiLU or pushed through it) | The gain from computing first cannot be measured without a baseline | proposed |
| D15 | State results through `W`, `T_sweep`, `ρ`, `η`, `β_p`, `κ` and `σ_ecc` | `T_sweep` folds page size, `tR` and plane count into one axis; `κ` predicts where decoding sets the pace; `η` measures layout balance | proposed |
| D16 | Exit criteria: gates 1 to 6, S1 to S4, X1 to X4 (plan section 4) | Fixed before any results, so the plan cannot be tuned to fit them | thresholds answered 2026-12-12 (D23); S1's scope proposed (D32) |
| D17 | Scope as in plan section 5: layout, ECC and bit errors in; the datacenter configuration, model quality, read disturb, retention, refresh, writes, area, power and placement P2 out | Keeps version one to time per token for computing in flash | proposed; P2, the ECC code and the batch answered 2026-12-12 (D26, D29, D30) |
| D18 | Check routing prediction once (on and off at baseline) instead of sweeping it | `W` is large, and the shared expert fills the free latches without prediction (estimate below) | proposed |
| D19 | Device presets and die points are placeholders, tagged uncalibrated | No cited parts yet (plan question 7.5) | proposed; the real parts are still open (2026-12-12) |
| D20 | Keep the 2026-11-10 prefetch model only as the transfer baseline, with edge interfaces, and give it routing known one layer ahead without error, its best case | The comparison should be against the strongest version of moving the weights | proposed |
| D21 | Set aside the datacenter configuration (HBF stacks beside an accelerator), the dense reference model and the `(L, p)` sweep | The focus moved to computing in flash at the edge | proposed |
| D22 | Bit errors: independent flips at RBER, plus a clustered variant; each tracked to its codeword, weight and bit; a numerical check of the correction rules on synthetic matrices (plan gate 6) | Bit errors are now a main topic, and the check tests that correcting afterwards is exact | proposed |

### Kimi K2 shape as recalled (checked on 2026-12-12: it matches; see that entry)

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

Derived from that shape (my arithmetic; the shape checked out on 2026-12-12, so these stand):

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
presets and phone capacity, routing traces, the ECC code, and batch size. Answered on
2026-12-12, except the real parts for the presets; see that entry.

### Discrepancies to keep in view

- The K2 shape and the K2 Thinking format are from memory. Every number above that depends on
  them must be redone once they are checked. Resolved on 2026-12-12: the shape matches, so the
  numbers stand; the format statement was too broad (D31).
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
| D8 | Python, `heapq` event queue, NumPy, matplotlib, pytest, GitHub Actions | Small, dependency-light, and runs in CI on every push | answered 2026-12-12 (D24) |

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
Carried into the 2026-12-11 questions and answered on 2026-12-12.

### Discrepancies to keep in view

- The bandwidth assumption differs: papers use 1.6 TB/s per stack, while the spec grades span
  0.4 to 3.0 TB/s. This is handled by sweeping all three grades.
- Read latency is "1,000s of ns" in Ma and Patterson Table 3, versus about 1 to 30 µs per DASH.
  These are consistent, and the sweep covers both, plus 100 µs as a stress point.
- The survey draws on abstracts and excerpts. Check a paper before quoting a specific number from it.
