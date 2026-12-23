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
READ_LIMIT = {"opt": 4.8e6, "mid": 1.0e6, "pess": 1.0e5, "worst": 1.0e4}

# Program plus erase energy per bit refreshed, pJ (Grupp et al. MICRO 2009, planar SLC chips,
# whole chip: program 0.41-1.01 nJ/bit, erase 0.011-0.093 nJ/bit).
PE_PJ_PER_BIT = {"opt": 435.0, "mid": 700.0, "pess": 1060.0}

# pSLC program/erase cycles a block survives.
PSLC_PE_CYCLES = {"opt": 1.0e5, "mid": 3.0e4, "pess": 2.0e4}

T_PROG_US = 200.0  # pSLC page program time, placeholder

LIMIT_SOURCES = [
    ("SLC 刷新前读次数，约 100 万", "Micron（Cooke 2007，经验值；MLC 约 10 万）",
     "https://cushychicken.github.io/assets/cooke_inconvenient_truths.pdf"),
    ("读干扰开始出错：约 25 万到 480 万次", "Grupp 等 MICRO 2009，平面 SLC 和 MLC 芯片实测",
     "https://cmrr-star.ucsd.edu/static/pubs/flash_characterization.pdf"),
    ("SLC 刷新阈值：新片 10 万次，寿命末期 1 万次", "Swissbit 可靠性资料",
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
