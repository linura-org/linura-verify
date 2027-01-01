"""Fail-closed revalidation of a relocated image before modeled use.

The checker compares retained load inputs with a current observation.  It does
not invoke a loader, execute native bytes, or authenticate the observation.
"""

from tools import object_relocation, target_evidence, trust


FORMAT = "linura-verify.load-eligibility/v1"
LOAD_FIELDS = ("image", "manifest", "entry", "load_base")
CONTEXT_FIELDS = ("target", "runtime", "toolchain", "policy_epoch", "source", "revoked")
FIELDS = {"format", *LOAD_FIELDS, *CONTEXT_FIELDS}


class EligibilityError(ValueError):
    """An image cannot be reused under the supplied current observation."""


def _digest(value, label):
    if not trust.identity(value) or value == "0" * 64:
        raise EligibilityError(f"invalid {label} digest")


def _snapshot(record, fields):
    if (type(record) is not dict or len(record) != len(fields)
            or any(type(key) is not str or key not in fields for key in record)):
        raise EligibilityError("incomplete load record")
    return record.copy()


def validate(record):
    _validated(record)
    return True


def _validated(record):
    record = _snapshot(record, FIELDS)
    if type(record["format"]) is not str or record["format"] != FORMAT:
        raise EligibilityError("incomplete load record")
    for key in ("image", "manifest", "target", "runtime", "policy_epoch", "source"):
        _digest(record[key], key)
    entry, base = record["entry"], record["load_base"]
    if type(entry) is not str or not 1 <= len(entry) <= 128 or not entry.isprintable() or entry.strip() != entry:
        raise EligibilityError("invalid entry")
    if (type(base) is not int or not object_relocation.MIN_LOAD <= base < object_relocation.MAX_LOAD
            or base % object_relocation.LOAD_ALIGNMENT):
        raise EligibilityError("invalid load base")
    if not target_evidence.revision_id(record["toolchain"]):
        raise EligibilityError("invalid toolchain")
    if type(record["revoked"]) is not bool:
        raise EligibilityError("invalid revocation flag")
    return record


def observe(linked, *, expected_roots, expected_relations, expected_manifest_root, context):
    """Use the F7 inert reconstruction with pins supplied by the consumer."""
    fields = _snapshot(context, CONTEXT_FIELDS)
    summary = object_relocation.load(linked, expected_roots=expected_roots,
                                     expected_relations=expected_relations,
                                     expected_manifest_root=expected_manifest_root)
    return _validated(dict(format=FORMAT, image=summary["image_sha256"], manifest=expected_manifest_root,
                           entry=summary["entry"], load_base=summary["load_base"], **fields))


def revalidate(retained, current):
    """A withdrawn observation cannot serve as a fresh baseline."""
    retained, current = _validated(retained), _validated(current)
    gaps = []
    for key in (*LOAD_FIELDS, *CONTEXT_FIELDS):
        if retained[key] != current[key] or (key == "revoked" and current[key]):
            gaps.append({"field": key, "retained": retained[key], "current": current[key]})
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
        "upper_bound": base | {"load_base": object_relocation.MAX_LOAD},
        "zero_toolchain": base | {"toolchain": "0" * 40},
        "blank_entry": base | {"entry": " "},
        "bad_toolchain": base | {"toolchain": "bad"},
        "bad_revocation": base | {"revoked": "false"},
    }
