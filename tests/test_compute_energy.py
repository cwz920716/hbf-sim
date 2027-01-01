from hbf_sim.compute_energy import MAC_PJ, energy_J
from hbf_sim.state_read import JOINTS, LEVERS, evaluate, run_read


def test_mac_energy_counted_in_decode():
    s = run_read("fav", "coact_dp", 6)
    assert s["macs_routed"] > 0 and s["macs_other"] > 0 and s["main_ops"] > 0
    j = next(x for x in JOINTS if x.key == "none")
    r = evaluate(s, j, LEVERS[0])
    for end in MAC_PJ:
        e = energy_J(s["macs_routed"] + s["macs_other"], s["main_ops"], end) * 1e3
        assert abs(r[f"E_mac_{end}_mJ"] - e) < 1e-9
        assert r[f"E_{end}_mJ"] > r[f"E_mac_{end}_mJ"] > 0
    assert MAC_PJ["opt"] < MAC_PJ["mid"] < MAC_PJ["pess"]
