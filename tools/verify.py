"""Inspect and replay the two reviewed R0 examples offline."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import evidence, native, r0, verification  # noqa: E402


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name in ("plan", "replay", "explain", "diff", "qualify"):
        command = commands.add_parser(name, help=getattr(verification, name).__doc__, allow_abbrev=False)
        command.add_argument("--json", action="store_true", help="emit one JSON report on standard output")
        if name in ("replay", "qualify"):
            command.add_argument("--packet", type=Path, help="local reviewed M0 proof packet")
        elif name == "explain":
            command.add_argument("path", type=Path)
        elif name == "diff":
            command.add_argument("before", type=Path)
            command.add_argument("after", type=Path)
    return vars(parser.parse_args(argv))


def human(report):
    operation = report["operation"]
    if operation == "error":
        where = f" at byte {report['offset']}" if "offset" in report else ""
        return f"{report['reason']}{where}. No decision was issued."
    lines = [f"R0 · {operation} · experimental · {native.HOST}"]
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
        for entry, item in report["entries"].items():
            lines.append(f"{entry} · required cases {item['cases']}")
            if "root" in item:
                for key, value in sorted(item["assumptions"].items()):
                    lines.append(f"  {key} · {json.dumps(value)}")
                lines.append(f"  {item['root']['root']} · axioms {item['root']['axioms']} · packet {item['packet']}")
            for row in item["claims"]:
                lines.append(f"  {row['claim']} {row['field']} · {', '.join(row['reasons'])} · "
                             f"requires {', '.join(row['requires']) or 'none'} · "
                             f"assumes {', '.join(row['assumptions'])}")
    elif operation == "diff":
        lines.append("Comparison only. No fresh replay.")
        for entry, row in report["entries"].items():
            lines.append(f"{entry} · changed {row['changed']} · invalidated {row['invalidated']} · "
                         f"evidence changed {row['evidence_changed']}")
            changes = row["changed_assumptions"]
            lines.append(f"  Changed assumptions {changes if changes is not None else 'require two replays'}")
            lines.append(f"  Cases added {row['added']} · removed {row['removed']}")
    elif operation == "qualify":
        lines.append(f"{report['disposition']} · {report['reason']}")
        lines.append("Pending gates · " + ", ".join(report["pending_gates"]))
        for step, cases in report["pending_cases"].items():
            lines.append(f"  {step} · {', '.join(cases)}")
    else:
        raise ValueError("unknown operation")
    return "\n".join(lines)


def execute(operation, **options):
    try:
        function = {"plan": verification.plan, "replay": verification.replay,
                    "diff": verification.diff, "explain": verification.explain,
                    "qualify": verification.qualify}[operation]
        report = function(**options)
        if report["operation"] != operation:
            raise ValueError("wrong operation")
        if operation == "replay":
            decisions = report["evaluations"]
            if (set(decisions) != set(native.ENTRIES)
                    or any(row["decision"]["disposition"] != "ACCEPTED" for row in decisions.values())):
                raise ValueError("incomplete or unknown replay status")
        if operation == "qualify":
            if report["disposition"] != "INCONCLUSIVE":
                raise ValueError("no qualified release")
            return report, verification.STATUS[report["disposition"]]
        return report, 0
    except r0.SourceError as exc:
        return dict(format=verification.FORMAT, operation="error", reason=exc.kind,
                    offset=exc.offset), verification.STATUS[exc.kind]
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
