"""Validate bounded platform-observation records for the G4 evidence boundary.

This module checks record integrity and comparison independence.  It cannot
authenticate hardware, a host identity, or a claimed operating environment.
"""

import re


FORMAT = "linura-verify.platform-observation/v1"
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
KINDS = {"physical", "simulation", "unverified"}
FIELDS = {
    "format", "run", "target", "revision", "platform", "kernel", "toolchain",
    "configuration", "kind", "source", "result",
}


class PlatformEvidenceError(ValueError):
    """An observation is malformed, inconsistent or not independent."""


def _digest(value, label):
    if type(value) is not str or not HEX64.fullmatch(value) or value == "0" * 64:
        raise PlatformEvidenceError(f"invalid {label} digest")


def validate(record):
    """Validate one canonical observation record and return a stable summary."""
    if type(record) is not dict or set(record) != FIELDS:
        raise PlatformEvidenceError("incomplete platform observation")
    if record["format"] != FORMAT or type(record["kind"]) is not str or record["kind"] not in KINDS:
        raise PlatformEvidenceError("invalid platform observation format or kind")
    if (type(record["revision"]) is not str or not HEX40.fullmatch(record["revision"])
            or record["revision"] == "0" * 40):
        raise PlatformEvidenceError("invalid revision")
    for key in ("run", "target", "source", "result"):
        _digest(record[key], key)
    for key in ("platform", "kernel", "toolchain", "configuration"):
        if type(record[key]) is not str or not 1 <= len(record[key]) <= 128 or not record[key].isprintable():
            raise PlatformEvidenceError(f"invalid {key}")
    if record["kind"] == "physical" and record["platform"] == "simulator":
        raise PlatformEvidenceError("physical observation names a simulator")
    return {key: record[key] for key in ("revision", "platform", "kernel", "toolchain", "configuration", "kind")}


def compare(first, second):
    """Compare two records without treating equal bytes as independent proof."""
    left, right = validate(first), validate(second)
    if first["run"] == second["run"] or first["source"] == second["source"]:
        raise PlatformEvidenceError("observations reuse a run or source identity")
    if first["target"] == second["target"]:
        raise PlatformEvidenceError("observations reuse a target identity")
    gaps = []
    for key in ("revision", "platform", "kernel", "toolchain", "configuration"):
        if first[key] != second[key]:
            gaps.append({"field": key, "first": first[key], "second": second[key]})
    if first["result"] != second["result"]:
        gaps.append({"field": "result"})
    if first["kind"] != "physical" or second["kind"] != "physical":
        gaps.append({"field": "physical_unconfirmed"})
    return {
        "format": "linura-verify.platform-comparison/v1",
        "scope": left,
        "independent": True,
        "match": not gaps,
        "gaps": gaps,
        "diagnostic_only": True,
        "qualification": "INCONCLUSIVE",
    }


def controls():
    base = dict(format=FORMAT, run="1" * 64, target="2" * 64, revision="3" * 40,
                platform="x86_64", kernel="linux", toolchain="rust-pinned",
                configuration="release", kind="physical", source="4" * 64, result="5" * 64)
    return {
        "missing_field": {key: value for key, value in base.items() if key != "result"},
        "bad_revision": base | {"revision": "0" * 40},
        "bad_digest": base | {"result": "not-a-digest"},
        "physical_simulator": base | {"platform": "simulator"},
    }
