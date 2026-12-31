"""Contrast implementation changes with one-clause edits on the same fixtures."""

from hashlib import sha256
from itertools import islice, product
import json

from examples import check_design
from tools import evidence, length_field, native, replay
from tools.benchmark import phase
from tools.repository import require

PHASE = "spec.mutations"
PAIRS = 256 * 256


def credit_cases():
    for a, b in product(range(256), repeat=2):
        yield (a, b), check_design.credit(a, b)


def arithmetic():
    return bytes(value for (a, b), expected in credit_cases()
                 for value in (expected, check_design.credit(b, a)))


def credit_exact(expected, actual):
    return type(actual) is int and 0 <= actual <= 255 and actual == expected


def range_only(expected, actual):
    return type(actual) is int and 0 <= actual <= 255


def success_only(expected, actual):
    # The experiment changes one clause on typed outputs. Reject ill-formed errors.
    return type(actual) is bytes and (actual in (b"\x00", b"\x01", b"\x02") or actual == expected)


def trial(cases, candidate, accepts, *, total, budget=None):
    """Report the first distinguishing case and keep partial searches explicit."""
    require(type(total) is int and total > 0, "missing mandatory domain")
    if budget is None:
        budget = total
    require(type(budget) is int and 0 < budget <= total, "invalid mutation budget")
    first = None
    checked = failures = 0
    domain = iter(cases)
    for key, expected in islice(domain, budget):
        checked += 1
        actual = candidate(key)
        require(actual is not None, "missing candidate behavior")
        if not accepts(expected, actual):
            failures += 1
            if first is None:
                def encode(x):
                    return x.hex() if isinstance(x, bytes) else x
                first = dict(input=encode(key), required=encode(expected), observed=encode(actual))
    require(checked == budget, "incomplete mutation corpus")
    if budget == total:
        sentinel = object()
        require(next(domain, sentinel) is sentinel, "unexpected mutation cases")
    status = "detected" if failures else "survived" if checked == total else "unresolved"
    row = dict(status=status, checked=checked, total=total, failures=failures, first=first)
    if status == "unresolved":
        row["reason"] = "case budget exhausted"
    return row


def field_cases():
    for data in length_field.cases():
        yield data, length_field.oracle(data)


def report():
    def constant(pair):
        return 255

    def reject(data):
        return b"\x00"

    def exact(required, observed):
        return required == observed

    def credit(fn, **options):
        return trial(credit_cases(), fn, credit_exact, total=PAIRS, **options)

    def field(rule):
        return trial(field_cases(), reject, rule, total=length_field.CASE_COUNT)

    implementations = dict(
        constant=credit(constant),
        always_error=field(exact),
        swapped=credit(lambda pair: check_design.credit(*reversed(pair))),
        wrapping=credit(lambda pair: check_design.wrapping(*pair), budget=256))
    # This annotation refers to the Lean terms only. The enumeration checks
    # their concrete outputs independently. A passing sample proves no equivalence.
    require(implementations["swapped"]["status"] == "survived", "swap disagreement")
    implementations["swapped"].update(status="equivalent", theorem="SpecMutations.swapEquivalent")
    contracts = dict(range_only=trial(credit_cases(), constant, range_only, total=PAIRS),
                     success_only=field(success_only),
                     restored_credit=credit(constant), restored_field=field(exact))
    return dict(implementations=implementations, contracts=contracts)


def check_report(rows):
    a, b = rows["implementations"], rows["contracts"]
    require(evidence.canonical(a["constant"]) == evidence.canonical(b["restored_credit"])
            and evidence.canonical(a["always_error"]) == evidence.canonical(b["restored_field"])
            and a["constant"]["failures"] == 32640 and a["always_error"]["failures"] == 65818
            and a["constant"]["first"] == dict(input=(0, 0), required=0, observed=255)
            and a["always_error"]["first"] == dict(input="0000", required="0302000000", observed="00")
            and a["swapped"]["status"] == "equivalent" and a["wrapping"]["status"] == "unresolved"
            and all(b[k]["status"] == "survived" for k in ("range_only", "success_only")),
            "unexpected specification mutation results")


def measurement(parser, rows):
    paths = ("lean/Arithmetic.lean", "lean/SpecMutations.lean", "lean/SpecMutationTests.lean",
             "lean/SourceTests.lean", "tools/spec_mutations.py", "examples/check_design.py")
    sources = {path: (native.ROOT / path).read_bytes() for path in paths}
    sources["parser"] = evidence.canonical(parser)
    return dict(subject=replay.identity(sources), parser=parser,
                arithmetic=sha256(arithmetic()).hexdigest(), results=rows)


def exercise(stage, build, execute, parser, work):
    with phase(PHASE) as details:
        build("Arithmetic")
        build("SpecMutations")
        actual = execute(stage("SpecMutationTests"), cwd=work, limit=2 * PAIRS)
        require(actual == arithmetic(), "mutation arithmetic disagrees with Lean")
        rows = report()
        check_report(rows)
        details.update(measurement(parser, rows))
        print("Specification mutations " + json.dumps(rows, sort_keys=True), flush=True)


def validate(observed):
    rows = report()
    check_report(rows)
    parser = observed.get("parser.model")
    require(type(parser) is dict and evidence.canonical(observed.get(PHASE))
            == evidence.canonical(measurement(parser, rows)), "inconsistent specification mutations")
