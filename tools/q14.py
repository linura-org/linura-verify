"""Q14 differential experiment on disposable R0 inputs, run only by make check."""

from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import multiprocessing
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from tools import benchmark, native, replay, scaling, source_decision
from tools.benchmark import phase
from tools.evidence import canonical
from tools.incremental import Fact, Refusal, Trial
from tools.repository import require

ROOTS = frozenset(("M0", *native.ENTRIES))
INPUTS = ("proofs.json", *native.SOURCE_CONTRACTS, *(f"{name}.rs" for name in native.ENTRIES),
          *(f"{module}.lean" for module in (*native.CONSUMER, *native.SOURCE_MODULES)),
          *(f"{module}.olean" for module in (*native.CONSUMER[:-1], *native.SOURCE_MODULES[:-1])))


def premises(inputs, packet, plans):
    """R0 case revision 1 has an ordered list of byte triples per function.

    Split only that list. Retain the complete remaining context, including
    both sources and the alternate model used in substitution checks.
    """
    context = dict(inputs)
    del context["source-cases.json"]
    facts = {
        "M0": Fact(context["M0"], (("evidence", "packet"),)),
        "packet": Fact(sha256(packet).digest()),
        "R0": Fact(canonical(["Q14/v1", native.HOST, replay.identity(context)]), (("model", "M0"),)),
    }
    for entry, plan in plans.items():
        edges = [("context", "R0")]
        for position, (x, y, z) in enumerate(plan["statements"]["F"]["cases"]):
            pair = f"pair/{x}/{y}"
            facts[pair] = Fact(bytes([x, y]))
            clause = f"{entry}/{x}/{y}"
            facts[clause] = Fact(bytes([z]), (("arguments", pair),))
            edges.append((f"clause/{position}", clause))
        request = dict(plan["request"])
        # The joint subject and case contract are reconstructed above. The
        # consumer binds them again in the full request after kernel replay.
        del request["semantics"], request["contract"]
        facts[entry] = Fact(canonical(request), tuple(edges))
    return facts


def exercise(root, work, packet, policy, build, checked):
    from tools import impact, trust_path_checks

    trust_path_checks.exercise(work, packet, policy, checked)
    checker = native.source_checker(root, policy)
    trial = Trial()
    trials, previous = {}, {}
    entries = native.ENTRIES
    require(checked.source == root / "lean" and checked.work == work and checked.packet == packet,
            "wrong Q14 checker context")

    def step(label, cases, expected, *, revoke=(), reason=None, interrupt=False):
        nonlocal previous
        raw = canonical(dict(revision=1, **cases))
        for directory in (work, root / "contracts"):
            (directory / "source-cases.json").write_bytes(raw)
        inputs = native.source_inputs(root, work, work, work, policy, build)
        identity = replay.identity(inputs)
        plans = source_decision.plan(root, build, identity, checker, native.HOST, entries)
        graph = premises(inputs, packet, plans)
        run = Replay(checked, policy, build, checker, plans, identity, interrupt)
        calls = []
        case = "q14." + label.replace(" ", "_")
        subject = sha256(canonical(plans)).hexdigest()

        def control(pending, rows):
            calls.append([])
            return run(pending, rows, calls[-1])

        serial = bool(interrupt or reason or revoke)
        overlap = not serial and parallel()
        with phase(case, plans=subject, facts=len(graph), edges=sum(len(f.edges) for f in graph.values()),
                   packet=sha256(packet).hexdigest(), workers=2 if overlap else 1) as details:
            try:
                if serial:
                    observed = trial.compare(graph, ROOTS, control, revoked=revoke)
                else:
                    observed = paired(trial, graph, run, calls, case, subject, overlap=overlap)
            except TimeoutError as exc:
                if not interrupt:
                    raise
                require(str(exc) == "Q14 interrupted before source replay"
                        and calls == [["M0"]] and trial.index is None, "unexpected interruption")
                details.update(control="interrupted", calls=calls)
                print("Q14 interruption after M0 withheld both source decisions.", flush=True)
                return
            details.update(control=observed.get("reason", "agreement"), calls=calls)
        require(not interrupt and (calls == [] if revoke else
                len(calls) == 2 and sorted(calls[0]) == sorted(expected) and calls[1] == ["M0", *entries]),
                f"unexpected Q14 kernel calls for {label}")
        wanted = dict(rechecked=sorted(expected), reused=sorted(ROOTS - set(expected)), refused=[])
        if revoke:
            wanted.update(reused=[], refused=sorted(entries), reason="REVOKED")
        elif reason:
            wanted.update(refused=["remaining"], reason=reason)
        print("Q14 " + json.dumps(dict(change=label, expected=wanted, observed=observed), sort_keys=True), flush=True)
        require(all(observed[k] == v for k, v in wanted.items()), f"unexpected Q14 work for {label}")
        # A missing or corrupt index forces complete replay with no reusable generation.
        prior = {} if label in ("missing index", "incomplete index") else previous
        selected = observed["refused" if revoke else "rechecked"]
        row = impact.claim(prior, graph, ROOTS, revoke, selected)
        details["impact"] = impact.digest(row)
        name = case.removeprefix("q14.")
        require(name not in trials, "duplicate Q14 impact")
        trials[name] = subject, row
        previous = {} if revoke or reason else graph

    # The last row imports the same argument pair into two different specifications.
    cases = dict(credit=[[0, 0, 0], [255, 255, 255]], remaining=[[5, 2, 3], [255, 255, 0]])
    step("interrupted", cases, ROOTS, interrupt=True)
    step("baseline", cases, ROOTS)
    cases["remaining"][0] = [6, 2, 4]
    step("private", cases, {"remaining"})
    for rows in cases.values():
        rows[-1][0] = 254
    step("shared", cases, entries)
    cases["credit"][-1][0] = 253
    step("redirect", cases, {"credit"})
    cases["remaining"].pop()
    step("remove", cases, {"remaining"})
    trial.index = None
    step("missing index", cases, ROOTS)
    trial.index["R0"].clear()
    step("incomplete index", cases, ROOTS)
    step("unchanged", cases, set())
    # Change only a shared dependency. Both caller records and all edges
    # stay identical. Restoring the prior bytes cannot undo a local denial.
    contracts = [directory / "arithmetic-v1.json" for directory in (work, root / "contracts")]
    original = contracts[0].read_bytes()
    for path in contracts:
        path.write_bytes(original + b"\n")
    step("shared context", cases, entries)
    step("revoked", cases, set(), revoke={"R0"})
    for path in contracts:
        path.write_bytes(original)
    step("restore bytes", cases, set(), revoke={"R0"})
    step("denial lifted", cases, ROOTS)
    cases["remaining"][0][2] = 5
    step("false result", cases, {"remaining"}, reason="UNPROVED_CLAUSE")

    impact.exercise(checked.compiler, work.parent, trials)
    scaling.exercise(phase)


def parallel():
    """This experiment runs after diagnostic workers join. Never nest another pool."""
    from tools.suite import workers

    return workers() >= 2 and multiprocessing.parent_process() is None


def copy_workspace(staged, work):
    """Snapshot the already compiled consumer without inheriting mutable results."""
    for name in INPUTS:
        path = staged / name
        require(path.resolve() == path and path.is_file(), "invalid Q14 input")
        shutil.copyfile(path, work / name)


@dataclass(frozen=True)
class Replay:
    context: native.PacketCheck
    policy: str
    build: dict
    checker: str
    plans: dict
    subject: str
    interrupt: bool

    def __call__(self, pending, rows, calls):
        root = self.context.source.parent
        packet = self.context.packet
        with TemporaryDirectory(dir=self.context.work.parent) as directory:
            work = Path(directory)
            copy_workspace(self.context.work, work)
            require(native.read_packet(work / "proofs.json") == packet
                    and native.model_policy(native.ROOT, work) == self.policy
                    and native.source_identity(root, work, work, work, self.policy, self.build) == self.subject,
                    "changed Q14 replay inputs")
            checked = replace(self.context, work=work)
            if "M0" in pending:
                calls.append("M0")
                checked("CheckPacket")
                rows["M0"] = canonical(replay.read_inventory(work))
            model = json.loads(rows["M0"])
            safety = replay.reconcile(model, packet, self.policy, native.ROOT / "target/quarantine")
            if self.interrupt:
                raise TimeoutError("Q14 interrupted before source replay")
            selected = tuple(entry for entry in native.ENTRIES if entry in pending)
            if selected:
                calls.extend(selected)
                try:
                    checked("SourceReplay", selected)
                except ValueError as exc:
                    if "unproved remaining clause at (6, 2)" in str(exc):
                        raise Refusal("remaining", "UNPROVED_CLAUSE") from exc
                    raise
                inventory = replay.read_inventory(work)
                require(type(inventory) is list and len(inventory) == len(selected), "partial Q14 inventory")
                for entry, row in zip(selected, inventory, strict=True):
                    rows[entry] = canonical(row)
            report = native.bind_source_rows(work, packet, self.policy, self.build,
                                             [json.loads(rows[e]) for e in native.ENTRIES])
            results = source_decision.complete(root, self.plans, packet, report,
                                               self.checker, native.HOST, native.ENTRIES)
            return rows, canonical(dict(model=model, safety=safety, plans=self.plans, report=report, results=results))


def _full(run):
    calls = []
    result = run(("M0", *native.ENTRIES), {}, calls)
    return result, calls


def paired(trial, graph, run, calls, case, subject, *, overlap):
    """Start the clean traversal only after the trial has authorized evaluation."""
    future = None
    with (ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
          if overlap else nullcontext()) as pool:

        def evaluate(pending, rows):
            nonlocal future
            if future is not None:
                require(frozenset(pending) == ROOTS and not rows, "wrong Q14 oracle selection")
                result, trace = benchmark.join_child(case + ".full", future.result())
                calls.append(trace)
                return result
            if pool is not None:
                details = dict(plans=subject, selected=sorted(ROOTS), reused=[])
                future = pool.submit(benchmark.measure_child, case + ".full", details, _full, run)
            mode = "full" if calls else "selective"
            calls.append([])
            with phase(f"{case}.{mode}", plans=subject, selected=sorted(pending), reused=sorted(rows)):
                return run(pending, rows, calls[-1])

        return trial.compare(graph, ROOTS, evaluate)
