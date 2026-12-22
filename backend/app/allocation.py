from collections.abc import Iterable
from dataclasses import dataclass

from .models import BASIS_POINTS, SplitRule


@dataclass(frozen=True)
class Allocation:
    rule: SplitRule
    requested_kobo: int
    projected_kobo: int
    available_kobo: int


def allocate(salary_kobo: int, rules: Iterable[SplitRule], available_kobo: int | None = None) -> list[Allocation]:
    """Rules arrive sorted by priority and creation order."""
    remaining = salary_kobo if available_kobo is None else min(salary_kobo, available_kobo)
    allocations = []
    for rule in rules:
        requested = (
            rule.fixed_kobo if rule.fixed_kobo is not None
            else salary_kobo * rule.percentage_bps // BASIS_POINTS
        )
        projected = requested if requested <= remaining else 0
        allocations.append(Allocation(rule, requested, projected, remaining))
        remaining -= projected
    return allocations
