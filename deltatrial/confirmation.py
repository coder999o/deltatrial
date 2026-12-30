"""Check an original first batch during collection or independent review."""

from pathlib import Path

from .decision import review
from .validation import Invalid, read_json, validate_plan


def _changed_fields(saved, current, prefix=""):
    """Report only schema field names from two validated v1 objects."""
    for key in sorted(saved):
        if isinstance(saved[key], dict):
            yield from _changed_fields(saved[key], current[key], f"{prefix}{key}.")
        elif saved[key] != current[key]:
            yield prefix + key


def read_eligible_initial(plan: dict, source: Path) -> dict:
    """Load a saved first batch eligible for confirmation under this plan."""
    saved = read_json(source / "plan.json")
    validate_plan(saved)
    if saved != plan:
        validate_plan(plan)
        fields = ", ".join(_changed_fields(saved, plan))
        raise Invalid(f"confirmation requires the same plan as the initial batch (mismatch in {fields})")
    evidence = read_json(source / "evidence.json")
    decision = review(plan, evidence)["decision"]
    if decision != "ELIGIBLE":
        raise Invalid(f"confirmation requires ELIGIBLE evidence, got {decision}")
    return evidence


def review_with_initial(plan: dict, evidence: dict, source: Path) -> dict:
    """Compare validated observations in order, ignoring JSON formatting."""
    result = review(plan, evidence)
    saved = read_eligible_initial(plan, source)["initial"]
    current = evidence["initial"]
    mismatch = "initial observations differ from the supplied first batch"
    if len(saved) != len(current):
        raise Invalid(f"{mismatch} (expected {len(saved)} runs, found {len(current)})")
    for number, (before, after) in enumerate(zip(saved, current, strict=True), start=1):
        if before != after:
            fields = ", ".join(_changed_fields(before, after))
            raise Invalid(f"{mismatch} (run {number}, mismatch in {fields})")
    result["reasons"].append("Initial observations match the supplied first batch.")
    return result
