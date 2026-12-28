from hbf_sim.ecc_phone import EccCase, cases, holds


def test_cases_cover_each_part():
    parts = {c.part for c in cases()}
    assert parts == {"rber", "t_dec", "code"}
    assert sum(c.variant == "none" for c in cases()) == 1


def test_holds_needs_time_and_few_uncorrectables():
    assert holds({"T_sim_s": 0.030, "unc_per_token": 0.0}, 0.029)
    assert not holds({"T_sim_s": 0.034, "unc_per_token": 0.0}, 0.029)
    assert not holds({"T_sim_s": 0.029, "unc_per_token": 5.0}, 0.029)
