"""Bounded deterministic planning primitives; no autonomous execution."""
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    description: str
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class BoundedPlan:
    ordered_steps: tuple[PlanStep, ...]
    max_depth: int


def build_plan(steps: Iterable[PlanStep], *, max_steps: int = 12, max_depth: int = 4) -> BoundedPlan:
    items = tuple(steps)
    if max_steps < 1 or max_depth < 1:
        raise ValueError("plan bounds must be positive")
    if len(items) > max_steps:
        raise ValueError("plan exceeds max_steps")
    by_id: dict[str, PlanStep] = {}
    for step in items:
        if not step.step_id or not step.description.strip():
            raise ValueError("each step requires an id and description")
        if step.step_id in by_id:
            raise ValueError("duplicate step id")
        by_id[step.step_id] = step
    for step in items:
        if len(set(step.depends_on)) != len(step.depends_on):
            raise ValueError("duplicate dependency")
        if step.step_id in step.depends_on or any(dep not in by_id for dep in step.depends_on):
            raise ValueError("self or unknown dependency")
    ordered: list[PlanStep] = []
    depths: dict[str, int] = {}
    pending = list(items)
    while pending:
        ready = [s for s in pending if all(dep in depths for dep in s.depends_on)]
        if not ready:
            raise ValueError("dependency cycle detected")
        for step in ready:
            depth = 1 + max((depths[d] for d in step.depends_on), default=0)
            if depth > max_depth:
                raise ValueError("plan exceeds max_depth")
            depths[step.step_id] = depth
            ordered.append(step)
            pending.remove(step)
    return BoundedPlan(tuple(ordered), max_depth)
