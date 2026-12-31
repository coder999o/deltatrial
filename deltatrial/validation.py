"""Validate untrusted input before interpreting any measurements."""

import hashlib
import json
import os
import re
import stat
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
MAX_INT = 2**63 - 1


class Invalid(ValueError):
    """An experiment cannot be interpreted under the v1 protocol."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def _unique_object(items):
    obj = {}
    for key, value in items:
        require(key not in obj, "duplicate JSON key")
        obj[key] = value
    return obj


def read_json(path: Path) -> dict:
    # A FIFO or device could block even a small read.
    require(stat.S_ISREG(path.lstat().st_mode), "expected a regular file")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "expected a regular file")
        data = stream.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "file exceeds 2 MiB")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
    except Invalid:
        raise
    except (ValueError, RecursionError):
        raise Invalid("cannot decode UTF-8 JSON") from None


def _fields(obj, names, where):
    require(type(obj) is dict and obj.keys() == set(names.split()),
            f"{where}: missing or unexpected fields")


def _integer(value, field, low=1, high=MAX_INT):
    require(type(value) is int and low <= value <= high,
            f"{field}: expected integer from {low} to {high}")


def _identifier(value, field):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,127}", value),
            f"{field}: invalid identifier")


def _digest(value, field):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value),
            f"{field}: invalid SHA-256 digest")


def _context(obj):
    _fields(obj, "dataset environment evaluator timing warmup", "context")
    _integer(obj["warmup"], "warmup", 0, 100)
    for field in ("dataset", "environment", "evaluator", "timing"):
        _identifier(obj[field], field)


def validate_plan(plan):
    _fields(plan, "schema_version name baseline candidate context expected pairs min_improvement_bps",
            "plan")
    _integer(plan["schema_version"], "plan version", 1, 1)
    for field in ("name", "baseline", "candidate"):
        _identifier(plan[field], field)
    require(plan["baseline"] != plan["candidate"], "versions must differ")
    _context(plan["context"])
    expected = plan["expected"]
    _fields(expected, "records output_sha256", "expected")
    _integer(expected["records"], "expected records")
    _digest(expected["output_sha256"], "expected output")
    _integer(plan["pairs"], "pairs", 2, 200)
    require(plan["pairs"] % 2 == 0, "pairs must be even")
    _integer(plan["min_improvement_bps"], "min_improvement_bps", 1, 9999)


def plan_fingerprint(plan):
    canonical = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def validate_evidence(plan, evidence):
    if type(evidence) is dict and evidence.get("interrupted") is True:
        raise Invalid("collection marked as interrupted. Start a new trial")
    _fields(evidence, "schema_version plan_sha256 initial confirmation", "evidence")
    _integer(evidence["schema_version"], "evidence version", 1, 1)
    require(evidence["plan_sha256"] == plan_fingerprint(plan),
            "plan fingerprint mismatch")
    seen = set()
    for phase in ("initial", "confirmation"):
        runs = evidence[phase]
        require(isinstance(runs, list) and len(runs) <= plan["pairs"] * 2,
                f"{phase}: expected a list within the pair budget")
        for index, run in enumerate(runs):
            where = f"{phase} run {index + 1}"
            _fields(run, "id version context elapsed_ns records output_sha256", where)
            _identifier(run["id"], f"{where} id")
            require(run["id"] not in seen, f"{where}: reused run ID")
            seen.add(run["id"])
            role = "baseline" if index % 4 in (0, 3) else "candidate"
            require(run["version"] == plan[role], f"{where}: wrong version or order")
            _context(run["context"])
            require(run["context"] == plan["context"], f"{where}: context drift")
            if run["elapsed_ns"] is not None:
                _integer(run["elapsed_ns"], f"{where} elapsed_ns")
            if run["records"] is not None:
                _integer(run["records"], f"{where} records", 0)
            if run["output_sha256"] is not None:
                _digest(run["output_sha256"], f"{where} output")
