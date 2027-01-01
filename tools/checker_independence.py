"""Compare independent checker reports without granting admission authority."""

import re


FORMAT = "linura-verify.checker-report/v1"
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
STATUSES = {"ACCEPTED", "REFUTED", "UNSUPPORTED", "INCONCLUSIVE", "INVALID"}
FIELDS = {"format", "checker", "kernel", "statement", "inputs", "proof", "status", "reasons"}


class CheckerEvidenceError(ValueError):
    """Reports cannot be treated as an independent comparison."""


def _digest(value, label):
    if type(value) is not str or not HEX64.fullmatch(value) or value == "0" * 64:
        raise CheckerEvidenceError(f"invalid {label} digest")


def validate(report):
    if type(report) is not dict or set(report) != FIELDS or report["format"] != FORMAT:
        raise CheckerEvidenceError("incomplete checker report")
    for key in ("checker", "kernel", "statement", "inputs", "proof"):
        _digest(report[key], key)
    if report["status"] not in STATUSES or type(report["reasons"]) is not tuple or not report["reasons"]:
        raise CheckerEvidenceError("invalid checker result")
    if not all(type(reason) is str and 1 <= len(reason) <= 128 for reason in report["reasons"]):
        raise CheckerEvidenceError("invalid checker reasons")
    if len(set(report["reasons"])) != len(report["reasons"]):
        raise CheckerEvidenceError("duplicate checker reason")
    return {key: report[key] for key in ("statement", "inputs", "proof", "status", "reasons")}


def compare(first, second):
    """Require distinct checker identities and preserve every disagreement."""
    left, right = validate(first), validate(second)
    if first["checker"] == second["checker"]:
        raise CheckerEvidenceError("checker identities are not independent")
    gaps = []
    for key in ("kernel", "statement", "inputs", "proof"):
        if first[key] != second[key]:
            gaps.append({"field": key})
    if first["status"] != second["status"]:
        gaps.append({"field": "status"})
    if first["reasons"] != second["reasons"]:
        gaps.append({"field": "reasons"})
    return {
        "format": "linura-verify.checker-comparison/v1",
        "scope": left,
        "independent": True,
        "match": not gaps,
        "gaps": gaps,
        "diagnostic_only": True,
        "qualification": "INCONCLUSIVE",
    }


def controls():
    base = dict(format=FORMAT, checker="1" * 64, kernel="2" * 64, statement="3" * 64,
                inputs="4" * 64, proof="5" * 64, status="ACCEPTED", reasons=("checked",))
    return {
        "missing_proof": {key: value for key, value in base.items() if key != "proof"},
        "bad_status": base | {"status": "PASS"},
        "duplicate_reason": base | {"reasons": ("checked", "checked")},
        "bad_checker": base | {"checker": "not-a-digest"},
    }
