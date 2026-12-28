"""Exploratory: what read disturb costs once its refresh is paid for.

Asked for on 2026-12-23 ("查读干扰上限"). Every read of a page stresses the other cells of its
block at the pass voltage; after enough reads the block's data has to be rewritten elsewhere and
the block erased (a refresh, or read reclaim). This module turns a block's read-count limit into
what the refresh costs: energy per bit sensed, the share of plane time spent programming, and the
block's wear.

**Energy.** Each page read uses up ``1 / limit`` of its block's budget, and a refresh programs
the block's ``pages_per_block`` pages and erases it once. So the refresh adds, per bit sensed,
``pages_per_block x e_program_erase / limit``. The reads that copy the block out are a further
``pages_per_block / limit`` of a read, which is negligible and left out.

**Rate.** If hot and cold data are mixed so that every block sees the average read rate, a block
is read ``pages_per_block x (bytes sensed per second / bytes stored)`` times a second. A block
holding only weights read on every pass (shared expert, attention) is read ``pages_per_block``
times per pass instead, which is far faster; the layout has to mix them.

None of this is calibrated: the read-count limits and program energies are the only public
figures found, most of them for planar SLC, and they span two orders of magnitude.
"""

from __future__ import annotations

# Reads per block before a refresh, by end. Sources in LIMIT_SOURCES.
# The end-of-life value (1e4, Swissbit) was dropped on 2026-12-27: the user, "不用考虑寿命末期，
# 手机用不到". A phone rewrites its pSLC at most once a night (``night_refresh``), so over
# ``PHONE_YEARS`` it uses a few percent of the cycles below (``phone_wear``) and stays near fresh.
READ_LIMIT = {"opt": 4.8e6, "mid": 1.0e6, "pess": 1.0e5}

# Program plus erase energy per bit refreshed, pJ (Grupp et al. MICRO 2009, planar SLC chips,
# whole chip: program 0.41-1.01 nJ/bit, erase 0.011-0.093 nJ/bit).
PE_PJ_PER_BIT = {"opt": 435.0, "mid": 700.0, "pess": 1060.0}

# pSLC program/erase cycles a block survives.
PSLC_PE_CYCLES = {"opt": 1.0e5, "mid": 3.0e4, "pess": 2.0e4}

T_PROG_US = 200.0  # pSLC page program time, placeholder

PHONE_YEARS = 5.0  # years a phone is used (placeholder)


def phone_wear(rewrites_per_day: float, pe_cycles: float, years: float = PHONE_YEARS) -> dict:
    """Program/erase cycles a block uses over a phone's life, and that as a share of its
    endurance: how worn the flash ever gets, which is what sets its read-disturb limit and
    raw bit error rate (not the end-of-life values)."""
    cycles = rewrites_per_day * 365.0 * years
    return {"cycles": cycles, "share": cycles / pe_cycles}

LIMIT_SOURCES = [
    ("SLC 刷新前读次数，约 100 万", "Micron（Cooke 2007，经验值；MLC 约 10 万）",
     "https://cushychicken.github.io/assets/cooke_inconvenient_truths.pdf"),
    ("读干扰开始出错：约 25 万到 480 万次", "Grupp 等 MICRO 2009，平面 SLC 和 MLC 芯片实测",
     "https://cmrr-star.ucsd.edu/static/pubs/flash_characterization.pdf"),
    ("SLC 刷新阈值：新片 10 万次（寿命末期 1 万次，手机用不到，不再算）", "Swissbit 可靠性资料",
     "https://sc-c.digikeyassets.com/-/media/Images/Product%20Highlights/S/Swissbit/Memory%20Storage%20Solutions/pdf/swissbit-reliability-data-integrity.pdf"),
    ("SLC HBF 刷新间隔 10 万到 100 万次；自己模拟首次触发中位 421 万次", "HBFresh（Zhu 等 2026，arXiv 2611.36929）",
     "https://arxiv.org/abs/2611.36929"),
    ("3D NAND 的读干扰比 2Y nm 平面弱 96.7%（30 到 40 层 3D 电荷俘获 MLC）", "Luo 等 SIGMETRICS 2018",
     "https://www.pdl.cmu.edu/PDL-FTP/NVM/18sigmetrics_3dflash.pdf"),
    ("低温（-25 °C 以下）读干扰明显更重，70 °C 时部分恢复（64 层 3D 电荷俘获 TLC）", "Chen 等 Micromachines 2021",
     "https://pmc.ncbi.nlm.nih.gov/articles/PMC8538043/"),
    ("导通电压降 2%，读 10 万次时原始误码率可降一半；最多安全降 4%（2Y nm 平面 MLC）", "Cai 等 DSN 2015",
     "https://arxiv.org/abs/1805.03283"),
    ("TLC 低于 4 万次；误码率随写擦次数和读次数一起上升", "Li 等 ACM TODAES 2020（转引）",
     "https://bgerofi.github.io/papers/jli-DAES20.pdf"),
    ("SLC 写 0.41 到 1.01 nJ/bit，擦 0.011 到 0.093 nJ/bit", "Grupp 等 MICRO 2009",
     "https://cmrr-star.ucsd.edu/static/pubs/flash_characterization.pdf"),
    ("3D TLC 当 pSLC：80 GB 盘写入寿命 1550 到 2900 TB，约 2 万到 3.6 万次整盘写", "Swissbit N-26m2 数据手册（BiCS）",
     "https://www.farnell.com/datasheets/3398807.pdf"),
    ("SLC 写擦寿命 10 万次", "HBFresh 转引 Micron 2016；Cooke 2007 写“低于 10 万”", "https://arxiv.org/abs/2611.36929"),
]


def pages_per_block(n_wl: int, sub_blocks: int) -> int:
    """pSLC pages in one block of one plane: one page per wordline per sub-block."""
    return n_wl * sub_blocks


def refresh_pj_per_bit(pages: int, limit: float, e_pe_pj: float) -> float:
    return pages * e_pe_pj / limit


def block_reads_per_s(pages: int, sensed_Bps: float, stored_bytes: float) -> float:
    """A block's reads per second when every block sees the average rate."""
    return pages * sensed_Bps / stored_bytes


def refresh_summary(pages: int, sensed_Bps: float, stored_bytes: float, tR_us: float,
                    end: str) -> dict:
    rate = block_reads_per_s(pages, sensed_Bps, stored_bytes)
    lim = READ_LIMIT[end]
    per_hour = rate * 3600.0 / lim
    return {
        "block_reads_per_s": rate,
        "refresh_interval_s": lim / rate,
        "refresh_pj_per_bit": refresh_pj_per_bit(pages, lim, PE_PJ_PER_BIT.get(end, PE_PJ_PER_BIT["pess"])),
        # programs per read x program time / read time: share of a plane's time spent rewriting
        "program_time_share": pages / lim * T_PROG_US / tR_us,
        "refreshes_per_hour": per_hour,
        "hours_of_generation_to_wear_out": PSLC_PE_CYCLES.get(end, PSLC_PE_CYCLES["pess"]) / per_hour,
    }


# ---------------------------------------------------------------------------------------------
# No writes while generating (asked for on 2026-12-24: "但我们不写" / "让线程算一下").
#
# The weights are written once; generation only reads. Three things then cut what read disturb
# costs: (1) moving the read reference voltage up as the erased cells drift (read retry), which
# pushes back the read count at which a block must be rewritten; (2) the error correction already
# in speculate-and-patch, plus the model's own tolerance of a few flipped bits, which lets more
# errors stand before a rewrite; (3) rewriting only while the phone charges, so generation never
# programs. All three gains are placeholders: no measurement for 3D pSLC was found.
# ---------------------------------------------------------------------------------------------

# (1) Read retry. HBFresh's model shifts the erased state up 0.065 V per 1e6 reads and triggers a
# refresh at 4.21e6 reads (median), a shift of about 0.27 V. If the read reference can move up
# by a further ``headroom`` before it eats the programmed state's margin, and the shift stays
# linear in reads, the limit grows by 1 + headroom / 0.27 V. The headrooms are placeholders.
SHIFT_V_PER_READ = 0.065e-6
SHIFT_AT_TRIGGER_V = SHIFT_V_PER_READ * 4.21e6
VREF_HEADROOM_V = {"opt": 1.0, "mid": 0.5, "pess": 0.15}

# (2) Error correction plus model tolerance: how much more raw bit error rate can stand than at
# the refresh trigger. Raw bit error rate rises about linearly with reads (Cai et al. DSN 2015),
# so the limit grows by the same factor. Placeholders, for the bit-flip injection study to set.
TOLERANCE_GAIN = {"opt": 4.0, "mid": 2.0, "pess": 1.0}

# (3) Rewriting while charging.
NIGHT_HOURS = 6.0  # placeholder: a night on the charger
NIGHT_POWER_W = 2.0  # placeholder: power the flash may draw while the phone charges
USE_HOURS_PER_DAY = (1.0, 2.0, 4.0)  # hours of generation a day; scenarios, not data


def read_retry_gain(end: str) -> float:
    return 1.0 + VREF_HEADROOM_V[end] / SHIFT_AT_TRIGGER_V


MEASURES = {
    "none": lambda end: 1.0,
    "retry": read_retry_gain,
    "retry_tol": lambda end: read_retry_gain(end) * TOLERANCE_GAIN[end],
}
MEASURE_LABEL = {"none": "不做", "retry": "调读电压", "retry_tol": "调读电压 + 容错"}


def program_GBps(dies: int, planes_per_die: int, page_bytes: int, t_prog_us: float = T_PROG_US) -> float:
    return dies * planes_per_die * page_bytes / (t_prog_us * 1e-6) / 1e9


def night_refresh(limit: float, block_reads_per_s: float, use_hours: float, stored_bytes: float,
                  prog_GBps: float, e_pe_pj: float, pe_cycles: float) -> dict:
    """Rewrite blocks only while charging. Each night, rewrite the blocks that tomorrow's reads
    would push past ``limit``; in steady state each block is rewritten every ``days`` days.
    ``days`` < 1 means a day's reads exceed the limit, so some rewriting has to happen while
    generating as well."""
    daily = block_reads_per_s * use_hours * 3600.0
    days = limit / daily
    out = {"daily_reads": daily, "days_between": days, "night_ok": days >= 1.0}
    whole_days = max(1.0, float(int(days))) if days >= 1.0 else 1.0
    nightly_bytes = stored_bytes / whole_days if days >= 1.0 else stored_bytes
    energy_J = nightly_bytes * 8.0 * e_pe_pj * 1e-12
    t_power = energy_J / NIGHT_POWER_W
    t_bw = nightly_bytes / (prog_GBps * 1e9)
    out.update({
        "night_bytes": nightly_bytes,
        "night_energy_Wh": energy_J / 3600.0,
        "night_minutes": max(t_power, t_bw) / 60.0,
        # rewrites per block per day: one every ``whole_days`` nights, or ``1 / days`` if a night
        # is not enough
        "rewrites_per_day": 1.0 / whole_days if days >= 1.0 else 1.0 / days,
    })
    out["years"] = pe_cycles / out["rewrites_per_day"] / 365.0
    out["night_fits"] = out["night_minutes"] <= NIGHT_HOURS * 60.0
    return out


NO_WRITE_SOURCES = [
    ("读干扰让擦除态往上漂，每 100 万次读约 0.065 V；首次触发刷新中位 421 万次", "HBFresh（Zhu 等 2026）的模型参数",
     "https://arxiv.org/abs/2611.36929"),
    ("原始误码率随读次数大致线性上升，越磨损斜率越大（15K 次写擦约是 2K 次的 19 倍）", "Cai 等 DSN 2015（2Y nm 平面 MLC）",
     "https://arxiv.org/abs/1805.03283"),
    ("读干扰恢复（RDR）：利用单元漂移快慢不同，读 100 万次时误码率降 36%", "Cai 等 DSN 2015",
     "https://arxiv.org/abs/1805.03283"),
    ("随机比特翻转 BER 3e-4：Qwen2.5-7B（BF16）约 3% 的试验困惑度崩掉，OPT-125M 约 5%", "Liu 和 Chen，Rotated Robustness（预印本）",
     "https://arxiv.org/abs/2603.16382"),
]


def night_table(rows: list[dict]) -> str:
    """Markdown report for the 32-die phone cases: each limit end x measure x hours a day."""
    from .phone_package import POWER_W, power_floor_s

    lines = ["# 推理时不写：刷新留到充电时（探索性，未校准）", "",
             "由 `python -m hbf_sim read-disturb` 从 `results/phone_package.csv` 生成。",
             "每档上限乘以两项占位的放大倍数（调读参考电压、纠错加模型容错），再看一天的读能不能等到夜里充电时再刷新。",
             f"占位：夜里 {NIGHT_HOURS:.0f} 小时、闪存可用 {NIGHT_POWER_W:.0f} W、写一页 {T_PROG_US:.0f} µs、"
             f"写擦寿命 {PSLC_PE_CYCLES['pess']:.0f} 次（保守端）、写加擦能耗按各档、手机用 {PHONE_YEARS:.0f} 年。",
             "不再算寿命末期那档（1 万次）：手机实际磨损见最后一列，是用 "
             f"{PHONE_YEARS:.0f} 年的写擦次数和它占写擦寿命的比例。", ""]
    lines += ["| 每 token | 刷新前读次数 | 做什么 | 有效上限 | 每天用 | 一天每块读 | 几天刷一次 | "
              f"每 token（ms） | 夜里刷新（分钟 / Wh） | 寿命（年） | 用 {PHONE_YEARS:.0f} 年的写擦（次 / 占寿命） |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        stored = float(r["stored_GB"]) * 1e9
        prog = float(r["prog_GBps"])
        sensed = float(r["sensed_GB"]) * 1e9
        dram = float(r["dram_GB"]) * 1e9
        pages = int(r["pages"])
        for tier, lim in READ_LIMIT.items():
            e_pe = PE_PJ_PER_BIT.get(tier, PE_PJ_PER_BIT["pess"])
            for m, gain in MEASURES.items():
                lim_eff = lim * gain(r["gain_end"])
                for h in USE_HOURS_PER_DAY:
                    rate = block_reads_per_s(pages, sensed / float(r["T_s"]), stored)
                    n = night_refresh(lim_eff, rate, h, stored, prog, e_pe, PSLC_PE_CYCLES["pess"])
                    w = phone_wear(n["rewrites_per_day"], PSLC_PE_CYCLES["pess"])
                    if n["night_ok"]:
                        t_ms = float(r["T_s"]) * 1e3
                        every = f"{n['days_between']:.0f}" if n["days_between"] < 100 else f"{n['days_between']:.0e}"
                    else:
                        # a day's reads exceed the limit: the night resets every block, and the
                        # reads past the limit each day are refreshed while generating, as in PR #11
                        late = 1.0 - n["days_between"]
                        share = late * pages / lim_eff * T_PROG_US / float(r["tR_us"])
                        fpj = float(r["flash_pj"]) + late * refresh_pj_per_bit(pages, lim_eff, e_pe)
                        T = max(float(r["T_sim_s"]) * (1 + share),
                                power_floor_s(sensed, dram, fpj, POWER_W[r["power"]]))
                        t_ms = T * 1e3
                        every = "白天也要刷"
                    lines.append(
                        f"| {r['label']} | {lim:.2g} | {MEASURE_LABEL[m]} | {lim_eff:.1e} | {h:.0f} h | "
                        f"{n['daily_reads']:.1e} | {every} | {t_ms:.0f} | "
                        f"{n['night_minutes']:.0f} / {n['night_energy_Wh']:.2f} | {n['years']:.0f} | "
                        f"{w['cycles']:.0f} / {w['share']:.0%} |")
    return "\n".join(lines) + "\n"


def phone_rows(csv_path: str) -> list[dict]:
    """The fastest 32-die case of the middle (3 us die) and optimistic (2 us die) wordline ends,
    from the phone CSV."""
    import csv

    from .flash_energy import array_params
    from .phone_package import ENDS

    rows = list(csv.DictReader(open(csv_path)))
    dies = 32 if any(r["n_dies"] == "32" for r in rows) else max(int(r["n_dies"]) for r in rows)
    rows = [r for r in rows if int(r["n_dies"]) == dies]
    out = []
    # each end on its own die: the middle on the 3 us die, the optimistic on the 2 us one
    for end, label, die_key in (("mid_wl", "中间", "ro3"), ("opt_wl", "乐观", "ro2")):
        pick = [r for r in rows if r["die"] == die_key] or rows
        b = min(pick, key=lambda r: float(r[f"T_{end}_s"]))
        fk, pk = ENDS[end]
        p = array_params(fk, float(b["hold_pages"]))
        die = {"ro2": (16, 4096, 2.0), "ro3": (16, 4096, 3.0), "ro5": (16, 4096, 5.0),
               "qlc": (6, 16384, 20.0)}[b["die"]]
        stored = 572.2472448e9 + (4.353306624e9 if b["p2"] == "True" else 0.0)
        out.append({
            "label": f"{label} {dies} 颗 {float(b[f'T_{end}_s']) * 1e3:.0f} ms", "gain_end": end[:-3],
            "T_s": b[f"T_{end}_s"], "T_sim_s": b["T_sim_s"], "sensed_GB": b["sensed_GB"],
            "dram_GB": b["dram_GB"], "flash_pj": b[f"flash_pj_{end}"], "power": pk,
            "pages": pages_per_block(p.n_wl, p.sub_blocks), "stored_GB": stored / 1e9,
            "prog_GBps": program_GBps(dies, die[0], die[1]), "tR_us": die[2]})
    return out
