from hbf_sim.read_energy_stack import rows as stack_rows
from hbf_sim.route_20ms import FIGNA_X, report, rows


def test_route_starts_at_stack_base_and_only_falls():
    rs = rows()
    assert abs(rs[0]["E_mid_mJ"] - stack_rows()[0]["E_mid_mJ"]) < 1e-6
    for a, b in zip(rs, rs[1:]):
        assert b["E_mid_mJ"] < a["E_mid_mJ"]
    figna = next(r for r in rs if r["key"] == "figna")
    m3 = next(r for r in rs if r["key"] == "m3")
    assert figna["E_mac_mid_mJ"] < m3["E_mac_mid_mJ"]
    assert 0 < FIGNA_X < 1


def test_report_marks_kinds():
    md = report(rows())
    for k in ("有出处", "推测", "设置", "工作负载"):
        assert k in md


def test_integer_datapaths():
    from hbf_sim.compute_energy import int_mac_pj
    from hbf_sim.route_20ms import datapath_rows
    ch, g32 = int_mac_pj("w4a8", None), int_mac_pj("w4a8", 32)
    assert all(g32[e] > ch[e] for e in ch)
    assert int_mac_pj("w4a4", None)["mid"] < ch["mid"]
    ds = {d["dp"]: d for d in datapath_rows()}
    assert ds["w4a8_ch"]["E_mid_mJ_0"] < ds["fp"]["E_mid_mJ_0"]
    assert ds["w4a8_ch_n5"]["E_mid_mJ_2"] < ds["w4a8_ch"]["E_mid_mJ_2"]
    assert ds["w4a4_ch"]["activation"] == "INT4"


def test_entropy_and_acceptance():
    from hbf_sim.route_20ms import acceptance_rows
    rs = {r["key"]: r for r in rows()}
    assert rs["entropy"]["E_mid_mJ"] < rs["figna"]["E_mid_mJ"]
    acc = {(a["alpha"], a["m"]): a for a in acceptance_rows()}
    assert abs(acc[(0.8, 3)]["E_mid_mJ"] - rs["ctx4k"]["E_mid_mJ"]) < 1e-6
    assert acc[(0.9, 3)]["E_mid_mJ"] < acc[(0.8, 3)]["E_mid_mJ"] < acc[(0.7, 3)]["E_mid_mJ"]
