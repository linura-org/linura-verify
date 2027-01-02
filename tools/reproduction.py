"""Offline Q01 comparison of two R0 replay reports. Never issue an admission result."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import evidence, native, storage, trust, verification  # noqa: E402
from tools.repository import require  # noqa: E402


def fingerprint(record):
    return trust.digest(evidence.canonical(record))


def observe(snapshot, packet):
    """Use all entries, including every projected statement and the entire audit."""
    verification.validate_snapshot(snapshot)
    require(snapshot["operation"] == "replay", "a plan is not a replay observation")
    verification._check_packet(snapshot, packet)
    entries = {}
    for entry in native.ENTRIES:
        plan = snapshot["plans"][entry]
        evaluation = snapshot["evaluations"][entry]
        entries[entry] = dict(
            request=fingerprint(plan["request"]), graph=fingerprint(plan["graph"]),
            statements=fingerprint(plan["statements"]), audit=fingerprint(evaluation["audit"]),
            bundle=fingerprint(evaluation["bundle"]), decision=fingerprint(evaluation["decision"]))
    return dict(plan=verification._plan_id(snapshot["plans"]), packet=trust.digest(packet),
                report=fingerprint(snapshot), entries=entries)


def compare(first, second, packet, *, expect_plan, expect_packet, host_receipts):
    require(trust.identity(expect_plan) and trust.identity(expect_packet), "invalid reference pins")
    require(type(host_receipts) is tuple and len(host_receipts) == 2
            and all(type(receipt) is bytes and 0 < len(receipt) <= native.MAX_PACKET for receipt in host_receipts),
            "invalid host receipts")
    origins = tuple(trust.digest(receipt) for receipt in host_receipts)
    require(origins[0] != origins[1], "host receipts are not independent")
    require(type(packet) is bytes and 0 < len(packet) <= native.MAX_PACKET
            and trust.digest(packet) == expect_packet, "unexpected reference packet")
    left, right = observe(first, packet), observe(second, packet)
    gaps = []
    for side, seen in (("first", left), ("second", right)):
        if seen["plan"] != expect_plan:
            gaps.append(dict(field="plan", side=side))
    for entry in native.ENTRIES:
        for field, a in left["entries"][entry].items():
            if a != right["entries"][entry][field]:
                gaps.append(dict(entry=entry, field=field))
    if left["report"] != right["report"]:
        gaps.append(dict(field="report"))
    return dict(format="linura-verify.reproduction/v1", diagnostic_only=True, qualification="INCONCLUSIVE",
                expect_plan=expect_plan, expect_packet=expect_packet, first=left, second=right, gaps=gaps)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("packet", type=Path)
    for pin in ("plan", "packet"):
        parser.add_argument("--expect-" + pin, action="append", required=True)
    parser.add_argument("--host-receipt", action="append", required=True)
    args = parser.parse_args(argv)
    if len(args.expect_plan) != 1 or len(args.expect_packet) != 1 or len(args.host_receipt) != 2:
        parser.error("supply each pin once and two host receipts")
    try:
        packet = storage.read_regular(args.packet.absolute(), native.MAX_PACKET, "reference packet")
        receipts = tuple(storage.read_regular(Path(name).absolute(), native.MAX_PACKET, "host receipt")
                         for name in args.host_receipt)
        report = compare(verification.inspect_snapshot(args.first), verification.inspect_snapshot(args.second),
                         packet, expect_plan=args.expect_plan[0], expect_packet=args.expect_packet[0],
                         host_receipts=receipts)
    except (OSError, ValueError, RecursionError, RuntimeError):
        parser.exit(2, "Incomplete or invalid reproduction inputs.\n")
    sys.stdout.buffer.write(evidence.canonical(report))
    return 5


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
