"""I4 contract revision comparisons. Diagnostic only, with optional fresh kernel checks."""

from contextlib import contextmanager
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, a5, evidence, native, replay, trust
from tools.evidence import canonical
from tools.repository import require
from tools.verification import MATRIX_FORMAT as FORMAT, _changes, _change_kind

LIMIT = 32
MODULES = (*a1.BASE, "ProofReplay", "SourceClaims", "A2Contracts", "A3Composition",
           "A3Distance", "F1", "F1Artifact", "I4")
INPUTS = (*native.DRIVER_INPUTS, *native.SOURCE_CHECKER, "contracts/claims.json", "tools/i4.py", "tools/a1.py", "tools/a2.py",
          "tools/a4.py", "tools/a5.py", "tools/incremental.py", "tools/benchmark.py",
          *(f"lean/{m}.lean" for m in (*MODULES, "I4Replay")))
NAMES = ("remaining.v1", "remaining.v2", "credit", "exactSum", "wrap", "threshold", "distance")
POSITIVE = {("remaining.v1", "remaining.v2"), ("remaining.v2", "remaining.v1"), ("credit", "exactSum")}
NEGATIVE = {("exactSum", "credit"), ("wrap", "credit"), ("credit", "wrap")}


def query(key, offered, required):
    """Construct a proof request or supply a candidate counterexample for kernel checking."""
    pair = offered["formula"], required["formula"]
    q = dict(key=key, offered=pair[0], required=pair[1], negative=False, inputs=[], domain=[],
             result=[0, 0], expected=[0, 0], xs=[], y=0)
    if pair != ("ranges", "ranges"):
        if pair in NEGATIVE:
            q["negative"] = True
        elif pair not in POSITIVE and pair[0] != pair[1]:
            return None
        return q

    def ranks(band):
        ty, lo, hi = band
        base = a5.bounds(ty)[0]
        return [int(lo) - base, int(hi) - base]

    inputs, domain = ([ranks(band) for band in c["inputs"]] for c in (offered, required))
    result, expected = (ranks(c["result"]) for c in (offered, required))
    q.update(inputs=inputs, domain=domain, result=result, expected=expected)
    xs = [lo for lo, _ in domain]
    for i, ((low, high), (lo, hi)) in enumerate(zip(inputs, domain, strict=True)):
        if low > lo or high < hi:
            xs[i] = lo if low > lo else hi
            return dict(q, negative=True, xs=xs, y=result[0])
    if result[0] < expected[0] or result[1] > expected[1]:
        return dict(q, negative=True, xs=xs, y=result[0] if result[0] < expected[0] else result[1])
    return q


def audit(queries, results):
    require(type(results) is list and len(results) == len(queries) > 0, "incomplete I4 proof inventory")
    for q, row in zip(queries, results, strict=True):
        require(type(row) is dict and set(row) == {"key", "negative", "axioms"}
                and row["key"] == q["key"] and row["negative"] is q["negative"]
                and replay.allowed_axioms(row["axioms"]), "wrong I4 proof identity or policy")


@contextmanager
def consumer(inputs, modules, compiler=None):
    """Verify the staged checker inputs before releasing any findings."""
    with TemporaryDirectory(prefix="linura-compare-") as folder:
        out = Path(folder).resolve()
        staged, work = out / "source", out / "consumer"
        native.copy_inputs(staged, inputs)
        checker = replay.identity({name: (staged / name).read_bytes() for name in inputs})
        if compiler is None:
            version, digest, archive = native.lean_pin()
            compiler = native.extract_lean(out, version, digest, archive, consumer=True)
            native.check_version(compiler, f"Lean (version {version},", {"PATH": "/usr/bin:/bin"}, out)
        work.mkdir()
        stage, build, isolated, _ = native.lean_tools(compiler, staged / "lean", work)
        for module in modules:
            build(module)
        yield checker, work, stage, isolated
        native.check_snapshot(staged, inputs)


def check(queries, *, compiler=None, controls=False):
    require(0 < len(queries) <= 2 * LIMIT and len({q["key"] for q in queries}) == len(queries),
            "empty, duplicate or excessive I4 goals")
    data = canonical(queries)
    require(len(data) <= native.MAX_PACKET, "oversized I4 goals")
    with consumer(INPUTS, MODULES, compiler) as (checker, work, stage, isolated):
        module = stage("I4Replay")
        if controls:
            for q in queries:
                bad = dict(q, negative=not q["negative"])
                a1.replay_packet(work, isolated, module, canonical([bad]), "I4 comparison: kernel rejected proof")
        results = a1.replay_packet(work, isolated, module, data)
        audit(queries, results)
        return checker, results


def exercise(compiler):
    """Test both directions and reject the opposite claim with the original data."""
    cases = [(dict(formula=a), dict(formula=b)) for a, b in sorted(POSITIVE | NEGATIVE)]
    narrow = dict(formula="ranges", inputs=[["i128", "-1", "0"]], result=["bool", "0", "1"])
    wide = dict(formula="ranges", inputs=[["i128", str(-(2**127)), "1"]], result=["bool", "1", "1"])
    boundary = dict(formula="ranges", inputs=[["u128", "0", str(2**128 - 1)]] * a5.ARITY,
                    result=["i128", str(-(2**127)), str(2**127 - 1)])
    unit = dict(formula="ranges", inputs=[], result=["()", "0", "0"])
    cases.extend([(boundary, boundary), (unit, unit), (wide, narrow), (narrow, wide), (dict(wide, result=narrow["result"]), wide),
                  (dict(formula="distance"), dict(formula="distance"))])
    queries = [query(trust.digest(canonical([a, b])), a, b) for a, b in cases]
    checker, answers = check(queries, compiler=compiler, controls=True)
    print(f'I4 checked {len(answers)} directions and rejected the opposite claims with checker {checker}.', flush=True)


KEY = ("target", "configuration", "entry")
SCOPE = ("root", "requirement", "semantics", "subject")
LINKS = ("discharged", "open", "exclusions", "axioms")
FIELDS = {*KEY, *SCOPE, *LINKS, "assumptions", "contract", "evidence"}
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:+-]{0,127}")
DECIMAL = re.compile(r"0|-?[1-9][0-9]{0,38}")


def token(value):
    return type(value) is str and TOKEN.fullmatch(value) is not None


def signature(contract):
    require(type(contract) is dict and "formula" in contract, "missing formula")
    if contract["formula"] != "ranges":
        require(set(contract) == {"formula"} and contract["formula"] in NAMES, "unknown formula")
        return ("u8", "u8", "u8")
    require(set(contract) == {"formula", "inputs", "result"} and type(contract["inputs"]) is list
            and len(contract["inputs"]) <= a5.ARITY, "wrong scalar contract")
    bands = [*contract["inputs"], contract["result"]]
    for band in bands:
        require(type(band) is list and len(band) == 3 and band[0] in a5.TYPES and
                all(type(v) is str and DECIMAL.fullmatch(v) for v in band[1:]), "invalid interval")
        lo, hi = a5.bounds(band[0])
        require(lo <= int(band[1]) <= int(band[2]) <= hi, "empty or unrepresentable interval")
    return tuple(band[0] for band in bands)


def inventory(snapshot):
    require(type(snapshot) is dict and set(snapshot) == {"format", "revision", "entries"}
            and snapshot["format"] == FORMAT and token(snapshot["revision"])
            and type(snapshot["entries"]) is list and 0 < len(snapshot["entries"]) <= LIMIT,
            "wrong I4 scope")
    index = {}
    for row in snapshot["entries"]:
        require(type(row) is dict and set(row) == FIELDS and all(token(row[k]) for k in (*KEY, *SCOPE)),
                "invalid I4 entry")
        for k in LINKS:
            labels = row[k]
            require(type(labels) is list and len(labels) <= 32 and all(map(token, labels)), "invalid I4 links")
            evidence.ordered(labels)
        require(not set(row["open"]).intersection(row["discharged"]), "conflicting obligations")
        premises = row["assumptions"]
        require(type(premises) is dict and len(premises) <= 32 and
                all(token(k) and type(v) is str and 0 < len(v) <= 256 and v.strip() == v
                    for k, v in premises.items()), "invalid I4 assumptions")
        require(row["evidence"] is None or trust.identity(row["evidence"]), "invalid evidence identity")
        signature(row["contract"])
        key = tuple(row[k] for k in KEY)
        require(key not in index, "ambiguous I4 entry")
        index[key] = row
    return index


def revision(snapshot):
    return dict(revision=snapshot["revision"], digest=trust.digest(canonical(snapshot)))


def explain(snapshot):
    index = inventory(snapshot)
    report = dict(format=FORMAT, operation="explain", diagnostic_only=True, source=revision(snapshot),
                  entries=[index[key] for key in sorted(index)])
    require(len(canonical(report)) <= evidence.MAX_RECORD, "oversized I4 report")
    return report


def barriers(a, b):
    reasons = [k for k in ("requirement", "semantics", "assumptions", "axioms", "exclusions")
               if a[k] != b[k]]
    if a["open"] or b["open"]:
        reasons.append("open_obligations")
    if not replay.allowed_axioms(a["axioms"]) or not replay.allowed_axioms(b["axioms"]):
        reasons.append("axiom_policy")
    if signature(a["contract"]) != signature(b["contract"]):
        reasons.append("signature")
    return reasons


def counterexample(q, offered):
    if q["offered"] == "ranges":
        def decode(v, band):
            return str(v + a5.bounds(band[0])[0])

        xs = [decode(x, band) for x, band in zip(q["xs"], offered["inputs"], strict=True)]
        outside = any(not int(lo) <= int(x) <= int(hi) for x, (_, lo, hi) in zip(xs, offered["inputs"], strict=True))
        return (dict(inputs=xs, reason="domain") if outside else
                dict(inputs=xs, reason="result", value=decode(q["y"], offered["result"])))
    if q["offered"] == "exactSum":
        return dict(inputs=["254", "2"], reason="domain")
    return dict(inputs=["254", "2"], reason="result", value="0" if q["offered"] == "wrap" else "255")


RELATION = {("proved", "proved"): "equivalent", ("proved", "refuted"): "stronger",
            ("refuted", "proved"): "weaker", ("refuted", "refuted"): "incomparable"}


def compare(before, after, *, checked):
    left, right = inventory(before), inventory(after)
    original, replacement = revision(before), revision(after)
    rows, jobs, bindings = [], [], []
    for key in sorted(left.keys() | right.keys()):
        a, b = left.get(key), right.get(key)
        row = dict(zip(KEY, key, strict=True))
        row.update(before=a, after=b, implication="unproved", reverse="unproved", relation="open", proofs={})
        rows.append(row)
        if a is None or b is None:
            row.update(change_kind="added" if a is None else "removed", reasons=["unmatched_scope"])
            continue
        scope = [{k: v for k, v in r.items() if k != "evidence"} for r in (a, b)]
        reasons = barriers(a, b)
        row.update(scope_changes=_changes(*scope), assumption_changes=_changes(a["assumptions"], b["assumptions"]),
                   change_kind=_change_kind(*scope, [a["evidence"], b["evidence"]], None, None),
                   evidence_changed=a["evidence"] != b["evidence"], reasons=reasons)
        if reasons:
            continue
        for direction, offered, required in (("implication", b, a), ("reverse", a, b)):
            goal = trust.digest(canonical([FORMAT, original, replacement, key, direction]))
            q = query(goal, offered["contract"], required["contract"])
            if q is None:
                reasons.append("no_rule")
                break
            if not checked:
                reasons.append("not_requested")
                break
            jobs.append(q)
            bindings.append((row, direction, offered["contract"]))
    checker = None
    if jobs:
        checker, answers = check(jobs)
        for q, answer, (row, direction, offered) in zip(jobs, answers, bindings, strict=True):
            row[direction] = "refuted" if q["negative"] else "proved"
            row["proofs"][direction] = answer
            if q["negative"]:
                answer["witness"] = counterexample(q, offered)
            row["relation"] = RELATION.get((row["implication"], row["reverse"]), "open")
    states = {r["implication"] for r in rows}
    overall = "refuted" if "refuted" in states else "proved" if states == {"proved"} else "unproved"
    report = dict(format=FORMAT, operation="diff", diagnostic_only=True, before=original, after=replacement,
                  checker=checker, implication=overall, entries=rows)
    require(len(canonical(report)) <= evidence.MAX_RECORD, "oversized I4 report")
    return report


def human(report):
    lines = ["I4 · Contract comparison only · No implementation or release decision"]
    if report["operation"] == "explain":
        lines.append(f"Revision {report['source']['revision']} · {report['source']['digest']}")
    else:
        lines.append(f"{report['after']['revision']} implies {report['before']['revision']} · "
                     f"{report['implication']}")
        lines.append(f"Before {report['before']['digest']} · after {report['after']['digest']}")
        lines.append(f"Implication checker {report['checker']}" if report["checker"]
                     else "No contract implication checks performed.")
    if "history" in report:
        history = report["history"]
        lines.append("Authenticated against supplied pins · contract conformance unproved")
        lines.append(f"Implementation checker {history['checker']} · model {history['model']}")
        for item in history["implementations"]:
            lines.append("  " + json.dumps(item, sort_keys=True))
    for row in report["entries"]:
        lines.append(" · ".join(row[k] for k in KEY))
        if report["operation"] == "explain":
            for field in sorted(FIELDS - set(KEY)):
                lines.append(f"  {field} {json.dumps(row[field], sort_keys=True)}")
            continue
        lines.append(f"  {row['change_kind']} · {row['relation']} · "
                     f"new implies old {row['implication']} · reverse {row['reverse']}")
        for field, change in row.get("scope_changes", {}).items():
            lines.append(f"  {field} {json.dumps(change['before'])} → {json.dumps(change['after'])}")
        if row["before"] is None or row["after"] is None:
            lines.append("  " + json.dumps(row["before"] or row["after"], sort_keys=True))
        if row.get("evidence_changed"):
            lines.append(f"  Evidence {row['before']['evidence']} → {row['after']['evidence']}")
        if row["reasons"]:
            lines.append("  Open · " + ", ".join(row["reasons"]))
        for direction, proof in row["proofs"].items():
            lines.append(f"  {direction} {proof['key']} · axioms {proof['axioms']}")
            if "witness" in proof:
                lines.append(f"  {direction} counterexample {json.dumps(proof['witness'])}")
    return "\n".join(lines)


EXAMPLES = ("profiles/i4/before.json", "profiles/i4/after.json")


def check_interface(root, call):
    """Exercise the real offline command in the producer-free checkout."""
    from tools.benchmark import phase

    native.copy_inputs(root, [k for k in (*INPUTS, *EXAMPLES) if k not in native.CONSUMER_INPUTS])
    with phase("i4.matrix", entries=5):
        data = call("diff", *EXAMPLES, "--check-implication")
    report = json.loads(data)
    require(canonical(report) == data and report["format"] == FORMAT and report["operation"] == "diff"
            and report["diagnostic_only"] is True and report["implication"] == "refuted"
            and trust.identity(report["checker"]) and "disposition" not in report, "incorrect I4 comparison")
    rows = report["entries"]
    require([(r["configuration"], r["relation"]) for r in rows] ==
            [("A2", "equivalent"), ("A3", "stronger"), ("F1", "incomparable"),
             ("F2", "equivalent"), ("F3", "weaker")], "incorrect I4 target results")
    proofs = [r["proofs"][k] for r in rows for k in ("implication", "reverse")]
    require(len({p["key"] for p in proofs}) == len(proofs) and
            all(replay.allowed_axioms(p["axioms"]) for p in proofs), "I4 evidence pooling")
    require(rows[2]["proofs"]["implication"]["witness"] ==
            dict(inputs=["254", "2"], reason="result", value="0")
            and rows[4]["proofs"]["implication"]["witness"] ==
            dict(inputs=["-10", "0"], reason="domain"), "wrong I4 witness")
    print("I4 checked five configurations across two targets without the producer.", flush=True)
