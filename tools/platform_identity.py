"""Validate bounded platform-observation records for the G4 evidence boundary.

This module checks record integrity and comparison independence.  It cannot
authenticate hardware, a host identity, or a claimed operating environment.
"""

import re

from tools import target_evidence, trust


FORMAT = "linura-verify.platform-observation/v1"
DESCRIPTION = ("platform", "kernel", "toolchain", "configuration")
NONPHYSICAL = {"sim", "simulation", "simulator", "simulated", "emulator", "emulated", "qemu"}
KINDS = {"physical", "simulation", "unverified"}
FIELDS = {
    "format", "run", "target", "revision", "platform", "kernel", "toolchain",
    "configuration", "kind", "source", "result",
}


class PlatformEvidenceError(ValueError):
    """An observation is malformed, inconsistent or not independent."""


def _digest(value, label):
    if not trust.identity(value) or value == "0" * 64:
        raise PlatformEvidenceError(f"invalid {label} digest")


def names_simulator(value):
    """Recognize the conflicting words specified by ADR 0118."""
    return bool(NONPHYSICAL.intersection(re.findall("[a-z]+", value.lower())))


def validate(record):
    """Validate one canonical observation record and return a stable summary."""
    if (type(record) is not dict or len(record) != len(FIELDS)
            or any(type(key) is not str or key not in FIELDS for key in record)):
        raise PlatformEvidenceError("incomplete platform observation")
    if (type(record["format"]) is not str or record["format"] != FORMAT
            or type(record["kind"]) is not str or len(record["kind"]) > 10 or record["kind"] not in KINDS):
        raise PlatformEvidenceError("invalid platform observation format or kind")
    if not target_evidence.revision_id(record["revision"]):
        raise PlatformEvidenceError("invalid revision")
    for key in ("run", "target", "source", "result"):
        _digest(record[key], key)
    for key in DESCRIPTION:
        value = record[key]
        if (type(value) is not str or not 1 <= len(value) <= 128 or not value.isascii()
                or not value.isprintable() or value != value.strip()):
            raise PlatformEvidenceError(f"invalid {key}")
        # A conflicting label can disprove a physical claim. Its absence
        # can never authenticate a collecting host or the observed target.
        if record["kind"] == "physical" and names_simulator(value):
            raise PlatformEvidenceError("physical observation names a simulator")
    return {key: record[key] for key in ("revision", *DESCRIPTION, "kind")}


def compare(first, second):
    """Compare two records without treating equal bytes as independent proof."""
    if any(type(r) is not dict or len(r) != len(FIELDS) for r in (first, second)):
        raise PlatformEvidenceError("incomplete platform observation")
    first, second = first.copy(), second.copy()
    left, right = validate(first), validate(second)
    if first["run"] == second["run"] or first["source"] == second["source"]:
        raise PlatformEvidenceError("observations reuse a run or source identity")
    if first["target"] == second["target"]:
        raise PlatformEvidenceError("observations reuse a target identity")
    gaps = []
    for key in ("revision", *DESCRIPTION):
        if left[key] != right[key]:
            gaps.append({"field": key, "first": left[key], "second": right[key]})
    if first["result"] != second["result"]:
        gaps.append({"field": "result", "first": first["result"], "second": second["result"]})
    if first["kind"] != "physical" or second["kind"] != "physical":
        gaps.append({"field": "physical_unconfirmed", "first": left["kind"], "second": right["kind"]})
    return {
        "format": "linura-verify.platform-comparison/v1",
        "scope": left,
        "observations": {"first": first, "second": second},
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
