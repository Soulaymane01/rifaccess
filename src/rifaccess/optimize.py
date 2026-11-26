"""Facility-location optimization for RifAccess.

The M2 suitability model scores candidate sites. This module chooses a portfolio
under a budget and optional equity constraints. It is deliberately separate from
the ML model: the model answers "where is it feasible?", the optimizer answers
"which sites should we choose?".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ortools.sat.python import cp_model


@dataclass
class MCLPResult:
    selected: list[int] = field(default_factory=list)
    covered: list[int] = field(default_factory=list)
    coverage_weight: float = 0.0
    equity_weight: float = 0.0
    status: str = "UNKNOWN"


def solve_mclp(
    demand_weights: list[float],
    coverage_sets: list[list[int]],
    costs: list[float],
    budget: float,
    max_sites: int | None = None,
    site_groups: list[str] | None = None,
    max_per_group: int | None = None,
    equity_indices: list[int] | None = None,
    equity_min_fraction: float | None = None,
    equity_first: bool = False,
    total_floor_fraction: float | None = None,
    time_limit_s: float = 30.0,
    num_search_workers: int = 8,
    random_seed: int = 42,
    deterministic: bool = False,
) -> MCLPResult:
    """Solve the maximal covering location problem with budget and equity.

    Parameters
    ----------
    demand_weights
        Weight per demand point (population x vulnerability weight).
    coverage_sets
        For each demand point, the candidate sites that cover it within the
        chosen threshold.
    costs
        Cost per candidate site (same unit as `budget`, e.g. MAD).
    budget
        Maximum total cost.
    max_sites
        Optional maximum number of facilities.
    equity_indices
        Demand-point indices in the equity group (e.g. most vulnerable quintile).
    equity_min_fraction
        If set, require at least this fraction of the equity group's weight to
        be covered (a constraint).
    equity_first
        If True, maximise equity coverage first, then total coverage.
    total_floor_fraction
        If set, require at least this fraction of total weight to be covered.
    """
    n = len(demand_weights)
    m = len(costs)
    if len(coverage_sets) != n:
        raise ValueError("coverage_sets and demand_weights must have the same length")

    scale = 1000
    weights = [max(0, int(round(w * scale))) for w in demand_weights]
    cost_int = [max(0, int(round(c * scale))) for c in costs]
    budget_int = max(0, int(round(budget * scale)))
    total_weight = sum(weights)
    equity = set(equity_indices or [])
    equity_weight = sum(weights[i] for i in equity)

    model = cp_model.CpModel()
    x = [model.NewBoolVar(f"x_{j}") for j in range(m)]
    y = [model.NewBoolVar(f"y_{i}") for i in range(n)]

    for i, sites in enumerate(coverage_sets):
        if not sites:
            model.Add(y[i] == 0)
        else:
            model.Add(y[i] <= sum(x[j] for j in sites))

    model.Add(sum(cost_int[j] * x[j] for j in range(m)) <= budget_int)
    if max_sites is not None:
        model.Add(sum(x) <= max_sites)
    if site_groups is not None and max_per_group is not None:
        if len(site_groups) != m:
            raise ValueError("site_groups must have one entry per candidate site")
        for group in sorted(set(site_groups)):
            idx = [j for j, g in enumerate(site_groups) if g == group]
            model.Add(sum(x[j] for j in idx) <= max_per_group)

    if equity and equity_min_fraction is not None:
        model.Add(
            sum(weights[i] * y[i] for i in equity)
            >= int(round(equity_min_fraction * equity_weight))
        )
    if total_floor_fraction is not None:
        model.Add(
            sum(weights[i] * y[i] for i in range(n))
            >= int(round(total_floor_fraction * total_weight))
        )

    total_obj = sum(weights[i] * y[i] for i in range(n))

    def run_solver(limit_s: float):
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = limit_s
        # One worker gives reproducible portfolios. Multiple workers are faster
        # but can return different optimal portfolios under a time limit.
        solver.parameters.num_search_workers = 1 if deterministic else max(1, num_search_workers)
        solver.parameters.random_seed = random_seed
        return solver, solver.Solve(model)

    if equity_first and equity:
        # Lexicographic objective implemented as two solves. A single
        # `equity_obj * (total_weight + 1) + total_obj` expression can exceed
        # int64 on a regional demand set (a known CP-SAT overflow risk).
        equity_obj = sum(weights[i] * y[i] for i in equity)
        stage_limit = max(1.0, time_limit_s / 2.0)

        model.Maximize(equity_obj)
        first_solver, first_status = run_solver(stage_limit)
        if first_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return MCLPResult(status=first_solver.StatusName(first_status))

        best_equity = int(round(first_solver.ObjectiveValue()))
        model.Add(equity_obj >= best_equity)
        model.Maximize(total_obj)
        solver, status = run_solver(stage_limit)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            # Keep the feasible equity-first solution if the tie-break stage
            # runs out of time without producing a new one.
            solver, status = first_solver, first_status
    else:
        model.Maximize(total_obj)
        solver, status = run_solver(time_limit_s)

    result = MCLPResult(status=solver.StatusName(status))
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result.selected = [j for j in range(m) if solver.Value(x[j]) == 1]
        result.covered = [i for i in range(n) if solver.Value(y[i]) == 1]
        result.coverage_weight = sum(demand_weights[i] for i in result.covered)
        result.equity_weight = sum(demand_weights[i] for i in result.covered if i in equity)
    return result
