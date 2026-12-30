"""Fresh, diagnostic conformance checks for pinned A5 and F3 range contracts."""

import json
from math import prod

from tools import a1, a5, i4, i5, replay, trust
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

INPUTS = (*i5.INPUTS, "tools/i6.py", "lean/I6.lean", "lean/I6Replay.lean")
MODULES = tuple(dict.fromkeys((*i4.MODULES, *i5.MODULES, "I6")))
FORMAT = "linura-verify.range-conformance/v1"
LIMIT = 32
BATCH = 4


def unsupported(row):
    contract = row["contract"]
    if contract["formula"] != "ranges" or row["semantics"] != "pure-scalar/v1":
        return "unsupported_contract"
    if (row["assumptions"] or row["open"] or row["discharged"]
            or row["exclusions"] != ["native"] or row["axioms"] != ["propext"]):
        return "unsupported_premises"
    if prod(int(hi) - int(lo) + 1 for _, lo, hi in contract["inputs"]) > LIMIT:
        return "domain_limit"
    return None


def witness(data, contract):
    require(type(data) is list and len(data) == 2, "wrong I6 witness")
    xs, outcome = data
    require(type(xs) is list and type(outcome) is list and all(type(n) is int and n >= 0 for n in xs + outcome),
            "invalid I6 ranks")
    inputs = []
    for x, (ty, lo, hi) in zip(xs, contract["inputs"], strict=True):
        value = x + a5.bounds(ty)[0]
        require(int(lo) <= value <= int(hi), "I6 input outside domain")
        inputs.append(str(value))
    if outcome in ([1], [2]):
        return dict(inputs=inputs, reason="overflow" if outcome == [1] else "underflow")
    require(len(outcome) == 2 and outcome[0] == 0, "wrong I6 result")
    ty, lo, hi = contract["result"]
    first, last = a5.bounds(ty)
    result = first + outcome[1]
    require(result <= last and not int(lo) <= result <= int(hi), "invalid I6 counterexample")
    return dict(inputs=inputs, reason="result", value=str(result))


def audit(query, row, contract):
    require(type(row) is dict and set(row) == {"key", "axioms", "witness"} and row["key"] == query["key"]
            and replay.allowed_axioms(row["axioms"]), "wrong I6 proof identity or policy")
    result = dict(key=row["key"], axioms=row["axioms"], status="proved")
    if row["witness"] is not None:
        result.update(status="refuted", witness=witness(row["witness"], contract))
    return result


class Review:
    def __init__(self, before, after):
        self.pins = [i4.revision(before), i4.revision(after)]
        self.index = {"before": i4.inventory(before), "after": i4.inventory(after)}

    def check(self, work, isolated, scope, rows):
        statements = self.index[scope["side"]]
        positions = {row[0]: i for i, row in enumerate(rows)}
        require(len(positions) == len(rows), "ambiguous I6 table")
        results, pending = [], []
        for entry in scope["roots"]:
            row = statements[scope["target"], scope["configuration"], entry]
            require(row["subject"] == scope["subject"] and entry in positions, "wrong I6 subject")
            result = dict(entry=entry)
            results.append(result)
            reason = unsupported(row)
            if reason:
                result.update(status="unproved", reason=reason)
                continue
            contract = row["contract"]
            key = trust.digest(canonical([FORMAT, self.pins, scope, entry]))
            bands = i4.query(key, contract, contract)
            *args, ret = i4.signature(contract)
            signature = [a5.TYPES.index(ty) for ty in (ret, *args)]
            query = dict(key=key, entry=entry, index=positions[entry], signature=signature,
                         inputs=bands["inputs"], result=bands["result"], stack=scope["image"] is not None)
            pending.append((query, contract, result))

        # Bound worker inventories even for 32-argument, 128-bit counterexamples.
        for start in range(0, len(pending), BATCH):
            batch = pending[start:start + BATCH]
            data = canonical([q for q, _, _ in batch])
            answers = a1.replay_packet(work, isolated, "I6Replay.lean", data)
            require(type(answers) is list and len(answers) == len(batch), "incomplete I6 inventory")
            for (query, contract, item), answer in zip(batch, answers, strict=True):
                item.update(audit(query, answer, contract))
        return results

    def overall(self, audits):
        seen, states = set(), set()
        for item in audits:
            for check in item["checks"]:
                slot = item["side"], item["target"], item["configuration"], check["entry"]
                require(slot not in seen, "duplicate I6 goal")
                seen.add(slot)
                states.add(check["status"])
        require(seen == {(side, *key) for side, index in self.index.items() for key in index}, "missing I6 goals")
        return "refuted" if "refuted" in states else "proved" if states == {"proved"} else "unproved"


def mapping(run, folder):
    """Compile only reviewed example literals. Historical input stays data."""
    from examples.history import source

    cases = 0
    for body, low, delta in (("x", -10, 0), ("x + 0i16", -20, 0), ("x + 1i16", -20, 1)):
        data = source(body)
        ops = [[1, 0]] if body == "x" else [[1, 0], [0, 5, 0, delta], [2]]
        require(a5.extract({"lib.rs": data}, ["echo"])["program"] == [["echo", [5, 5], ops]],
                "I6 example extraction drift")
        lines = [data.decode("ascii"), f'fn main() {{ for x in {low}i16..=10 {{ println!("{{}}", echo(x)); }} }}']
        expected = "".join(f"{n + delta}\n" for n in range(low, 11)).encode("ascii")
        for actual in a1.rust_outputs(run, folder, lines, len(expected)):
            require(actual == expected, "I6 example source mapping changed")
        cases += 11 - low
    require(cases == 83, "incomplete I6 corpus")


def controls(consumer, root, left):
    """Cover both arithmetic faults, nullary calls, signed ranks and multiple replay batches."""
    source = b"""pub fn add(x:u8, y:u8)->u8{x + y}
pub fn borrow(x:u8)->u8{x - 1u8}
pub fn small()->u8{add(1u8, 2u8)}
pub fn check(x:i128, y:bool)->i128{if y {x} else {-2i128}}
pub fn unit()->(){()}"""
    store = root / "objects"
    subject = i5.capture(store, {"lib.rs": source})
    byte = ["u8", "0", "255"]
    signed = ["i128", "-2", "1"]
    cases = [("add", [["u8", "253", "254"], ["u8", "1", "2"]], byte),
             ("borrow", [["u8", "0", "1"]], byte),
             ("check", [signed, ["bool", "0", "1"]], signed),
             ("small", [], ["u8", "3", "3"]), ("unit", [], ["()", "0", "0"])]
    entries = [dict(left["entries"][0], subject=subject, entry=name, root=name, requirement=name,
                    contract=dict(formula="ranges", inputs=inputs, result=result)) for name, inputs, result in cases]
    right = dict(left, revision="controls", entries=entries)
    expected, jobs = i5.freeze(left, right, objects=store, expect_before=i4.revision(left)["digest"],
                               expect_after=i4.revision(right)["digest"])
    history = i5.replay_jobs(consumer, expected, jobs, Review(left, right))
    rows = history["implementations"][-1]["checks"]
    require([r["entry"] for r in rows] == [name for name, _, _ in cases]
            and [r["status"] for r in rows] == ["refuted"] * 2 + ["proved"] * 3
            and rows[0]["witness"] == dict(inputs=["254", "2"], reason="overflow")
            and rows[1]["witness"] == dict(inputs=["0"], reason="underflow"), "incorrect I6 fault handling")


def exercise(compiler, run, out):
    """Check both declarations even when the replacement implementation fails."""
    from examples.history import example
    from tools import i7

    directory = out / "conformance"
    directory.mkdir(mode=0o700)
    with phase("i6.mapping", programs=3, cases=83):
        mapping(run, directory)
    with i4.consumer((*INPUTS, *i7.EXTRA), (*MODULES, "I7", "I7Tests"), compiler) as consumer:
        _, work, stage, isolated = consumer
        module = stage("I4Replay")
        with phase("i6.conformance", histories=2, proved=6, refuted=2):
            for increment in (False, True):
                root = directory / ("increment" if increment else "identity")
                root.mkdir(mode=0o700)
                a, b = example(root, increment=increment)
                left, right = (json.loads((root / (side + ".json")).read_bytes()) for side in ("before", "after"))
                expected, jobs = i5.freeze(left, right, objects=root / "objects", expect_before=a, expect_after=b)
                review = Review(left, right)
                history = i5.replay_jobs(consumer, expected, jobs, review)
                checks = [check for item in history["implementations"] for check in item["checks"]]
                state = "refuted" if increment else "proved"
                require(history["conformance"] == state and len({c["key"] for c in checks}) == 4 and
                        [c["status"] for c in checks] == ["proved", "proved", state, state], "wrong I6 results")
                if increment:
                    require(all(c["witness"] == dict(inputs=["10"], reason="result", value="11") for c in checks[2:]),
                            "I6 lost the upper endpoint")
                queries = [i4.query(trust.digest(canonical([i4.FORMAT, *review.pins, key, "implication"])),
                                    new["contract"], review.index["before"][key]["contract"])
                           for key, new in review.index["after"].items()]
                require(len(queries) == 2 and not any(q["negative"] for q in queries), "weakened I6 declaration")
                i4.audit(queries, a1.replay_packet(work, isolated, module, canonical(queries)))
        with phase("i6.controls", entries=5):
            controls(consumer, root, left)
        i7.exercise(consumer)
    print("I6 proved six ranges and refuted both repinned increments at 10.", flush=True)
