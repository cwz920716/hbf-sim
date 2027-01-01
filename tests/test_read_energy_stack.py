from hbf_sim.read_energy_stack import STEPS, report, rows
from hbf_sim.state_read import JOINTS, LEVERS, evaluate, run_read


def test_stack_starts_at_best_case_and_only_falls():
    rs = rows()
    s = run_read("fav", "coact_dp", 6)
    j = next(x for x in JOINTS if x.key == "none")
    best = evaluate(s, j, next(lv for lv in LEVERS if lv.key == "pre12_bl05_per25"))
    assert abs(rs[0]["E_mid_mJ"] - best["E_mid_mJ"]) < 1e-6
    for a, b in zip(rs, rs[1:]):
        assert b["E_mid_mJ"] < a["E_mid_mJ"]
    parts = ("bitline", "sense_amp", "cell_current", "wordline", "periphery", "dram", "mac")
    for r in rs:
        assert abs(sum(r[f"{p}_mJ"] for p in parts) - r["E_mid_mJ"]) < 0.5


def test_sources_marked_and_reported():
    assert STEPS[0].sourced and not STEPS[-1].sourced
    md = report(rows())
    assert "有出处" in md and "推测" in md and "乘加" in md
