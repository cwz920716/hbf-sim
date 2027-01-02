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
