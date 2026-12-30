"""Bounded refinement checks for replacing one trusted implementation step.

The result is diagnostic evidence. It never authorizes a deployment or a
proof-carrying admission.
"""

from hashlib import sha256
from tools.evidence import canonical
from tools.repository import require

FORMAT = "linura-verify.trust-refinement/v1"
DIGEST = 64
MAX_DOMAIN = 4096


def digest(value):
    return sha256(canonical(value)).hexdigest()


def _id(value, label):
    require(type(value) is str and len(value) == DIGEST
            and all(c in "0123456789abcdef" for c in value), f"invalid {label}")
    return value


def inventory_id(inventory):
    return digest(inventory)


def scope_id(scope):
    require(type(scope) is dict and set(scope) == {"subject", "request", "target", "inputs"},
            "invalid refinement scope")
    require(type(scope["subject"]) is str and type(scope["request"]) is str
            and type(scope["target"]) is str, "invalid refinement scope names")
    inputs = scope["inputs"]
    require(type(inputs) is list and 0 < len(inputs) <= MAX_DOMAIN
            and inputs == sorted(set(inputs)), "invalid refinement domain")
    require(all(type(item) is str and len(item) <= 256 for item in inputs),
            "invalid refinement input")
    return digest(scope)


def _nodes(inventory):
    require(type(inventory) is dict
            and set(inventory) == {"subject", "checker", "steps", "premises"},
            "invalid trust inventory")
    for key in ("subject", "checker"):
        _id(inventory[key], key)
    steps = inventory["steps"]
    premises = inventory["premises"]
    require(type(steps) is list and type(premises) is list
            and 0 < len(steps) <= 256 and len(premises) <= 256,
            "invalid trust inventory size")
    names = set()
    nodes = {}
    for item, kind in [(item, "step") for item in steps] + [(item, "premise") for item in premises]:
        require(type(item) is dict and set(item) == {"name", "identity", "depends", "required"},
                f"invalid {kind}")
        name = item["name"]
        require(type(name) is str and 0 < len(name) <= 128 and name not in names,
                "duplicate trust node")
        names.add(name)
        _id(item["identity"], f"{kind} identity")
        require(type(item["depends"]) is list and item["depends"] == sorted(set(item["depends"]))
                and all(type(dep) is str for dep in item["depends"]),
                f"invalid {kind} dependencies")
        require(type(item["required"]) is bool, f"invalid {kind} requirement")
        nodes[name] = item
    for name, item in nodes.items():
        require(all(dep in nodes for dep in item["depends"]), f"missing dependency for {name}")
    state = {}

    def visit(name):
        mark = state.get(name, 0)
        require(mark != 1, "cyclic trust inventory")
        if mark == 2:
            return
        state[name] = 1
        for dep in nodes[name]["depends"]:
            visit(dep)
        state[name] = 2

    for name in nodes:
        visit(name)
    return nodes


def validate_inventory(inventory):
    _nodes(inventory)
    return inventory_id(inventory)


def _affected(before, after):
    left, right = _nodes(before), _nodes(after)
    names = left.keys() | right.keys()
    changed = {name for name in names
               if name not in left or name not in right
               or left[name] != right[name]}
    reverse = {}
    for name, item in {**left, **right}.items():
        for dep in item["depends"]:
            reverse.setdefault(dep, set()).add(name)
    queue = list(changed)
    while queue:
        name = queue.pop()
        for dependent in reverse.get(name, ()):
            if dependent not in changed:
                changed.add(dependent)
                queue.append(dependent)
    shared = sorted(name for name in names
                    if name in left and name in right and left[name] == right[name])
    return sorted(changed), shared


def _premise_ids(inventory):
    return {item["name"]: item["identity"] for item in inventory["premises"]
            if item["required"]}


def _certificate(before, after, scope, certificate):
    require(type(certificate) is dict and set(certificate) == {
        "format", "before", "after", "scope", "verifier", "domain", "observations"
    }, "invalid refinement certificate")
    require(certificate["format"] == FORMAT, "unknown refinement certificate")
    require(certificate["before"] == inventory_id(before)
            and certificate["after"] == inventory_id(after)
            and certificate["scope"] == scope_id(scope), "stale refinement certificate")
    verifier = _id(certificate["verifier"], "verifier")
    require(verifier not in (before["checker"], after["checker"]),
            "refinement verifier is not independent")
    domain = certificate["domain"]
    observations = certificate["observations"]
    require(type(domain) is list and domain == scope["inputs"], "unbound refinement domain")
    require(type(observations) is list and len(observations) == len(domain),
            "incomplete refinement observations")
    require([row.get("input") for row in observations] == domain,
            "unordered or duplicate refinement observations")
    for row in observations:
        require(type(row) is dict and set(row) == {"input", "before", "after"},
                "invalid refinement observation")
    return verifier, observations


def compare(before, after, scope, before_outputs, after_outputs, certificate=None):
    """Compare two exact scopes and independently replay a bounded replacement."""
    left_id, right_id = validate_inventory(before), validate_inventory(after)
    sid = scope_id(scope)
    require(type(before_outputs) is dict and type(after_outputs) is dict,
            "invalid refinement outputs")
    domain = scope["inputs"]
    require(set(before_outputs) == set(domain) and set(after_outputs) == set(domain),
            "output scope mismatch")
    changed, shared = _affected(before, after)
    result = dict(format=FORMAT, operation="trust-refinement", diagnostic_only=True,
                  before=left_id, after=right_id, scope=sid, affected=changed,
                  shared=shared, disposition="INCONCLUSIVE", reasons=[])
    old_premises, new_premises = _premise_ids(before), _premise_ids(after)
    added_premises = sorted(name for name, value in new_premises.items()
                            if old_premises.get(name) != value)
    if added_premises:
        result.update(disposition="INVALID", reasons=["NEW_TRUST_PREMISE"],
                      added_premises=added_premises)
        return result
    if certificate is None:
        result["reasons"] = ["MISSING_REFINEMENT"]
        return result
    verifier, observations = _certificate(before, after, scope, certificate)
    mismatches = []
    for row in observations:
        x = row["input"]
        expected_before, expected_after = before_outputs[x], after_outputs[x]
        if row["before"] != expected_before or row["after"] != expected_after:
            mismatches.append(dict(input=x, expected_before=expected_before,
                                   claimed_before=row["before"],
                                   expected_after=expected_after,
                                   claimed_after=row["after"]))
        elif expected_before != expected_after:
            mismatches.append(dict(input=x, before=expected_before, after=expected_after))
    if mismatches:
        result.update(disposition="INVALID", reasons=["RELATION_FALSE"],
                      verifier=verifier, mismatches=mismatches)
        return result
    result.update(disposition="ACCEPTED", verifier=verifier,
                  observations=observations, reasons=["BOUNDED_EQUIVALENCE"])
    return result


def can_authorize(report):
    """Diagnostic refinement can never grant production or proof authority."""
    return False
