# 手机每秒 50 个 token：最省组合扫描（探索性，未校准）

写于 2026-12-22，用户要求（“如何在手机上达到50”，然后“开线程扫一下”）。每秒 50 个 token
就是每个 token 20 ms。这是探索，不按 plan 第 4 节评判，也不改变已记录的结果。**所有器件
数字都是占位假设（placeholder），没有校准。**

完整结果在 `results/phone_target.md` 和 `results/phone_target.csv`，代码在
`hbf_sim/phone_target.py`，命令是 `python -m hbf_sim phone-target`。

## 2026-12-23（读干扰）：刷新前能读多少次，刷新要花多少

用户要查读干扰（read disturb）的上限（“查读干扰上限”）。每读一页，同一个 block 里其他单元都要承受一次
导通电压；读够了次数，就得把 block 的数据搬到别处再擦掉，这叫刷新（refresh，也叫 read reclaim）。这一节
把查到的上限换成刷新的代价，加进手机结果。代码在 `hbf_sim/read_disturb.py`，结果仍在
`results/phone_package.md`，结尾有 `加字线和刷新` 几列。

**结论：查到的上限从 1 万到 480 万次，差了两个数量级，没有一个是 3D NAND pSLC 的实测。按 100 万次（中间），
刷新只多 0.4 pJ/bit，手机 K2 从 91 ms 变成 104 ms/token，block 约两小时刷新一次，寿命不是问题。按 10 万次
（悲观），刷新比读本身还贵（多 6 到 7 pJ/bit），plane 有约 40% 的时间在写，K2 变成 0.57 s。按 1 万次
（寿命末期），这个方案跑不起来。所以这个数是现在最该先测的。**

| 情形 | 刷新前读次数 | 写加擦能耗 | 每 bit 多出 | 32 颗读优化 die | 16 颗 die |
| --- | --- | --- | --- | --- | --- |
| 乐观 | 480 万 | 0.44 nJ/bit | 约 0.05 pJ | 34 ms（不变） | 165 ms（不变，卡在 die） |
| 中间 | 100 万 | 0.7 nJ/bit | 约 0.4 pJ | 104 ms（原来 91 ms） | 226 ms（原来 216 ms） |
| 悲观 | 10 万 | 1.06 nJ/bit | 约 6 到 7 pJ | 573 ms（原来 272 ms） | 673 ms（原来 453 ms） |
| 寿命末期 | 1 万 | | 约 60 pJ | 跑不起来 | 跑不起来 |

表里的毫秒数都已含字线优化（上一节的“加字线”）。悲观那行，写占掉约 40% 的 plane 时间，模型按“只看 die
的时间乘以 1.4”算，是粗估。

### 查到的上限

| 数 | 是什么 | 出处 |
| --- | --- | --- |
| 约 100 万次 | SLC 刷新前读次数的经验值（MLC 约 10 万） | [Micron，Cooke 2007](https://cushychicken.github.io/assets/cooke_inconvenient_truths.pdf) |
| 25 万到 480 万次 | 平面 SLC 和 MLC 芯片开始出现读干扰错误的读次数 | [Grupp 等 MICRO 2009](https://cmrr-star.ucsd.edu/static/pubs/flash_characterization.pdf) |
| 新片 10 万次，寿命末期 1 万次 | 工业 SLC 的刷新阈值 | [Swissbit 可靠性资料](https://sc-c.digikeyassets.com/-/media/Images/Product%20Highlights/S/Swissbit/Memory%20Storage%20Solutions/pdf/swissbit-reliability-data-integrity.pdf) |
| 10 万到 100 万次；自己模拟的首次触发中位 421 万次 | SLC 做成 HBF 的刷新间隔（引 Oliveira 2026 和 Cai 2015）；模拟是 ECC 纠 3 个错、到 2 个错就刷新 | [HBFresh，Zhu 等 2026](https://arxiv.org/abs/2611.36929) |
| 比 2Y nm 平面弱 96.7% | 3D 电荷俘获（charge trap）MLC，30 到 40 层，读 90 万次的例子 | [Luo 等 SIGMETRICS 2018](https://www.pdl.cmu.edu/PDL-FTP/NVM/18sigmetrics_3dflash.pdf) |
| 低于 4 万次 | TLC（转引 Ha 等 2016） | [Li 等 ACM TODAES 2020](https://bgerofi.github.io/papers/jli-DAES20.pdf) |

乐观取 Grupp 的上端 480 万；中间取 Micron 和 Grupp 都落在的 100 万；悲观取 Swissbit 新片的 10 万；寿命末期
取 Swissbit 的 1 万。Luo 2018 说 3D 电荷俘获比平面弱很多，这偏向乐观一端，但那是 MLC、30 到 40 层，没有
pSLC 的数。

### 跟导通电压、温度、写擦次数的关系

- **导通电压（pass voltage）：** [Cai 等 DSN 2015](https://arxiv.org/abs/1805.03283)（2Y nm 平面 MLC）里，读 10 万次时
  导通电压降 2%，原始误码率（RBER）能降一半；在那颗芯片上最多安全降 4%。上一节把 pSLC 的导通电压从 5 V
  降到 3.5 V，方向上对读干扰有利，降了多少上限没有数。
- **温度：** [Chen 等 Micromachines 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8538043/)（64 层 3D 电荷俘获 TLC，
  读 3000 次）发现低温时读干扰明显更重，-25 °C 以下尤其；70 °C 时部分恢复。手机在冬天户外会更差，没有量化。
- **写擦次数（P/E cycles）：** Swissbit 的阈值从新片 10 万次降到寿命末期 1 万次；Li 等 2020 拟合的误码率随写擦
  次数和读次数一起上升。磨损越多，上限越低，刷新越勤，形成正反馈。

### 刷新的代价怎么算

- **一个 block 每秒读多少次：** 如果把常读的数据（共享专家、注意力）和少读的路由专家混着放，每个 block
  看到的是平均读速率：每块页数 × 每秒感测字节 ÷ 存的字节。每块页数 = 层数 × 子块数，加了字线优化后是
  300 × 2 = 600。32 颗读优化 die 在 34 ms/token 时约 400 次/秒，104 ms 时约 130 次/秒。
- **不混着放会怎样：** 一个 block 全放每次都读的权重，每个 token 就要读满 600 次，按每秒约 10 个 token 就是
  每秒约 6000 次，100 万次只要约 3 分钟。所以布局必须把常读的页摊到所有 block 里（常读的只占约 1%）。
- **能耗：** 每读一页用掉 block 预算的 1 ÷ 上限，一次刷新要写满 600 页再擦一次，所以每 bit 多出
  “600 × 写加擦能耗 ÷ 上限”。写加擦取 [Grupp 2009](https://cmrr-star.ucsd.edu/static/pubs/flash_characterization.pdf)
  平面 SLC 的实测：写 0.41 到 1.01 nJ/bit，擦 0.011 到 0.093 nJ/bit。我们的读只有约 2.5 pJ/bit，所以写比读贵
  几百倍，上限一低，刷新就压过读。
- **写占的时间：** 每次读带来 600 ÷ 上限次写，写一页按 200 µs（占位）、读一页 3 µs 算。
- **寿命：** 每小时生成刷新的次数 = 3600 × 读速率 ÷ 上限。pSLC 写擦寿命：[Swissbit N-26m2](https://www.farnell.com/datasheets/3398807.pdf)
  （BiCS 3D TLC 当 pSLC）80 GB 盘写入寿命 1550 到 2900 TB，约 2 万到 3.6 万次整盘写；HBFresh 转引 Micron 用 10 万次。
  中间（100 万次上限、3 万次写擦）约 6 万小时的连续生成才磨完；悲观（10 万次、2 万次写擦）约 2 万小时。
  手机上每天生成几小时，都够用好几年。

### 能做的

- 布局把常读的页均匀摊开（上面说的混放），这是必须的。
- 只刷新快出错的页而不是整块：HBFresh 用这个办法，比最好的固定阈值少写 19% 到 61% 的页。
- 每块页数少一点：刷新代价跟每块页数成正比，小 block（上一节的少子块）对字线和刷新都有利。
- 降低导通电压：对字线能耗和读干扰都有利。

### 这次也没找到的

- 3D NAND pSLC 的读干扰上限、它跟温度和写擦次数的具体关系。
- 3D NAND pSLC 写一页的能耗和时间（用的是 2009 年平面 SLC 的能耗，时间是占位）。

## 2026-12-23（字线）：字线能耗能省多少

用户问字线（wordline）能不能优化（“Wordline能不能优化”），然后要求算一下（“让线程算一下”）。这一节用
`hbf_sim/flash_energy.py` 的模型逐条量化四个方向，再重算手机。结果仍在 `results/phone_package.md`，结尾
有 `连读页数` 和 `加字线` 两组列。

**结论：最管用的是连读不放电（Vpass hold）。一个专家的页在一个 plane 上本来就是连着读的，单这一条就把
中间值的字线从 3.0 降到 0.5 pJ/bit。四个方向一起用，字线只剩约 0.06 pJ/bit，几乎不算数了。剩下的主要是
位线（约 1 pJ/bit）和外围（periphery）。重算后：**

- **32 颗读优化 die（tR 3 µs）：乐观 34 ms/token（约 29 token/s），中间 91 ms（原来 175 ms），悲观
  0.27 s（原来 0.68 s）。**
- **16 颗 die（一个封装，QLC 20 µs 当 pSLC）：乐观仍是 165 ms（卡在 die），中间 216 ms（原来 289 ms），
  悲观 0.45 s（原来 0.75 s）。** QLC die 的外围每 bit 约 5.8 pJ，比字线省下的多，所以改善有限。
- **更正 PR #9：** 九个旋钮里的“300 层降到 128 层”会把每颗 die 的容量降到原来的 128/300（如果 die 点是
  300 层），16 颗 die 只剩约 470 GB，放不下 572 GB 的专家。这次把旋钮一端改成层数保持 300，用连读、
  导通电压 2.6 V、1 个子块、外部供电和电荷回收代替。读优化 3 µs die 合计约 0.55 pJ/bit，仍在 0.4 到
  0.8 里；32 颗 die 是 29 ms，卡在 die 数上。

| 情形 | 每 bit 能耗（QLC 20 µs / 读优化 3 µs） | 功耗 | 16 颗 die | 32 颗 die |
| --- | --- | --- | --- | --- |
| 乐观（阵列低端） | 6.6 / 1.9 pJ | 6 W | 165 ms（卡在 die） | 43 ms |
| 乐观加字线 | 6.1 / 1.4 pJ | 6 W | 165 ms（卡在 die） | 34 ms |
| 中间 | 10.2 / 5.4 pJ | 3.5 W | 289 ms | 175 ms |
| 中间加字线 | 7.2 / 2.5 pJ | 3.5 W | 216 ms | 91 ms |
| 悲观（阵列高端） | 19.5 / 14.8 pJ | 2.2 W | 749 ms | 677 ms |
| 悲观加字线 | 10.0 / 5.3 pJ | 2.2 W | 453 ms | 272 ms |
| 旋钮推到头（层数保持 300） | 2.0 / 0.55 pJ | 6 W | 165 ms（卡在 die） | 29 ms（卡在 die） |

“加字线”用的是看起来不用新器件物理就能做到的一组：连读页数按布局算、导通电压 3.5 V、每块字线板 2 个
子块、泵效率 0.6、电荷回收 0.3。

### PR #9 的九个旋钮里已经有哪些

九个旋钮里跟字线有关的有四个：连读 4 页（hold 4）、导通电压 3.5 V、泵效率 0.5、128 层。这次的“乐观、
中间、悲观”三端原来都没有这些，这次另算“加字线”三端，不重复。旋钮一端换成了新的一组（见上），
不再用 128 层，也不再用随手定的 4 页，而用布局算出来的页数。

### 字线能耗的公式

每 bit 的字线能耗 = 一次升压的能耗 ÷ 连读页数 + 每多读一页多充一条字线。一次升压是“(层数 − 1) × 每块
字线板的子块数 × 单元栅电容 × 导通电压² ÷ 电源效率 × (1 − 回收比例)”。连读时，上一页选中的那条字线要
从读电压升回导通电压，所以每多读一页还要多付一条字线。

### 每条单独用，从中间值出发

| 方向 | 改法 | 字线（pJ/bit） | 阵列合计（pJ/bit） |
| --- | --- | --- | --- |
| 中间值（无优化） | 300 层、导通电压 5 V、4 个子块、泵 0.4 | 2.99 | 4.41 |
| 连读不放电（Vpass hold） | 每阶段连读（L1：读优化 die 32 颗 6 页） | 0.51 | 1.93 |
| 连读不放电 | 两个阶段的 block 同时保持（非标准块译码）：12 页 | 0.26 | 1.68 |
| 连读不放电 | 专家整块放一颗 die（L3：约 43 页） | 0.08 | 1.50 |
| 降低导通电压（lower V_pass） | 5 V 降到 4 V | 1.91 | 3.34 |
| 降低导通电压 | 5 V 降到 3.5 V | 1.47 | 2.89 |
| 降低导通电压 | 5 V 降到 2.6 V | 0.81 | 2.23 |
| 缩短串（shorter string） | 300 层降到 200 层 | 1.99 | 3.41 |
| 缩短串 | 300 层降到 128 层 | 1.27 | 2.69 |
| 小 block（fewer sub-blocks） | 每块字线板 4 个子块降到 2 个 | 1.50 | 2.92 |
| 小 block | 降到 1 个 | 0.75 | 2.17 |
| 电荷泵（charge pump） | 效率 0.4 提到 0.6（键合 CMOS 上的泵） | 1.99 | 3.42 |
| 外部供电（outside rail） | 导通电压直接从手机电池或 PMIC 取，效率约 0.8 | 1.50 | 2.92 |
| 电荷回收（charge recycling） | 上一个 block 的字线电荷倒 30% 给下一个 | 2.09 | 3.52 |
| 电荷回收 | 两组等电容平分电荷的上限 50% | 1.50 | 2.92 |

叠起来（从中间值，读优化 die 32 颗）：连读 6 页后 0.51，导通电压 3.5 V 后 0.25，2 个子块后 0.12，泵 0.6 后
0.08，回收 0.3 后 0.06 pJ/bit。

### 每个方向的说明和代价

1. **连读不放电。** 模拟器的 L1 布局把每个专家切到所有 plane 上，一个 plane 每阶段连着读同一个专家的
   几页：读优化 die 32 颗是 6 页（阶段 A 8 页、阶段 B 4 页），QLC 16 颗约 8 页，QLC 32 颗 4 页。这几页
   放在同一个 block，读完一页只换选中的字线，其余字线留在导通电压。模拟器是先读完所有专家的阶段 A 再读
   阶段 B，所以每个专家升压两次；要升一次（12 页），得让两个 block 的字线同时保持，这不是标准的块译码
   （block decoder）做法。L3 布局（专家整块放一颗 die）每次能连读约 43 页，但模拟出来的时间从 29 ms
   变成 74 ms（读优化 die 32 颗、P2、投机），因为负载不均。[SanDisk 专利 US7606079](https://patents.google.com/patent/US7606079)
   讲的是另一种省法：对没编程的字线用低一点的导通电压（例子里约 6 V 降到 2 到 4 V），没给省多少。
2. **降低导通电压。** pSLC 只有一个编程态，导通电压只要比它的最高阈值高出一截。FlashPower 的 SLC 默认
   4.5 V；[Kim 等 JSSC 2021](https://people.ece.umn.edu/groups/VLSIresearch/papers/2021/JSSC21_NAND.pdf) 的演示用 2.6 V，
   但那是 65 nm 平面、16 个单元一串，300 层的长串要更大的过驱动才有足够的电流。所以 3.5 V 算“看起来能做到”，
   2.6 V 算推到头。代价是串电流变小，感测要更久或更容易错，没量化。
3. **缩短串和小 block。** 缩短串（少层）省字线，但容量同比例下降：128 层只有 300 层的 43%，手机封装放
   不下 K2，所以这次不用。小 block 指每块字线板跨的子块（sub-block）少：字线电容同比例下降，层数不变，
   代价是要多挖隔离槽（slit），密度下降多少没找到数（占位）。
4. **电荷泵、外部供电和电荷回收。** 片上泵效率没找到公开值，0.4 和 0.6 都是占位。导通电压在 3.4 V 以下时，
   可以直接从手机电池（约 3.4 到 4.4 V）充字线，效率约等于导通电压 ÷ 电池电压，取 0.8（占位）。电荷回收是
   读完一个 block 后，把它字线上的电荷先倒给下一个 block 的字线再放掉，两组电容一样大时最多省一半，0.3 是占位。

### 读干扰（read disturb）

每读一页，同一个 block 里其他单元都要承受一次导通电压，读多了阈值会被抬高。连读不改变读的次数，每次读
承受导通电压的时间也差不多（页是一页接一页读的），所以对读干扰影响很小；页之间有空档时会稍多一点，没量化。
降低导通电压对读干扰有利：[Cai 等 DSN 2015](https://arxiv.org/abs/1805.03283)（2Y nm 平面 MLC）里，读 10 万次时导通电压
降 2% 能让原始误码率（RBER）降到一半，原始误码率随读次数大致线性上升，测到 100 万次。

真正要算的是读的次数。按 L1 布局，一个 block（每 plane 300 层 × 2 个子块 = 600 页）放约 50 个专家的片段，
均匀路由下每个 token 读这个 block 约 12 页，放了共享专家的 block 约 25 页。按约 30 token/s 连续生成，每个
block 每秒读约 375 到 750 次，10 万次只要 2 到 4 分钟，100 万次 22 到 44 分钟。要靠刷新（refresh：把 block
重写一遍）来清掉。刷新的代价：

- 能耗：每读一页摊到的写入 = 600 ÷ 刷新前允许的读次数。假设写一页的能耗是读的 20 倍（占位），允许 10 万次
  时多约 12%，100 万次时多约 1.2%。
- 寿命：允许 10 万次时，热的 block 每小时生成刷新约 18 次；pSLC 写擦寿命假设 3 万次（占位），约 1,700 小时的
  连续生成。允许 100 万次时约 17,000 小时。

pSLC 的读干扰上限和写入能耗都没找到公开值，这一项可能是这个方案的主要风险，比字线能耗更值得先查清。模型
里还没算刷新。

### 这次也没找到的

- 3D NAND 读电压电荷泵的效率、外部高压供电的实际效率。
- 子块数减少的面积代价。
- pSLC 的读干扰上限（多少次要刷新）和写一页的能耗。

## 2026-12-23（再算）：读能耗从位线和字线逐项推

> 这一节的“九个旋钮”用了 128 层，会让手机封装放不下 K2，已在上一节更正；阵列和外围的推法仍然有效。

用户觉得 10 pJ/bit 偏高（“10pjperbitbseems a lot”），指出整页读出不算额外成本（专家权重排满整页），
又提到阵列本身的感测（raw array sense）据说只有 1 到 10 pJ/bit，要求重算（“重算”）。这一节把每 bit
读能耗拆成阵列（array）和外围（periphery）两块，逐项推出来，再重算手机结果。代码在
`hbf_sim/flash_energy.py`，结果仍在 `results/phone_package.md`。

**结论：阵列本身每 bit 约 0.9 到 14 pJ，中间约 4.4 pJ，跟“1 到 10”大致一致。数据手册的 24 pJ/bit
里约 20 pJ 是外围：读的 57 µs 里一直在耗的固定电流和偏置电流。本设计的 die tR 短（QLC 20 µs，读优化
3 到 5 µs），外围摊到每 bit 只有约 1 到 6 pJ。换上这个范围后：**

- **一个封装（16 颗 die）：K2 乐观约 165 ms/token，这时卡的是 die，不是功耗**；中间约 0.29 s，悲观
  约 0.75 s（最差的组合 1.3 s）。
- **32 颗读优化 die（tR 3 µs）：乐观约 43 ms/token（约 23 token/s）**，中间约 0.18 s，悲观约 0.68 s。
- **把下面九个设计旋钮都用上，每 bit 约 0.66 pJ（读优化 3 µs die），正好落在 20 ms、6 W 要的 0.4 到
  0.8 pJ/bit 里。** 这时 32 颗读优化 die 是 29 ms，卡在 die 数上；要 20 ms 还得更多 die（PR #6 算过要
  62 到 74 颗读优化 die），手机一个封装放不下。

| 情形 | 每 bit 能耗（QLC 20 µs / 读优化 3 µs） | 功耗 | 16 颗 die | 32 颗 die |
| --- | --- | --- | --- | --- |
| 乐观（阵列低端） | 6.6 / 1.9 pJ | 6 W | 165 ms（卡在 die） | 43 ms |
| 中间 | 10.2 / 5.4 pJ | 3.5 W | 289 ms | 175 ms |
| 悲观（阵列高端） | 19.5 / 14.8 pJ | 2.2 W | 749 ms | 677 ms |
| 九个旋钮都用上 | 2.1 / 0.66 pJ | 6 W | 165 ms（卡在 die） | 29 ms（卡在 die） |

### 阵列每 bit 能耗，逐项

整页的位线都要预充（all-bitline sensing），所以每条位线就是一个 bit；字线电容随它跨过的位线数增长，
所以每 bit 的字线能耗跟页大小无关。

| 项 | 公式（每 bit） | 低 / 中 / 高（pJ） |
| --- | --- | --- |
| 位线预充（bitline precharge） | C_BL × V_BL × V_DD；C_BL = 长度 × 导线电容 + 漏极电容 | 0.24 / 1.01 / 3.25 |
| 感测时的单元电流（cell current） | ½ × I_cell × V_DD × t_sense | 0.01 / 0.09 / 0.63 |
| 字线充到导通电压（wordline to V_pass） | (层数 − 1) × 每 block 串数 × C_cell × V_pass² ÷ 泵效率 | 0.54 / 2.99 / 9.53 |
| 感测放大器和锁存（sense amp, latch） | 每条位线一次 | 0.10 / 0.33 / 0.33 |
| **阵列合计** | | **0.88 / 4.41 / 13.73** |

字线占大头：每次读，所在 block 里除了被读那条，其余几百条字线都要用电荷泵（charge pump）充到 4.5 到
6 V 再放掉。

| 参数 | 低 / 中 / 高 | 出处和状态 |
| --- | --- | --- |
| 位线长度 | 2 / 3 / 4 mm | 占位：按 die 面积和 plane 数估（YMTC 232 层 1 Tb 约 68 mm²、6 plane） |
| 位线导线电容 | 0.1 / 0.15 / 0.2 fF/µm | 低端是 [Ko 等 2026](https://pmc.ncbi.nlm.nih.gov/articles/PMC13109473/) 的建模假设；其余占位 |
| 位线上串的漏极电容 | 0.2 / 0.35 / 0.5 pF | 占位 |
| 位线预充电压 | 0.5 / 0.7 / 1.0 V | [FlashPower（Mohan 等 2013）](https://cseweb.ucsd.edu/~swanson/papers/TransOnCAD2013.pdf)默认摆幅 0.7 V；[Kim 等 JSSC 2021](https://people.ece.umn.edu/groups/VLSIresearch/papers/2021/JSSC21_NAND.pdf) 位线稳在 0.8 V；[Toshiba 专利 US9190156](https://patents.google.com/patent/US9190156B2/en) 预充 1.5 V、源线 1.2 V |
| 预充的电源电压 | 1.2 / 1.8 / 2.5 V | 占位 |
| 导通单元电流、感测时间 | 10 / 50 / 100 nA，1 / 2 / 5 µs | 低端电流是 Ko 等 2026 的假设；其余占位 |
| 每串字线数（层数） | 200 / 300 / 332 | [Kioxia 332 层](https://www.tomshardware.com/pc-components/ssds/kioxia-and-sandisk-sample-worlds-densest-3d-nand-new-332-layer-beats-samsungs-400-layer-nand)（2025）；本设计没定层数 |
| 每个 block 里一条位线上的串数 | 4 / 4 / 6 | 占位 |
| 单元栅电容 | 0.02 / 0.04 / 0.04 fF | Ko 等 2026 的 3 fF/µm² 乘一个环栅单元面积，我的推算 |
| 读导通电压 V_pass | 4.5 / 5 / 6 V | FlashPower 默认 4.5 V；Ko 等 2026 用 4 和 5 V |
| 电荷泵效率 | 0.6 / 0.4 / 0.3 | 占位，没找到公开值 |
| 感测放大器和锁存 | 100 / 325 / 325 fJ | Ko 等 2026 假设 325 fJ |

### 外围，和本设计付哪些

[Frontgrade 数据手册](https://www.frontgrade.com/sites/default/files/documents/datasheet-ut81ndq512g8t.pdf)给了 SLC 模式 1、2、4 plane 的读电流：35、51、66 mA。拟合是固定约 27.5 mA、每
plane 约 9.9 mA（3.3 V，tR 57 µs）。

- 固定部分在 4 plane 时摊到每 bit 约 9.9 pJ。
- 每 plane 部分约 14.2 pJ/bit，阵列模型中间值解释 4.4，剩下约 9.8 pJ 我当作整个 tR 都在耗的偏置电流（bias），
  随 tR 缩短。
- 中间阵列加外围在数据手册的 die 上是 24.1 pJ/bit，跟实测 23.7 对得上（这是拟合出来的，不是独立验证）。

本设计每次读要付：位线、字线（含电荷泵）、感测放大器、页缓冲，还有读的这段时间里 die 的外围。**不付**：把
数据传出 die 的 I/O（乘加在键合 CMOS 上做）、控制器、UFS 链路。乘加计算本身和 ECC 解码没算进去。

| die | plane、页、tR | 外围每 bit | 乐观 / 中间 / 悲观合计 |
| --- | --- | --- | --- |
| QLC 当 pSLC | 6、16 KiB、20 µs | 5.8 pJ | 6.6 / 10.2 / 19.5 pJ |
| 读优化 | 16、4 KiB、5 µs | 1.7 pJ | 2.6 / 6.1 / 15.5 pJ |
| 读优化 | 16、4 KiB、3 µs | 1.0 pJ | 1.9 / 5.4 / 14.8 pJ |

### 哪些旋钮能降到 0.4 到 0.8 pJ/bit

从中间值出发，一个接一个叠上去（阵列部分）：

| 旋钮 | 改成 | 叠完后阵列每 bit |
| --- | --- | --- |
| 位线分段（bitline segmentation） | 位线 3 mm 降到 1 mm | 4.04 pJ |
| 每条位线挂的串少 | 漏极电容 0.35 降到 0.1 pF | 3.72 pJ |
| 位线摆幅小（bitline swing） | 0.7 V 降到 0.3 V | 3.54 pJ |
| 低压电源 | 键合 CMOS 直接供 1.0 V（原 1.8 V） | 3.44 pJ |
| 每串层数少（layers per string） | 300 降到 128 | 1.72 pJ |
| 导通电压低（pass voltage） | pSLC 只要高过一个编程态，5 V 降到 3.5 V | 1.07 pJ |
| 电荷泵效率 | 0.4 提到 0.5 | 0.95 pJ |
| 字线保持（hold pass voltage） | 同一 block 连读 4 页只充一次字线 | 0.57 pJ |
| 感测放大器 | 325 降到 100 fJ | 0.35 pJ |

外围再按 1.0 V 供电缩小（乘 1/3.3），读优化 3 µs die 合计约 0.66 pJ/bit。管用的主要是字线那几项：层数、
导通电压、连读同一 block。位线那几项加起来只省约 1 pJ。每一项都是设计选择，没有对应的器件。

### 这次也没找到的

- 能引用的“阵列感测 1 到 10 pJ/bit”出处：搜了 FlashPower、Ko 等 2026、Jang 等（arXiv 2511.12860）、NITRO
  （arXiv 2608.11920）、Tanzawa 2018，都只给公式或相对比例，不给每 bit 的阵列能耗。Tanzawa 2018 举例说标准页读里
  字线和选择栅升压约占 30%（示例，不是实测）。
- 3D NAND 位线电容、字线电容、读电压泵效率的公开实测值：论文和专利都只给公式或相对值。

## 2026-12-23（重算）：手机用 1T 标准 K2，从头重新核对每个输入

> 这一节的闪存读能耗（10 / 24 / 50 pJ/bit）和由它算出的 ms/token 已被上一节取代；字节推导、功耗、DRAM 和封装的出处仍然有效。

用户决定手机用标准 K2，不用缩小版（“那就用标准版本，不要缩小版”），所以下文 K2-phone 的
结果只作对照。随后用户要先算手机放不放得下、功耗够不够（“那就先算这个”），看完第一版后又要
求“重算一遍，从头开始”：每个输入都重新找出处，不沿用第一版的结果。代码在
`hbf_sim/phone_package.py`，命令是 `python -m hbf_sim phone-package`，完整结果在
`results/phone_package.md`。

**结论：在手机的封装和功耗限制下，K2 乐观约 170 ms/token（约 6 token/s），中间估计约
0.56 s/token（约 1.8 token/s），悲观约 1.7 s/token（约 0.6 token/s）。20 ms 差了一个数量级
以上。** 卡住的主要是功耗（power）：

1. **功耗。** 每个 token 要从闪存阵列感测（sense）约 9 到 18 GB（下一小节逐项推出）。按
   找到的最低读能耗（read energy）10 pJ/bit，K2 到 20 ms 时闪存加 DRAM 要约 50 到 70 W，
   手机整机持续功耗（sustained power）只有约 2 到 7 W。要在 6 W 下到 20 ms，闪存读能耗要
   降到约 0.4 到 0.8 pJ/bit，比找到的最低值低 12 到 25 倍，而且 DRAM 流量要很小（P2）。
2. **封装（package）。** 手机只有一个存储封装，公开过的最多 16 颗 die。K2 要 17 颗读优化
   die，放不下，只能用 16 颗 2 Tb QLC 当 pSLC（1.1 TB），光看 die 约 165 ms/token。即使放
   32 颗 die、光看 die 能到 29 ms，功耗也把它压回约 170 ms。

| 情形 | 封装 die 上限 | 闪存读能耗 | 持续功耗（全给内存） | K2 最快 | 那一行的组合 |
| --- | --- | --- | --- | --- | --- |
| 乐观 | 16 | 10 pJ/bit | 6 W | 166 ms（约 6 token/s） | 16 颗 QLC 当 pSLC，P1，投机（草稿免费），Zipf + 8 GB 缓存；功耗约 6 W，刚好到顶 |
| 乐观，32 颗 die | 32 | 10 pJ/bit | 6 W | 167 ms | 同上，32 颗 QLC；光看 die 96 ms，被功耗压住 |
| 中间 | 16 | 24 pJ/bit | 3.5 W | 559 ms（约 1.8 token/s） | 16 颗 QLC，P1，不用投机，Zipf + 8 GB 缓存（感测最少，8.5 GB） |
| 悲观 | 16 | 50 pJ/bit | 2.2 W | 1.7 s（约 0.6 token/s）；最差的组合 3.3 s | 同中间那行 |
| 只看 die，不管功耗 | 32 | — | — | 29 ms | 32 颗读优化 die（tR 3 µs），P2，全乐观；这时闪存加 DRAM 约 1.1 J/token |

跟第一版比：乐观端没变（约 170 ms）；悲观端从 3.8 s 变成 1.7 到 3.3 s，因为 2010 年的
102.4 pJ/bit 换成了数据手册算出的 50 pJ/bit，3 W 的占位换成了 2.2 W 的测量下限；新加了一个
中间估计。

### 每个 token 感测多少字节（逐项推）

只按 K2 的形状算，不加任何手段。权重格式 INT4，每 32 个权重一个 16 bit 缩放，合 4.5 bit。

| 项 | 怎么算 | 每 token |
| --- | --- | --- |
| 一个专家（expert） | 3 × 7168 × 2048 参数 × 4.5 bit | 24.77 MB |
| 路由专家（routed） | 60 个 MoE 层 × top-8 × 24.77 MB | 11.89 GB |
| 共享专家（shared） | 60 层 × 1 × 24.77 MB | 1.49 GB |
| **P1 闪存感测** | 路由 + 共享 | **13.38 GB** |
| 注意力（attention，MLA） | 61 层 × 1.011 亿参数 × 4.5 bit | 3.47 GB |
| 第 0 层稠密 FFN | 3 × 7168 × 18432 × 4.5 bit | 0.22 GB |
| LM head | 163840 × 7168 × 4.5 bit | 0.66 GB |
| **P2 闪存感测** | P1 + 上面三项放进闪存 | **17.73 GB** |
| KV cache（上下文 8192） | 61 层 × 1152 B × 8192 | 0.58 GB（在 DRAM） |
| DRAM 每 token 读 | P1：INT4 的注意力、FFN、LM head 加 KV；P2：只有 KV | P1 4.93 GB，P2 0.58 GB |
| DRAM 要放下 | P1 权重加 KV；再加 8 GB 专家缓存 | 4.93 GB；12.93 GB（手机 16 GB，放得下） |

所以第一版说的“9 到 18 GB”是这样来的：

- 上端约 18 GB 是 P2 不加手段（模拟器给 18.0 GB，比上表多 0.3 GB，因为每个 plane 按整页
  读，最后一页读不满也要感测整页）。
- 投机解码（speculative decoding，m = 4，α = 0.8）不减少每 token 的感测：一次过 5 个位置，
  专家并集约 39 个，平均只确认约 3.36 个 token，所以 P1 反而升到约 16.4 GB。
- 下端约 8.5 GB 是 Zipf 路由加 8 GB 缓存：热门专家留在 DRAM，感测降到 8.5 到 12.9 GB，
  代价是 DRAM 每 token 多读 4 到 10 GB。

### 用到的数和出处

| 数 | 值 | 出处和说明 |
| --- | --- | --- |
| 闪存读能耗（低） | 10 pJ/bit | Kioxia ISSCC 2025 的 1 Tb TLC（读能耗降 29%），经 [imec 综述](https://imec-publications.be/server/api/core/bitstreams/c6fc0f40-0432-486b-bbdc-fb85f4e470e8/content)转引约 10 pJ/bit。原文付费，[Kioxia 官网](https://www.kioxia.com/en-jp/rd/technology/topics/topics-83.html)只给相对值。**二手** |
| 闪存读能耗（中） | 24 pJ/bit | [Frontgrade UT81NDQ512G8T 数据手册](https://www.frontgrade.com/sites/default/files/documents/datasheet-ut81ndq512g8t.pdf)（2022，4 Tb TLC，标注 B17A die）：SLC 模式 4 plane 读电流（ICC1）典型 66 mA × 3.3 V × tR 57 µs ÷ 64 KiB。我算的；只含阵列和 VCC，不含 I/O |
| 闪存读能耗（高） | 50 pJ/bit | 同一份手册，单 plane：35 mA × 3.3 V × 57 µs ÷ 16 KiB。TLC 4 plane 约 31 pJ/bit |
| 封装级对照 | 约 52 pJ/bit | [Samsung UFS 4.0](https://www.cnx-software.com/2022/05/04/samsung-ufs-4-0-storage-4200-mb-s-read-speeds-1tb-capacity/)：每 mA 6.0 MB/s，4200 MB/s 约 700 mA；按 2.5 V 估（我的假设）。含控制器和 I/O，所以比阵列高 |
| DRAM 能耗 | 4 pJ/bit | [Micron LPCAMM2（LPDDR5X）技术简介](https://smtnet.com/library/files/upload/lpddr5x-camm2-technical-brief.pdf)，模组级 |
| 持续功耗（高） | 6 W | [Notebookcheck（2025）](https://www.notebookcheck.net/Apple-iPhone-16-Pro-Max-outshines-Galaxy-S25-Ultra-in-gaming-efficiency-and-thermals-with-Wuthering-Waves-and-Genshin-Impact.957565.0.html) 转 Dame Tech 实测：iPhone 16 Pro Max、Galaxy S25 Ultra 玩游戏整机 5.4 到 7.2 W，表面 41 到 43 °C，没写测了多久 |
| 持续功耗（中、低） | 3.5 W、2.2 W | [Electronics Cooling（2015）](https://www.electronics-cooling.com/2015/11/a-figure-of-merit-for-smart-phone-thermal-management/)，Chiriac 等（Qualcomm、Stanford）：表面温度上限 45 °C 时，普通手机能持续 2.2 W，加大均热板 3.5 W，理想均热 3.8 W。仿真加实机测量，年代较早 |
| 封装 die 数 | 16（宽松 32） | [Samsung 1TB eUFS（2019）](https://news.samsung.com/global/samsung-breaks-terabyte-threshold-for-smartphone-storage-with-industrys-first-1tb-embedded-universal-flash-storage)：16 层 512 Gb；[Kioxia 32 颗 die 封装（2025）](https://www.kioxia.com/en-jp/business/topics/32die-assembly-technology-202509.html)：用在 SSD |
| 封装尺寸 | 9.0 × 13.0 × 0.85 mm | [Kioxia UFS 4.1 1TB](https://www.kioxia.com/en-jp/business/memory/mlc-nand/ufs4.html)；die 数没公开 |
| 手机最大存储 | 2 TB | [iPhone 17 Pro Max（2025）](https://www.macrumors.com/2025/09/09/iphone-17-lineup-starts-256gb-storage/) |
| DRAM 带宽 | 84.8 GB/s（原占位 75） | [Snapdragon 8 Elite Gen 5 产品简介](https://www.qualcomm.com/content/dam/qcomm-martech/dm-assets/documents/Snapdragon-8-Elite-Gen-5-product-brief.pdf)：LPDDR5X 最高 5300 MHz，即 10.6 Gb/s；乘 64 bit 总线（我的假设）。iPhone 更低 |
| DRAM 容量 | 16 GB（最高 24 GB） | 同一份简介：最高 24 GB；SK hynix 24 GB LPDDR5X 2023 年已量产 |
| 闪存到 SoC 的向量 I/O | 4.64 GB/s（原占位 8） | [Kioxia UFS 4.1](https://www.kioxia.com/en-jp/business/memory/mlc-nand/ufs4.html) 最大速率 4640 MB/s；UFS 5.0 规格 10.8 GB/s，未上市 |

- 数据手册的 tR 是 57 µs，比本设计的 pSLC（QLC 20 µs、读优化 5 或 3 µs）慢。如果读电流差不多，
  tR 短一倍能耗就少一半，所以读优化 die 的能耗可能更低，但没有数据，没有算进去。
- 持续功耗全给闪存和 DRAM，主芯片、显示屏和键合 CMOS 里的乘加（MAC）计算都没算，所以三端都
  偏乐观。
- 2010 年 FlashPower 的 102.4 pJ/bit 和转述 Reddit 的 6 W 已经不用了。

### 查过但没找到的

- **Kioxia ISSCC 2025 原文的读能耗绝对值**：IEEE Xplore 要付费，ResearchGate 没有全文，Kioxia
  官网只给 29% 的相对值。
- **200 层以上 die 的读电流**：Micron、Samsung、SK hynix、Kioxia 都不公开数据手册。能公开下载的
  最新一份是上面 Frontgrade 那份，B17A 推测是 Micron 64 层。
- **手机持续功耗的近期正式测量**：没找到近两年的论文；评测只给游戏时的整机功耗，不写测了多久。
  TechPowerUp、ComputerBase、AnandTech 的相关页面抓不下来。
- **UFS 4.1 封装里有几颗 die**：Kioxia、Samsung、SK hynix 的产品页都不写。
- **手机里比 UFS 更快的闪存到 SoC 链路**：没有在售产品。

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

- INT4（每 32 个权重一个 16 bit 缩放，合 4.5 bit）的 K2 专家权重约 572 GB。SLC 每个存储单元存 1 bit，QLC 存 4 bit，所以同一块硅片当
  SLC 用，容量只有当 QLC 用的四分之一。
- 光是放下 K2 就要 17 个读优化 die（0.58 TB SLC），或者 9 个 2 Tb 的 QLC die 当 pSLC 用。
- 到 20 ms 要 62 到 74 个读优化 die（2.1 到 2.5 TB SLC）。按 SLC 和 QLC 一比四算，这相当于
  8 到 10 TB QLC 的硅片（这是我的粗估，没算 die 面积差别）。现在高端手机的存储是 1 到 2 TB。
- 手机的存储封装最多叠 16 个 die（2026-12-23 查到出处，见上文）。K2 的所有组合都远超这个，
  K2-phone 能到 20 ms 的 50 个组合里，有 15 个在 16 个以内。
- 功耗 2026-12-23 补算并重算了（见上文），比 die 数更紧。面积和成本仍只粗估。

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
- **手机参数**：DRAM 75 GB/s、16 GB，向量 I/O 8 GB/s，主芯片 40 TOPS，都是占位。2026-12-23 重算时，`phone-package` 里 DRAM 带宽换成 84.8 GB/s、向量 I/O 换成 4.64 GB/s（有出处，见上文）；其余结果仍用占位。
- **封装**：2026-12-23 换成有出处的 16 颗（见上文）。
- **能耗和功耗**：2026-12-23 重算后，闪存读能耗 10 / 24 / 50 pJ/bit（低端是二手引用，中高端由2022 年数据手册的读电流算出），持续功耗 6 / 3.5 / 2.2 W（游戏实测和 2015 年热设计研究）。

## 可以接着决定的

- ~~要不要把 K2-phone 当作手机的主要模型来评判~~：2026-12-23 用户定了用标准 K2。
- 闪存感测能耗按哪个数定。它决定功耗下限，是手机上 K2 最快能到多少的关键。
- 读优化 die 的读延迟和容量按哪个真实器件定。
- 用 K2 的真实路由记录测局部性，替换 Zipf 假设，这决定专家缓存和投机解码值多少。
