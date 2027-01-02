"""Cross-check an S4 simulation plan against G1 withdrawal and independent R0 inputs."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import evidence, native, platform_checks, release_coverage, replay, reproduction  # noqa: E402
from tools import repository, storage, trust, verification  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402
from tools.reproduction import fingerprint  # noqa: E402

FORMAT = "linura-verify.release-guard-report/v1"
SOURCE = "lean/Workgroup.lean"


def configurations(source, inventory, r0_plan, packet):
    """Derive the two supported G1 configurations and their distinct Q13 and Q20 projections."""
    inputs = platform_checks.inputs(native.ROOT)
    require(source == inputs[SOURCE] and trust.identity(r0_plan) and trust.identity(packet),
            "different G1 source or invalid R0 pins")
    details, (first, transitions, cold) = platform_checks.corpus(replay.identity(inputs))
    history, outputs = first[0]["history"], first[1][0]
    require(cold[0]["history"] == history[::-1] and cold[1][0] == outputs[::-1],
            "changed G1 historical observation")
    baseline = {request["scope"]: value for request, value in zip(history, outputs, strict=True)}
    require(len(baseline) == len(history) and baseline.keys() == details["scopes"].keys(),
            "incomplete G1 histories")
    result = {}
    for (label, trial), recorded, pair in zip(platform_checks.controls(history),
                                             transitions[0]["trials"], transitions[1][1], strict=True):
        require(canonical(trial) == canonical(recorded), "changed G1 trial")
        if label != "two-slots":
            continue
        request = trial["request"]
        scope = request["scope"]
        platform = details["scopes"][scope]
        context = platform["context"]
        before, after = pair
        require(context["inventory"] == inventory and request["action"] == "simulate"
                and before is not None and canonical(before) == canonical(baseline[scope])
                and canonical(after) == canonical(before if context["slots"] == 2 else None),
                "incorrect withdrawal result")
        configuration = context["configuration"]
        require(configuration not in result, "duplicate G1 configuration")
        pins = dict(profile=context["profile"], target=context["target"], checker=context["checker"],
                    toolchain=fingerprint(context["toolchain"]), artifact=trust.digest(source),
                    configuration=configuration, plan=fingerprint(dict(scope=scope, corpus=details["corpus"],
                                                                      r0_plan=r0_plan, packet=packet)))
        observations = dict(Q13=fingerprint(dict(request=request, historical=before)),
                            Q20=fingerprint(dict(trial=trial, answers=pair)))
        result[configuration] = dict(pins=pins, observations=observations, platform_scope=scope,
                                     slots=context["slots"], action="simulate", withheld=after is None)
    require(len(result) == len(baseline) and {r["slots"] for r in result.values()} == {2, 3},
            "incomplete withdrawal matrix")
    return result


def bind(plan, revision, matrix):
    """Every selected environment and policy needs both configurations on the same revision."""
    groups, rows = {}, []
    for item in plan["scopes"]:
        context = item["context"]
        case = matrix.get(context["configuration"])
        require(case and context["revision"] == revision and revision != "0"*len(revision)
                and all(context[key] == value for key, value in case["pins"].items()),
                "wrong release context")
        for label, value in case["observations"].items():
            require(item["controls"][label]["result"] == trust.digest(value.encode("ascii")),
                    "plan disagrees with G1 control")
        group = groups.setdefault((context["environment"], context["policy"]), set())
        require(context["configuration"] not in group, "duplicate platform scope")
        group.add(context["configuration"])
        rows.append(dict(scope=release_coverage.scope_id(context),
                         **{key: case[key] for key in ("platform_scope", "slots", "action", "withheld")}))
    require(groups and all(group == matrix.keys() for group in groups.values()), "split platform matrix")
    return sorted(rows, key=lambda row: row["scope"])


def inspect(plan, observations, evidence_path, before, after, packet, *, revision, source, inventory,
            expect_plan, expect_r0_plan, expect_packet):
    """Compare complete reports. Never accept a caller's summary of counts, gates or decisions."""
    coverage = release_coverage.inspect(plan, observations, evidence_path, expect_plan=expect_plan)
    # Retain exactly the plan validated by the coverage reader, even if the file changed.
    selected = trust.read_record(plan, evidence.MAX_RECORD, "release plan")
    require(fingerprint(selected) == expect_plan and coverage["inventory"] == inventory, "changed plan or inventory")
    source_bytes = storage.read_regular(Path(source).absolute(), native.MAX_PACKET, "G1 source")
    matrix = configurations(source_bytes, inventory, expect_r0_plan, expect_packet)
    platform = bind(selected, revision, matrix)
    data = storage.read_regular(Path(packet).absolute(), native.MAX_PACKET, "R0 packet")
    # This compares a profile before and after a change on the same host.
    unrelated = reproduction.compare_snapshots(
        verification.inspect_snapshot(before), verification.inspect_snapshot(after),
        data, expect_plan=expect_r0_plan, expect_packet=expect_packet)
    require(coverage["qualification"] == unrelated["qualification"] == "INCONCLUSIVE"
            and coverage["diagnostic_only"] is True and unrelated["diagnostic_only"] is True,
            "unsupported release diagnostics")
    # A retained pin identifies only the bytes read. Recheck every input
    # after composition and before returning the combined observation.
    for path, digest in ((source, trust.digest(source_bytes)), (packet, expect_packet),
                         (plan, expect_plan), (observations, coverage["observations"]),
                         (evidence_path, coverage["evidence"]),
                         (before, unrelated["first"]["report"]), (after, unrelated["second"]["report"])):
        live = storage.read_regular(Path(path).absolute(), evidence.MAX_RECORD, "release input")
        require(0 < len(live) <= evidence.MAX_RECORD and trust.digest(live) == digest, "changed release input")
    checker = replay.identity(platform_checks.inputs(native.ROOT))
    toolchain = fingerprint(native.lean_pin()[:2])
    require(release_coverage.inventory()[0] == inventory and all(
            row["pins"]["checker"] == checker and row["pins"]["toolchain"] == toolchain
            for row in matrix.values()),
            "changed release matrix")
    return dict(format=FORMAT, diagnostic_only=True, ready=False, qualification="INCONCLUSIVE",
                revision=revision, source=trust.digest(source_bytes), inventory=inventory,
                gates={gate: "pending" for gate in repository.RELEASE_GATES},
                coverage=coverage, platform=platform, unrelated=unrelated)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="S4.2 uses Q01–Q21 and validation gates V1–V7. Keep the original "
                                            "name in each v1 gate field. The report cannot qualify a release.")
    for name in ("plan", "observations", "evidence_path", "before", "after", "packet"):
        parser.add_argument(name, type=Path)
    for name in ("revision", "source", "inventory", "expect-plan", "expect-r0-plan", "expect-packet"):
        parser.add_argument("--" + name, action="append", required=True)
    args = vars(parser.parse_args(argv))
    for key, value in args.items():
        if isinstance(value, list):
            if len(value) != 1:
                parser.error("supply each consumer input once")
            args[key] = value[0]
    try:
        report = inspect(**args)
    except (OSError, ValueError, RecursionError, RuntimeError):
        parser.exit(2, "Incomplete or inconsistent release inputs. No snapshot issued.\n")
    sys.stdout.buffer.write(canonical(report))
    return 5


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
