from rifaccess.optimize import solve_mclp


def test_mclp_budget_and_coverage():
    weights = [10, 10, 10, 10, 10]
    coverage = [
        [0],          # demand 0
        [0],          # demand 1
        [1, 2],       # demand 2
        [1],          # demand 3
        [2],          # demand 4
    ]
    costs = [1, 1, 1]
    res = solve_mclp(weights, coverage, costs, budget=2, max_sites=2)
    assert res.status in {"OPTIMAL", "FEASIBLE"}
    assert len(res.selected) <= 2
    assert res.coverage_weight == 40  # sites 0 + 2 cover all five


def test_mclp_single_site_picks_best_coverage():
    weights = [10, 10, 10, 10, 10]
    coverage = [[0], [0], [0], [1], [2]]
    res = solve_mclp(weights, coverage, costs=[1, 1, 1], budget=1, max_sites=1)
    assert res.selected == [0]
    assert res.coverage_weight == 30


def test_mclp_equity_constraint():
    weights = [10, 10, 10, 10, 10]
    coverage = [[0], [1], [1], [2], [2]]
    res = solve_mclp(
        weights, coverage, costs=[1, 1, 1], budget=1, max_sites=1,
        equity_indices=[4], equity_min_fraction=1.0,
    )
    assert res.selected == [2]
    assert res.equity_weight == 10


def test_mclp_one_site_per_commune():
    weights = [10, 10, 10]
    coverage = [[0], [1], [2]]
    res = solve_mclp(
        weights, coverage, costs=[1, 1, 1], budget=3, max_sites=3,
        site_groups=["A", "A", "B"], max_per_group=1,
    )
    groups = ["A", "A", "B"]
    selected_groups = [groups[j] for j in res.selected]
    assert len(selected_groups) == 2
    assert len(set(selected_groups)) == 2
