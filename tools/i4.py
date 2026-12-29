"""I4 contract revision comparisons. Diagnostic only, with optional fresh kernel checks."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, a5, evidence, native, replay, storage, trust
from tools.evidence import canonical
from tools.repository import require

FORMAT = "linura-verify.guarantees/v1"
LIMIT = 32
MODULES = (*a1.BASE, "ProofReplay", "SourceClaims", "A2Contracts", "A3Composition",
           "A3Distance", "F1", "F1Artifact", "I4")
INPUTS = (*native.DRIVER_INPUTS, *native.SOURCE_CHECKER, "tools/i4.py", "tools/a1.py", "tools/a2.py",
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


def check(queries, *, compiler=None, controls=False):
    require(0 < len(queries) <= 2 * LIMIT and len({q["key"] for q in queries}) == len(queries),
            "empty, duplicate or excessive I4 goals")
    data = canonical(queries)
    require(len(data) <= native.MAX_PACKET, "oversized I4 goals")
    with TemporaryDirectory(prefix="linura-compare-") as folder:
        out = Path(folder).resolve()
        staged, work = out / "source", out / "consumer"
        native.copy_inputs(staged, INPUTS)
        checker = replay.identity({name: (staged / name).read_bytes() for name in INPUTS})
        if compiler is None:
            version, digest, archive = native.lean_pin()
            compiler = native.extract_lean(out, version, digest, archive)
            native.check_version(compiler, f"Lean (version {version},", {"PATH": "/usr/bin:/bin"}, out)
        work.mkdir()
        stage, build, isolated, _ = native.lean_tools(compiler, staged / "lean", work)
        for module in MODULES:
            build(module)
        module = stage("I4Replay")
        if controls:
            for q in queries:
                bad = dict(q, negative=not q["negative"])
                a1.replay_packet(work, isolated, module, canonical([bad]), "I4 comparison: kernel rejected proof")
        results = a1.replay_packet(work, isolated, module, data)
        audit(queries, results)
        native.check_snapshot(staged, INPUTS)
        return checker, results


def exercise(compiler):
    """Test both directions and reject the opposite claim with the original data."""
    cases = [(dict(formula=a), dict(formula=b)) for a, b in sorted(POSITIVE | NEGATIVE)]
    narrow = dict(formula="ranges", inputs=[["i128", "-1", "0"]], result=["bool", "0", "1"])
    wide = dict(formula="ranges", inputs=[["i128", str(-(2**127)), "1"]], result=["bool", "1", "1"])
    cases.extend([(wide, narrow), (narrow, wide), (dict(wide, result=narrow["result"]), wide),
                  (dict(formula="distance"), dict(formula="distance"))])
    queries = [query(trust.digest(canonical([a, b])), a, b) for a, b in cases]
    checker, answers = check(queries, compiler=compiler, controls=True)
    print(f'I4 checked {len(answers)} directions and rejected their inverses with checker {checker}.', flush=True)
