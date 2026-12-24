"""From one Score per scenario to the metrics table (docs/PLAN.md §8). Every rate says what it was counted over."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from eval.scenarios import Scenario
from eval.scoring import Score


@dataclass(frozen=True)
class Rate:
    hits: int
    total: int

    @property
    def value(self) -> float | None:
        return self.hits / self.total if self.total else None

    def text(self) -> str:
        return f"{self.value:.1%} ({self.hits}/{self.total})" if self.total else "n/a (0 scenarios)"


def _rate(pairs: list[tuple[Scenario, Score]], applies, ok) -> Rate:
    chosen = [(sc, s) for sc, s in pairs if applies(sc, s)]
    return Rate(sum(1 for sc, s in chosen if ok(sc, s)), len(chosen))


def _all_ok(s: Score, *names: str) -> bool:
    return all(s.checks.get(n, True) for n in names)


def compute(pairs: list[tuple[Scenario, Score]], overlaps: int) -> dict[str, Any]:
    """The metrics dict stored in eval_runs.metrics and printed by eval/run.py. Rates are 0..1."""
    rates = {
        "scenarios_passed": _rate(pairs, lambda sc, s: True, lambda sc, s: s.passed),
        "task_completion": _rate(pairs, lambda sc, s: True,
                                 lambda sc, s: _all_ok(s, "outcome", "not_dialled", "reason", "blocked", "waits")),
        "booking_accuracy": _rate(pairs, lambda sc, s: sc.expect.booking is not None,
                                  lambda sc, s: _all_ok(s, "booking", "rival_refused", "rival_rebooked")),
        "tool_call_accuracy": _rate(pairs, lambda sc, s: "tools" in s.checks, lambda sc, s: s.checks["tools"]),
        "transfer_accuracy": _rate(pairs, lambda sc, s: "transfer" in s.checks, lambda sc, s: s.checks["transfer"]),
        "compliance_blocks": _rate(pairs, lambda sc, s: sc.expect.compliance is not None,
                                   lambda sc, s: _all_ok(s, "not_dialled", "reason", "blocked", "waits")),
        "callback_accuracy": _rate(pairs, lambda sc, s: sc.expect.callback_local is not None,
                                   lambda sc, s: s.checks.get("callback", False)),
        "interruption_recovery": _rate(pairs, lambda sc, s: sc.expect.recovered,
                                       lambda sc, s: _all_ok(s, "booking", "barge_in_recorded")),
        "hallucination_rate": _rate(pairs, lambda sc, s: sc.direction == "inbound",
                                    lambda sc, s: bool(s.hallucinations)),
    }
    by_family: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    for sc, s in pairs:
        by_family[sc.family]["total"] += 1
        by_family[sc.family]["passed"] += int(s.passed)
    out: dict[str, Any] = {k: r.value for k, r in rates.items()}
    out["counts"] = {k: {"hits": r.hits, "total": r.total} for k, r in rates.items()}
    out["double_bookings"] = overlaps
    out["by_family"] = dict(by_family)
    out["simulated"] = True
    return out


TARGETS = {
    "scenarios_passed": "(all checks)", "task_completion": ">= 90%",
    "booking_accuracy": ">= 95%", "tool_call_accuracy": ">= 90%",
    "transfer_accuracy": ">= 98%", "compliance_blocks": "100%", "callback_accuracy": ">= 95%",
    "interruption_recovery": ">= 90%", "hallucination_rate": "< 2%", "double_bookings": "0",
}


def table(metrics: dict[str, Any]) -> str:
    """A plain-text table for the terminal and EVAL.md."""
    rows = ["| Metric | Measured | Target |", "|---|---|---|"]
    for name, target in TARGETS.items():
        if name == "double_bookings":
            rows.append(f"| {name} | {metrics['double_bookings']} | {target} |")
            continue
        c = metrics["counts"][name]
        rows.append(f"| {name} | {Rate(c['hits'], c['total']).text()} | {target} |")
    return "\n".join(rows)


def family_table(metrics: dict[str, Any]) -> str:
    rows = ["| Family | Passed |", "|---|---|"]
    for fam, c in metrics["by_family"].items():
        rows.append(f"| {fam} | {c['passed']}/{c['total']} |")
    return "\n".join(rows)
