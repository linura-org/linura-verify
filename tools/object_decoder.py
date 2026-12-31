"""Development profile for configuration indices and source-only I5 mappings."""

import json
import re

from tools import a4, a5, evidence, i5, r0, trust
from tools.repository import require, unique_object


FORMAT = "linura-verify.inputs/v1"
LIMIT = 16384
ALIAS = re.compile(r"[a-z][a-z0-9_]*")
SOURCE = re.compile(r"(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*\.rs")


def decode(kind, raw, model):
    """Return all ordered imports or raise. Never open a path from the object."""
    require(type(raw) is bytes and 0 < len(raw) <= evidence.MAX_OBJECT, "invalid object length")
    if kind == "source":
        return []
    require(kind in ("configuration", "mapping") and len(raw) <= LIMIT, "unsupported dependency object")
    value = mapping_fields(raw)
    if kind == "configuration":
        require(set(value) == {"format", "mappings"} and value["format"] == FORMAT, "wrong configuration")
        items, label, role, bound = value["mappings"], ALIAS, "mapping", LIMIT
    else:
        require(set(value) == {"format", "image", "model", "profile", "sources"}
                and value["format"] == i5.FORMAT and value["profile"] == a5.PROFILE and value["image"] is None
                and trust.identity(model) and value["model"] == model, "wrong implementation mapping")
        items, label, role, bound = value["sources"], SOURCE, "source", r0.MAX_SOURCE
    require(type(items) is dict and 0 < len(items) <= a4.MAX_FILES, "wrong dependency count")
    for key, ref in items.items():
        require(len(key) <= 128 and label.fullmatch(key), "unsupported dependency label")
        evidence.shape(ref, evidence.SCHEMA["$defs"]["ref"])
        require(ref["kind"] == role and ref["bytes"] <= bound, "wrong dependency reference")
    if role == "source":
        require("lib.rs" in items and sum(r["bytes"] for r in items.values()) <= a4.MAX_CRATE,
                "invalid source inventory")
    return list(items.values())


def mapping_fields(raw):
    evidence.scan(raw)
    value = json.loads(raw, object_pairs_hook=unique_object, parse_int=evidence.integer,
                       parse_float=evidence.reject_number, parse_constant=evidence.reject_number)
    require(type(value) is dict and evidence.canonical(value) == raw, "noncanonical dependency object")
    return value
