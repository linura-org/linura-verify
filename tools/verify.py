"""Inspect and replay R0 or compare multi-target contract revisions offline."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import evidence, native, r0, storage, trust, verification  # noqa: E402


OPERATIONS = ("plan", "replay", "explain", "diff", "qualify", "activate", "migrate", "evaluate")


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            raise argparse.ArgumentError(self, "supply a single value")
        setattr(namespace, self.dest, values)


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name in OPERATIONS:
        command = commands.add_parser(name, help=getattr(verification, name).__doc__, allow_abbrev=False)
        if name == "qualify":
            command.description = ("S4.2 reports pending Q01–Q21 cases and validation gates V1–V7. "
                                   "JSON retains the original gate names. This cannot authorize release.")
        command.add_argument("--json", action="store_true", help="emit one JSON report on standard output")
        if name in ("activate", "migrate", "evaluate"):
            command.add_argument("--trust", type=Path, action=Once, required=True, help="private policy directory")
            if name == "activate":
                command.add_argument("--policy", type=Path, action=Once, required=True)
                command.add_argument("--previous-epoch", type=int, action=Once, required=True)
            else:
                command.add_argument("--from-store", type=Path, action=Once, required=True)
                if name == "evaluate":
                    command.add_argument("--action", choices=("evaluate",), action=Once, required=True)
        elif name in ("replay", "qualify"):
            source = command.add_mutually_exclusive_group()
            source.add_argument("--packet", type=Path, action=Once, help="local reviewed M0 proof packet")
            source.add_argument("--from-store", type=Path, action=Once, help="recheck a stored replay and packet")
            if name == "replay":
                command.add_argument("--store", type=Path, action=Once, help="save evidence in a private directory")
            command.add_argument("--expect-plan", type=Path, action=Once, dest="expected_plan",
                                 help="require an exact match with this consumer's saved plan")
        elif name == "explain":
            command.add_argument("path", type=Path)
            command.add_argument("--policy", type=Path, action=Once, help="inspect a supplied R0 policy snapshot")
        elif name == "diff":
            command.add_argument("before", type=Path)
            command.add_argument("after", type=Path)
            command.add_argument("--objects", type=Path, action=Once, help="private I5 implementation store")
            for side in ("before", "after"):
                command.add_argument("--" + side + "-policy", type=Path, action=Once,
                                     help="paired R0 policy snapshot for diagnostic comparison")
                command.add_argument("--expect-" + side, action=Once, help="consumer-pinned SHA-256 of the " + side + " matrix")
            command.add_argument("--check-conformance", action="store_true",
                                 help="check I6 ranges against both pinned historical implementations")
            command.add_argument("--check-implication", action="store_true",
                                 help="check both directions of I4 contracts in the offline Lean kernel")
    return vars(parser.parse_args(argv))


def _trust_lines(report):
    paths = report["trust_paths"]
    yield "Historical trust paths · no current policy or time check"
    if report["operation"] == "explain":
        policy = paths["facts"]["policy"]["meaning"]
        if policy:
            yield f"  Supplied policy {policy['digest']} · epoch {policy['epoch']} · " \
                  f"window [{policy['valid_from']}, {policy['expires']})"
        else:
            yield "  No policy snapshot supplied."
        for root, uses in paths["uses"].items():
            for row in uses:
                fact = paths["facts"][row["fact"]]
                if not fact["edges"]:
                    path = " → ".join([root, *row["path"]])
                    yield f"  {path} · {row['fact']} · {fact['state']}"
    else:
        for name, change in paths["changes"].items():
            yield f"  {name} · {', '.join(change['reasons'])}"
            for side in ("before", "after"):
                value = change[side]
                if name == "policy" and value and value["meaning"]:
                    policy = value["meaning"]
                    yield f"    {side} epoch {policy['epoch']} · " \
                          f"window [{policy['valid_from']}, {policy['expires']}) · revoked {policy['revoked']}"
                for root, uses in paths[side].items():
                    for row in uses:
                        if row["fact"] == name:
                            path = " → ".join([root, *row["path"]])
                            yield f"    {side} · {path} · {value['state']}"


def human(report):
    operation = report["operation"]
    if operation == "error":
        entry = f" in {report['entry']}.rs" if "entry" in report else ""
        where = f"{entry} at byte {report['offset']} ({report['detail']})" if "offset" in report else ""
        return f"{report['reason']}{where}. No decision was issued."
    if operation in ("explain", "diff") and report["format"] != verification.FORMAT:
        from tools import i4
        history = report.get("history")
        if history and "checks" in history["implementations"][0]:
            comparison = i4.human({k: v for k, v in report.items() if k != "history"})
            lines = [comparison, f"I6 · Authenticated against supplied pins · ranges {history['conformance']}",
                     f"Implementation checker {history['checker']} · model {history['model']}"]
            return "\n".join(lines + [json.dumps(row, sort_keys=True) for row in history["implementations"]])
        return i4.human(report)
    lines = [f"R0 · {operation} · experimental · {native.HOST}"]
    if operation == "replay":
        lines.append("Proof check only. Use evaluate to check the active policy.")
    if operation in ("plan", "replay"):
        for entry, item in report["plans"].items():
            rows = item["graph"]["nodes"]
            labels = ", ".join(node["claim"] for node in rows)
            status = "PLANNED"
            if operation == "replay":
                result = report["evaluations"][entry]
                status = result["decision"]["disposition"]
                lines.append(f"{entry} proof packet {result['audit']['packet']}")
            lines.append(f"{entry} {status} · {labels} · required cases {item['statements']['F']['cases']}")
    elif operation == "explain":
        lines.append(f"Recorded {report['source']} only. No fresh replay.")
        lines.append("Local R0 requirements for interpreted source. Compiler, binary and deployment are outside scope.")
        lines.append(f"Plan {report['plan']}")
        if "checker" in report:
            lines.append(f"Checker {report['checker']}")
        for entry, item in report["entries"].items():
            scope = item["guarantee"]
            lines.append(f"{entry} · {scope['root']} · {scope['spec']} · {scope['direction']}")
            lines.append(f"  All byte pairs · {scope['requirement']}")
            layers = scope["layers"]
            for status in ("required", "assumed", "excluded", "outside"):
                lines.append(f"  {status} · " + ", ".join(k for k in r0.LAYERS if layers[k] == status))
            lines.append(f"  Required cases {item['cases']}")
            lines.append(f"  Branch witnesses · then {scope['witnesses']['then']} · else {scope['witnesses']['else']}")
            if "root" in item:
                for key, value in sorted(item["assumptions"].items()):
                    lines.append(f"  {key} · {json.dumps(value)}")
                lines.append(f"  Recorded axioms {item['root']['axioms']} · packet {item['packet']}")
            for row in item["claims"]:
                lines.append(f"  {row['claim']} {row['field']} · {', '.join(row['reasons'])} · "
                             f"requires {', '.join(row['requires']) or 'none'} · "
                             f"assumes {', '.join(row['assumptions'])}")
    elif operation == "diff":
        lines.append(f"Recorded {report['before']} to {report['after']}. No fresh replay. Implication unproved.")
        for entry, row in report["entries"].items():
            label = {"recording": "plan and replay share the same requirements",
                     "evidence_only": "only recorded evidence changed",
                     "review_required": "review required", "unchanged": "unchanged"}[row["change_kind"]]
            lines.append(f"{entry} · {row['root']} · {label}")
            lines.append(f"  Changed fields {row['changed']} · invalidated {row['invalidated']}")
            if row["assumption_changes"] is None:
                lines.append("  Comparing assumptions and axioms requires two replays.")
            else:
                for key, change in row["assumption_changes"].items():
                    lines.append(f"  {key} · {', '.join(change['claims'])} · "
                                 f"{json.dumps(change['before'])} → {json.dumps(change['after'])}")
                if row["axiom_changes"]:
                    delta = row["axiom_changes"]
                    lines.append(f"  Recorded axioms added {delta['added']} · removed {delta['removed']}")
            for arm, change in row["witness_changes"].items():
                lines.append(f"  {arm} witness · {change['before']} → {change['after']}")
            lines.append(f"  Cases added {row['added']} · removed {row['removed']}")
            if row["evidence_changed"] and row["change_kind"] == "review_required":
                lines.append("  Recorded evidence changed.")
    elif operation in ("activate", "migrate", "evaluate"):
        lines.append(f"Policy {report['policy']} at epoch {report['epoch']}")
        if operation != "activate":
            lines.append(f"Receipt {report['receipt']}")
            lines.append(f"Replay {report['replay']}")
    elif operation == "qualify":
        lines.append(f"{report['disposition']} · {report['reason']}")
        gates = verification.repository.validation_gates()
        if report["pending_gates"] != list(gates.values()):
            raise ValueError("unknown or conflicting pending gates")
        lines.append("Pending gates · " + ", ".join(report["pending_gates"]))
        lines.extend(f"  Validation gate {key} · {name}" for key, name in gates.items())
        for step, cases in report["pending_cases"].items():
            lines.append(f"  {step} · {', '.join(cases)}")
    else:
        raise ValueError("unknown operation")
    if operation in ("explain", "diff"):
        lines.extend(_trust_lines(report))
    return "\n".join(lines)


def execute(operation, **options):
    try:
        if operation not in OPERATIONS:
            raise ValueError("unknown operation")
        report = getattr(verification, operation)(**options)
        if report["operation"] != operation:
            raise ValueError("wrong operation")
        if operation in ("plan", "replay"):
            verification.validate_snapshot(report)
        if operation in ("activate", "migrate", "evaluate"):
            verification.check_policy_report(report, operation=operation, from_store=options.get("from_store"))
        if operation == "qualify":
            if report["disposition"] != "INCONCLUSIVE":
                raise ValueError("no qualified release")
            return report, verification.STATUS[report["disposition"]]
        return report, 0
    except r0.SourceError as exc:
        if exc.kind in ("INVALID", "UNSUPPORTED", "INCONCLUSIVE"):
            error = dict(format=verification.FORMAT, operation="error", reason=exc.kind,
                         offset=exc.offset, detail=exc.reason)
            if exc.entry in native.ENTRIES:
                error["entry"] = exc.entry
            return error, verification.STATUS[exc.kind]
        reason, code = "CHECK_FAILED_OR_INTERRUPTED", 1
    except trust.Denied as exc:
        reason, code = str(exc), 2
    except trust.Unavailable as exc:
        reason, code = str(exc), 5
    except native.PlanMismatch:
        reason, code = "PLAN_MISMATCH", 2
    except (native.MissingPrerequisite, FileNotFoundError):
        reason, code = "MISSING_PREREQUISITE", 5
    except subprocess.TimeoutExpired:
        reason, code = "TIMEOUT", 5
    except NotImplementedError:
        reason, code = "UNSUPPORTED_SCOPE", 4
    except ValueError:
        reason, code = "INVALID_INPUT_OR_EVIDENCE", 2
    except (KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError, KeyboardInterrupt):
        reason, code = "CHECK_FAILED_OR_INTERRUPTED", 1
    return dict(format=verification.FORMAT, operation="error", reason=reason), code


def main(argv):
    options = parse(argv)
    machine = options.pop("json")
    report, code = execute(**options)
    data = evidence.canonical(report) if machine else (human(report) + "\n").encode("utf-8")
    if len(data) > evidence.MAX_RECORD:
        return 1
    try:
        if code == 0 and options.get("store") is not None:
            print("Stored", storage.manifest_name(evidence.canonical(report)), file=sys.stderr, flush=True)
        if sys.stdout.buffer.write(data) != len(data):
            return 1
        sys.stdout.buffer.flush()
    except OSError:
        # Prevent a second flush from turning a broken pipe into exit 120.
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
