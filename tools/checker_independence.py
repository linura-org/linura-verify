"""J19 compares reported identities. Only a separate replay can establish a verdict."""

from hashlib import sha256

from tools import evidence, trust, verification


FORMAT = "linura-verify.checker-report/v1"
STATUSES = frozenset(verification.STATUS)
SCOPE = ("kernel", "statement", "inputs", "proof")
COMPARED = (*SCOPE, "status", "reasons")
FIELDS = frozenset(("format", "checker", *COMPARED))
MAX_REASONS = 32


class CheckerEvidenceError(ValueError):
    """Malformed observations cannot participate in a comparison."""


def _digest(value, label):
    if not trust.identity(value) or value == "0" * 64:
        raise CheckerEvidenceError(f"invalid {label} digest")


def _snapshot(report):
    if (type(report) is not dict or len(report) != len(FIELDS)
            or any(type(key) is not str or key not in FIELDS for key in report)):
        raise CheckerEvidenceError("incomplete checker report")
    row = report.copy()
    if type(row["format"]) is not str or row["format"] != FORMAT:
        raise CheckerEvidenceError("invalid checker format")
    for key in ("checker", *SCOPE):
        _digest(row[key], key)
    if type(row["status"]) is not str or row["status"] not in STATUSES:
        raise CheckerEvidenceError("invalid checker result")
    reasons = row["reasons"]
    if type(reasons) is not tuple or not 1 <= len(reasons) <= MAX_REASONS:
        raise CheckerEvidenceError("invalid checker reason count")
    if not all(type(r) is str and 1 <= len(r) <= 128 and r.isprintable()
               and r.strip() == r for r in reasons):
        raise CheckerEvidenceError("invalid checker reasons")
    if len(set(reasons)) != len(reasons):
        raise CheckerEvidenceError("duplicate checker reason")
    return row


def _scope(row):
    return {key: row[key] for key in ("statement", "inputs", "proof", "status", "reasons")}


def validate(report):
    return _scope(_snapshot(report))


def compare(first, second):
    """The independent flag denotes distinct reported checker IDs only."""
    left, right = _snapshot(first), _snapshot(second)
    if left["checker"] == right["checker"]:
        raise CheckerEvidenceError("checker identities are not independent")
    gaps = [dict(field=key, first=left[key], second=right[key])
            for key in COMPARED if left[key] != right[key]]
    return {
        "format": "linura-verify.checker-comparison/v1",
        "scope": _scope(left),
        "first": left,
        "second": right,
        "independent": True,
        "independence_basis": "distinct_reported_ids",
        "independence_verified": False,
        "shared_kernel": left["kernel"] == right["kernel"],
        "match": not gaps,
        "gaps": gaps,
        "diagnostic_only": True,
        "qualification": "INCONCLUSIVE",
    }


def compare_pinned(first, second, *, checkers, checker_sources, kernel, statement, inputs, proof):
    """Compare reports against the exact checker source bytes retained by the consumer."""
    if type(checkers) is not tuple or len(checkers) != 2:
        raise CheckerEvidenceError("expected two checker pins")
    # Reject aliases before comparison. A subclass may override equality.
    for identity in checkers:
        _digest(identity, "checker")
    if checkers[0] == checkers[1]:
        raise CheckerEvidenceError("duplicate checker pin")
    if type(checker_sources) is not tuple or len(checker_sources) != 2:
        raise CheckerEvidenceError("expected two checker sources")
    source_ids = []
    for source in checker_sources:
        if type(source) is not bytes or not 0 < len(source) <= evidence.MAX_OBJECT:
            raise CheckerEvidenceError("invalid checker source bytes")
        source_ids.append(sha256(source).hexdigest())
    if tuple(source_ids) != checkers:
        raise CheckerEvidenceError("checker pins do not match source bytes")
    _digest(kernel, "kernel")
    expected = dict(kernel=kernel)
    for key, raw in (("statement", statement), ("inputs", inputs), ("proof", proof)):
        if type(raw) is not bytes or not 0 < len(raw) <= evidence.MAX_OBJECT:
            raise CheckerEvidenceError(f"invalid {key} bytes")
        expected[key] = sha256(raw).hexdigest()

    comparison = compare(first, second)
    mismatches = []
    for side, checker in zip(("first", "second"), checkers, strict=True):
        row = comparison[side]
        for key, pin in dict(checker=checker, **expected).items():
            if row[key] != pin:
                mismatches.append(dict(side=side, field=key, expected=pin, reported=row[key]))
    return dict(comparison, match=comparison["match"] and not mismatches, pin_gaps=mismatches,
                source_pins=dict(zip(("first", "second"), source_ids, strict=True)))


def controls():
    base = dict(format=FORMAT, checker="1" * 64, kernel="2" * 64, statement="3" * 64,
                inputs="4" * 64, proof="5" * 64, status="ACCEPTED", reasons=("checked",))
    return {
        "missing_proof": {key: value for key, value in base.items() if key != "proof"},
        "bad_status": base | {"status": "PASS"},
        "duplicate_reason": base | {"reasons": ("checked", "checked")},
        "unhashable_status": base | {"status": []},
        "too_many_reasons": base | {"reasons": tuple(str(i) for i in range(MAX_REASONS + 1))},
        "bad_checker": base | {"checker": "not-a-digest"},
    }
