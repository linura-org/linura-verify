"""Diagnose independent observations of the modeled F6 corpus. No target execution."""

import argparse
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import f6, native, replay, storage, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.f6-observation/v1"
CAMPAIGN_FORMAT = "linura-verify.f6-campaign/v1"
LIMIT = 4096
LANES = ("al", "dl", "bl")
SIZE = len(LANES) * f6.PAIRS


def revision_id(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{40}", value) and value != "0" * 40


def plan(revision):
    """Use the F6 owner's complete checker and exact image identities."""
    require(revision_id(revision), "invalid revision identity")
    images = {name: f6.lower(f6.leaf(name)) for name in f6.ENTRIES}
    contract = dict(abi=f6.ABI, entries=f6.ENTRIES, pairs=f6.PAIRS, lanes=LANES)
    return dict(revision=revision, artifact=replay.identity(images),
                workload=replay.identity(f6.checker_inputs(native.ROOT)),
                contract=trust.digest(canonical(contract))), images


def read(supplied):
    """The consumer supplies all paths, record pins and collection classifications."""
    path, pin, kind, site, stream = supplied
    require(kind in ("physical", "simulation", "unverified") and trust.identity(site)
            and trust.identity(pin), "invalid collection context")
    record = trust.read_record(path, LIMIT, "F6 observation")
    require(trust.digest(canonical(record)) == pin, "record differs from consumer pin")
    require(set(record) == {"format", "run", "target", "runtime", "revision",
                            "artifact", "workload", "contract", "result"}
            and record["format"] == FORMAT and revision_id(record["revision"])
            and all(trust.identity(record[k]) for k in ("run", "target", "artifact",
                                                        "workload", "contract", "result"))
            and type(record["runtime"]) is str
            and re.fullmatch(r"[a-zA-Z0-9._+~-]{1,128}", record["runtime"]), "invalid F6 observation")
    data = storage.read_regular(Path(stream).absolute(), SIZE, "F6 stream")
    require(len(data) == SIZE and trust.digest(data) == record["result"], "wrong F6 stream")
    return dict(record, pin=pin, reported_kind=kind, site=site), data


def difference(left, right):
    """The streams have fixed width. Retain one replayable location per comparison."""
    require(len(left) == len(right) == SIZE, "incomplete F6 comparison")
    if left == right:
        return None
    offset = next(i for i, (a, b) in enumerate(zip(left, right)) if a != b)
    pair, lane = divmod(offset, len(LANES))
    entry, operands = divmod(pair, 256 ** 2)
    x, y = divmod(operands, 256)
    return dict(entry=f6.ENTRIES[entry], x=x, y=y, lane=LANES[lane],
                first=left[offset], second=right[offset])


def compare(revision, first, repeat=None):
    scope, images = plan(revision)
    inputs = {"first": read(first)}
    if repeat is not None:
        inputs["repeat"] = read(repeat)
        for key in ("run", "target", "site"):
            require(inputs["first"][0][key] != inputs["repeat"][0][key],
                    "collection identities are not independent")
    expected = f6.expected_stream(images, changed=False)
    gaps, observations = [], {}
    for side, (record, data) in inputs.items():
        observations[side] = record
        for field, value in scope.items():
            if record[field] != value:
                gaps.append(dict(side=side, field=field))
        if record["reported_kind"] != "physical":
            gaps.append(dict(side=side, field="physical_unconfirmed"))
        fault = difference(expected, data)
        if fault is not None:
            gaps.append(dict(side=side, field="oracle", difference=fault))
    if repeat is None:
        gaps.append(dict(field="repeat_unavailable"))
    else:
        if observations["first"]["runtime"] != observations["repeat"]["runtime"]:
            gaps.append(dict(field="runtime"))
        fault = difference(inputs["first"][1], inputs["repeat"][1])
        if fault is not None:
            gaps.append(dict(field="result", difference=fault))
    require(plan(revision)[0] == scope, "F6 comparison scope changed")
    return dict(format="linura-verify.f6-comparison/v1", scope=scope, observations=observations,
                match=not gaps, gaps=gaps, diagnostic_only=True, qualification="INCONCLUSIVE",
                hardware_authenticated=False, portability_established=False)


def read_campaign(supplied):
    """Read the v2 campaign record with explicit host and toolchain bindings."""
    path, pin, kind, site, stream = supplied
    require(kind in ("physical", "simulation", "unverified") and trust.identity(site)
            and trust.identity(pin), "invalid campaign context")
    record = trust.read_record(path, LIMIT, "F6 campaign observation")
    require(trust.digest(canonical(record)) == pin, "campaign differs from consumer pin")
    required = {"format", "run", "target", "runtime", "revision", "artifact",
                "workload", "contract", "result", "host", "toolchain"}
    require(set(record) == required and record["format"] == CAMPAIGN_FORMAT
            and revision_id(record["revision"])
            and all(trust.identity(record[k]) for k in required
                    if k not in ("format", "runtime", "revision"))
            and type(record["runtime"]) is str
            and re.fullmatch(r"[a-zA-Z0-9._+~-]{1,128}", record["runtime"]),
            "invalid F6 campaign observation")
    data = storage.read_regular(Path(stream).absolute(), SIZE, "F6 campaign stream")
    require(len(data) == SIZE and trust.digest(data) == record["result"], "wrong F6 campaign stream")
    return dict(record, reported_kind=kind, site=site, pin=pin), data


def compare_campaign(revision, first, repeat):
    """Compare two physical captures with explicit host and toolchain identities."""
    scope, images = plan(revision)
    inputs = {"first": read_campaign(first), "repeat": read_campaign(repeat)}
    left, right = inputs["first"][0], inputs["repeat"][0]
    for key in ("run", "target", "site", "host"):
        require(left[key] != right[key], "campaign identities are not independent")
    expected = f6.expected_stream(images, changed=False)
    gaps, observations = [], {}
    for side, (record, data) in inputs.items():
        observations[side] = record
        for field, value in scope.items():
            if record[field] != value:
                gaps.append(dict(side=side, field=field))
        if record["reported_kind"] != "physical":
            gaps.append(dict(side=side, field="physical_unconfirmed"))
        fault = difference(expected, data)
        if fault is not None:
            gaps.append(dict(side=side, field="oracle", difference=fault))
    if left["runtime"] != right["runtime"]:
        gaps.append(dict(field="runtime"))
    if left["toolchain"] != right["toolchain"]:
        gaps.append(dict(field="toolchain"))
    fault = difference(inputs["first"][1], inputs["repeat"][1])
    if fault is not None:
        gaps.append(dict(field="result", difference=fault))
    require(plan(revision)[0] == scope, "F6 comparison scope changed")
    return dict(format=CAMPAIGN_FORMAT, scope=scope, observations=observations,
                match=not gaps, gaps=gaps, diagnostic_only=True, qualification="INCONCLUSIVE",
                hardware_authenticated=False, portability_established=False)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("scope").add_argument("revision")
    comparison = sub.add_parser("compare")
    comparison.add_argument("revision")
    comparison.add_argument("first", nargs=5, metavar="INPUT")
    comparison.add_argument("repeat", nargs="*", metavar="REPEAT")
    campaign = sub.add_parser("campaign")
    campaign.add_argument("revision")
    campaign.add_argument("first", nargs=5, metavar="INPUT")
    campaign.add_argument("repeat", nargs=5, metavar="REPEAT")
    args = cli.parse_args(argv)
    try:
        if args.action == "scope":
            report, _ = plan(args.revision)
            status = 0
        elif args.action == "compare":
            require(len(args.repeat) in (0, 5), "incomplete repeat arguments")
            report = compare(args.revision, args.first, args.repeat or None)
            status = 5
        else:
            report = compare_campaign(args.revision, args.first, args.repeat)
            status = 5
    except (OSError, ValueError, RecursionError):
        cli.exit(2, "Invalid or unavailable F6 comparison inputs.\n")
    sys.stdout.buffer.write(canonical(report))
    return status


if __name__ == "__main__":
    sys.exit(main())
