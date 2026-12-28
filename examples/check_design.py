"""Finite design exercise only. This script neither verifies Rust nor admits artifacts."""

from itertools import product


def credit(used, amount):
    room = 255 - used
    return 255 if amount > room else used + amount


def remaining(balance, debit):
    return 0 if debit > balance else balance - debit


def bad_guard(used, amount):
    room = 255 - used
    if room == 255:
        return "overflow"
    result = 255 if amount > room + 1 else used + amount
    return result if result <= 255 else "overflow"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_arithmetic():
    models = {
        "candidate": credit,
        "constant": lambda u, a: 255,
        "wrapping": lambda u, a: (u + a) % 256,
        "guard_overflow": bad_guard,
        "equivalent": lambda u, a: u + a if 255 - u > a else 255,
    }
    mismatches = dict.fromkeys(models, 0)
    first = {}
    pairs = 0
    for u, a in product(range(256), repeat=2):
        pairs += 1
        expected = min(255, u + a)
        for name, model in models.items():
            result = model(u, a)
            if result != expected:
                mismatches[name] += 1
                first.setdefault(name, (u, a, result))
    require(pairs == 65536, "incomplete domain")
    require(mismatches == {
        "candidate": 0, "constant": 32640, "wrapping": 32640,
        "guard_overflow": 511, "equivalent": 0,
    }, mismatches)
    require(first["guard_overflow"] == (0, 0, "overflow"), first)
    print(f"{pairs} byte pairs per model. Mismatches: {mismatches}")


def check_bindings():
    differences = {"credit": 0, "remaining": 0}
    for balance, debit in product(range(256), repeat=2):
        expected = max(0, balance - debit)
        require(remaining(balance, debit) == expected, (balance, debit))
        differences["credit"] += credit(balance, debit) != credit(debit, balance)
        differences["remaining"] += remaining(debit, balance) != expected
    require(differences == {"credit": 0, "remaining": 65280}, differences)
    print(f"Reversed input mismatches out of 65536 pairs: {differences}")


def summarize(required, proved, refuted, findings):
    # Simulated checker findings. No evidence is read or checked.
    if not required or (proved | refuted) - required:
        return "INVALID"
    if findings - {"unsupported", "open"} or proved & refuted:
        return "INVALID"
    if refuted:
        return "REFUTED"
    if "unsupported" in findings:
        return "UNSUPPORTED"
    if "open" in findings or proved != required:
        return "INCONCLUSIVE"
    return "ACCEPTED"


def check_target_coverage():
    # Every claim label is scoped to a configuration. Flattening the two
    # sets to bare labels would mask complementary gaps in the proof sets.
    claims = "DTSFEB"
    required = set(product(("target1", "target2"), claims))
    cases = false_positives_if_pooled = 0
    for bits in product((False, True), repeat=len(required)):
        proved = {key for key, bit in zip(sorted(required), bits) if bit}
        accepted = summarize(required, proved, set(), set()) == "ACCEPTED"
        require(accepted == all(bits), (proved, accepted))
        if {label for _, label in proved} == set(claims) and not accepted:
            false_positives_if_pooled += 1
        cases += 1
    require(cases == 4096 and false_positives_if_pooled == 728, cases)
    print(f"{cases} target combinations. Pooling would misclassify 728.")


def check_ordering():
    model = frozenset("DTSFE")
    source = model | {"B"}
    cases = [
        (set(), set(), set(), set(), "INVALID"),
        (model, model, set(), set(), "ACCEPTED"),
        (source, model, set(), set(), "INCONCLUSIVE"),
        (source, source, set(), set(), "ACCEPTED"),
        (source, source, set(), {"open"}, "INCONCLUSIVE"),
        (source, source, set(), {"invalid"}, "INVALID"),
        (model, source, set(), set(), "INVALID"),
        (source, source, {"F"}, set(), "INVALID"),
        (source, {"S"}, {"F"}, {"unsupported"}, "REFUTED"),
        (model, set(), {"S"}, {"open"}, "REFUTED"),
        (source, model, set(), {"unsupported", "open"}, "UNSUPPORTED"),
        (source, source, set(), {"unrecognized"}, "INVALID"),
    ]
    for required, proved, refuted, findings, expected in cases:
        actual = summarize(required, proved, refuted, findings)
        require(actual == expected, (required, proved, refuted, findings, actual))
    print(f"{len(cases)} abstract decision cases matched.")

    subsets = 0
    for required in (model, source):
        for bits in product((False, True), repeat=len(required)):
            proved = {k for k, bit in zip(sorted(required), bits) if bit}
            accepted = summarize(required, proved, set(), set()) == "ACCEPTED"
            require(accepted == all(bits), (required, proved))
            subsets += 1
    print(f"{subsets} proof subsets checked across model and source scopes.")


if __name__ == "__main__":
    check_arithmetic()
    check_bindings()
    check_ordering()
    check_target_coverage()
