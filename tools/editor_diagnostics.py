"""Deterministic editor diagnostics from the local extraction error contract.

Diagnostics are routing data only. They never authorize a proof, admission or
release decision, and they contain no host paths or source excerpts.
"""

import json
import re

from tools.evidence import canonical

FORMAT = "linura-verify.editor-diagnostics/v1"
STAGES = {"read", "extract", "recheck"}
REASONS = {"INVALID", "UNSUPPORTED", "INCONCLUSIVE"}
FILE = re.compile(r"(?:[a-z][a-z0-9_-]*/)*[a-z][a-z0-9_.-]*\.rs$")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_error(report):
    _require(type(report) is dict, "diagnostic must be an object")
    required = {"format", "profile", "stage", "reason", "detail"}
    _require(required <= report.keys() and set(report) <= required | {"file", "offset"},
             "invalid extraction diagnostic")
    _require(report["format"] == "linura-verify.extraction-error/v1", "unknown diagnostic format")
    _require(type(report["profile"]) is str and report["profile"] in {"A4/v1", "A5/v1", "A6/v1"},
             "unknown extraction profile")
    _require(report["stage"] in STAGES and report["reason"] in REASONS, "invalid diagnostic status")
    _require(type(report["detail"]) is str and 0 < len(report["detail"]) <= 512
             and report["detail"].isprintable(), "invalid diagnostic detail")
    has_location = "file" in report or "offset" in report
    _require(has_location == ("file" in report and "offset" in report),
             "incomplete diagnostic location")
    if has_location:
        _require(type(report["file"]) is str and FILE.fullmatch(report["file"]),
                 "host path or invalid source file")
        _require(type(report["offset"]) is int and report["offset"] >= 0,
                 "invalid source offset")
    return report


def _position(data, offset):
    _require(type(data) is bytes and offset <= len(data), "diagnostic offset outside source")
    try:
        prefix = data[:offset].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("diagnostic offset splits UTF-8") from exc
    line = prefix.count("\n")
    column = len(prefix.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2
    return {"line": line, "character": column}


def _severity(reason):
    return {"INVALID": 1, "UNSUPPORTED": 2, "INCONCLUSIVE": 3}[reason]


def publish(report, sources):
    """Convert one trusted local extraction error to a host-independent editor item."""
    report = validate_error(report)
    _require(type(sources) is dict, "invalid diagnostic sources")
    if "file" in report:
        _require(set(sources) == {report["file"]}, "diagnostic source inventory mismatch")
        start = _position(sources[report["file"]], report["offset"])
    else:
        start = {"line": 0, "character": 0}
    item = {
        "range": {"start": start, "end": start},
        "severity": _severity(report["reason"]),
        "code": report["reason"],
        "source": "linura-verify",
        "message": report["detail"],
    }
    return {
        "format": FORMAT,
        "profile": report["profile"],
        "stage": report["stage"],
        "diagnostics": [item],
        "partial": report["reason"] == "INCONCLUSIVE",
    }


def encode(report, sources):
    return canonical(publish(report, sources))


def decode(data):
    _require(type(data) is bytes and data.endswith(b"\n"), "invalid editor diagnostic bytes")
    try:
        value = json.loads(data, object_pairs_hook=_unique)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("invalid editor diagnostic JSON") from exc
    _require(canonical(value) == data, "noncanonical editor diagnostics")
    _require(type(value) is dict and set(value) == {
        "format", "profile", "stage", "diagnostics", "partial"
    }, "invalid editor diagnostic envelope")
    _require(value["format"] == FORMAT and type(value["profile"]) is str
             and value["stage"] in STAGES and type(value["partial"]) is bool
             and type(value["diagnostics"]) is list and len(value["diagnostics"]) <= 1,
             "invalid editor diagnostic envelope")
    return value


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate editor diagnostic key")
        result[key] = value
    return result
