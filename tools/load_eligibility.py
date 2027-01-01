"""Fail-closed revalidation of a relocated image before modeled use.

The checker compares retained load inputs with a current observation.  It does
not invoke a loader, execute native bytes, or authenticate the observation.
"""

import re


FORMAT = "linura-verify.load-eligibility/v1"
FIELDS = {"format", "image", "manifest", "entry", "load_base", "target", "runtime",
          "toolchain", "policy_epoch", "source", "revoked"}
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")


class EligibilityError(ValueError):
    """An image cannot be reused under the supplied current observation."""


def _digest(value, label):
    if type(value) is not str or not HEX64.fullmatch(value) or value == "0" * 64:
        raise EligibilityError(f"invalid {label} digest")


def validate(record):
    if type(record) is not dict or set(record) != FIELDS or record["format"] != FORMAT:
        raise EligibilityError("incomplete load record")
    for key in ("image", "manifest", "target", "runtime", "policy_epoch", "source"):
        _digest(record[key], key)
    if type(record["entry"]) is not str or not 1 <= len(record["entry"]) <= 128:
        raise EligibilityError("invalid entry")
    if type(record["load_base"]) is not int or record["load_base"] < 0x1000 or record["load_base"] % 0x1000:
        raise EligibilityError("invalid load base")
    if type(record["toolchain"]) is not str or not HEX40.fullmatch(record["toolchain"]):
        raise EligibilityError("invalid toolchain")
    if type(record["revoked"]) is not bool:
        raise EligibilityError("invalid revocation flag")
    return True


def revalidate(retained, current):
    """Compare all use-time inputs; any change withholds modeled execution."""
    validate(retained)
    validate(current)
    gaps = []
    for key in ("image", "manifest", "entry", "load_base", "target", "runtime", "toolchain",
                "policy_epoch", "source"):
        if retained[key] != current[key]:
            gaps.append({"field": key})
    if current["revoked"]:
        gaps.append({"field": "revoked"})
    return {
        "format": "linura-verify.load-revalidation/v1",
        "eligible": not gaps,
        "gaps": gaps,
        "diagnostic_only": True,
        "qualification": "INCONCLUSIVE",
    }


def controls():
    base = dict(format=FORMAT, image="1" * 64, manifest="2" * 64, entry="entry",
                load_base=0x1000, target="3" * 64, runtime="4" * 64, toolchain="5" * 40,
                policy_epoch="6" * 64, source="7" * 64, revoked=False)
    return {
        "missing_source": {key: value for key, value in base.items() if key != "source"},
        "bad_base": base | {"load_base": 3},
        "bad_toolchain": base | {"toolchain": "bad"},
        "bad_revocation": base | {"revoked": "false"},
    }
