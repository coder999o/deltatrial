"""Check an original first batch during collection or independent review."""

from pathlib import Path

from .decision import review
from .validation import Invalid, read_json, validate_plan


def read_eligible_initial(plan: dict, source: Path) -> dict:
    """Load a saved first batch eligible for confirmation under this plan."""
    saved = read_json(source / "plan.json")
    validate_plan(saved)
    if saved != plan:
        raise Invalid("confirmation requires the same plan as the initial batch")
    evidence = read_json(source / "evidence.json")
    decision = review(plan, evidence)["decision"]
    if decision != "ELIGIBLE":
        raise Invalid(f"confirmation requires ELIGIBLE evidence, got {decision}")
    return evidence


def review_with_initial(plan: dict, evidence: dict, source: Path) -> dict:
    """Compare validated observations in order, ignoring JSON formatting."""
    result = review(plan, evidence)
    original = read_eligible_initial(plan, source)
    if evidence["initial"] != original["initial"]:
        raise Invalid("initial observations differ from the supplied first batch")
    result["reasons"].append("Initial observations match the supplied first batch.")
    return result
