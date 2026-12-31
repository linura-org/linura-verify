"""One display-only diagnostic from an A4, A5 or A6 extraction failure."""

from hashlib import sha256
import json
import re

from tools import a4, evidence, extract, r0
from tools.repository import require, scan_json, unique_object

FORMAT = "linura-verify.editor-diagnostics/v1"
PROFILES = tuple(module.PROFILE for module in extract.PROFILES.values())
MAX_PATH = a4.MAX_MODULE_DEPTH * 65 + 255
MAX_RECORD = 4096
SEVERITY = {"INVALID": 1, "UNSUPPORTED": 2, "INCONCLUSIVE": 3}
# Only reviewed, static labels can cross the display boundary. Never forward a
# free-form exception, source fragment, callee name or producer-supplied path.
MESSAGES = {
    "INVALID": ("invalid Rust source", "invalid UTF-8", "unterminated comment",
                "wrong arguments for direct call", "missing or ambiguous module",
                "return type mismatch", "initializer type mismatch",
                "expected bool condition and identical arm types"),
    "UNSUPPORTED": ("unsupported Rust construct", "unresolved direct call",
                    "outside R0 token set", "recursive call graph",
                    "expected a fixed-width integer, bool or unit"),
    "INCONCLUSIVE": ("extraction limit reached", "identifier limit", "guard limit",
                     "expression budget", "expanded call limit"),
}
WORKSPACE = {"INVALID": "invalid crate inventory or entry selection",
             "INCONCLUSIVE": "could not obtain a stable source inventory"}


def _scope(profile, stage, code, located):
    require(profile in PROFILES, "unknown extraction profile")
    require(type(code) is str and code in SEVERITY, "invalid diagnostic reason")
    if located:
        require(stage == "extract", "invalid source stage")
    else:
        require(stage in ("read", "extract", "recheck") and code in WORKSPACE
                and (stage == "extract" or code == "INCONCLUSIVE"), "invalid workspace status")


def _site(file, offset):
    require(type(file) is str and len(file) <= MAX_PATH, "invalid source file")
    parts = file.split("/")
    require(len(parts) <= a4.MAX_MODULE_DEPTH + 1 and all(a4.IDENT.fullmatch(d) for d in parts[:-1])
            and re.fullmatch(r"[a-z][a-z0-9_]{0,251}\.rs", parts[-1]), "invalid source file")
    require(type(offset) is int and 0 <= offset <= r0.MAX_SOURCE, "invalid source offset")


def validate_error(report):
    required = {"format", "profile", "stage", "reason", "detail"}
    require(type(report) is dict and set(report) in (required, required | {"file", "offset"}),
            "invalid extraction diagnostic")
    require(report["format"] == extract.ERROR_FORMAT, "unknown diagnostic format")
    _scope(report["profile"], report["stage"], report["reason"], "file" in report)
    detail = report["detail"]
    require(type(detail) is str and 0 < len(detail) <= 512 and detail.isprintable(),
            "invalid diagnostic detail")
    if "file" in report:
        _site(report["file"], report["offset"])
    return report


def _position(data, offset):
    require(type(data) is bytes and offset <= len(data) <= r0.MAX_SOURCE,
            "diagnostic offset outside source")
    # An INVALID diagnostic may point at the first malformed UTF-8 byte.
    # Only the preceding bytes need to decode to locate it.
    try:
        prefix = data[:offset].decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("invalid or split UTF-8 before diagnostic") from None
    if prefix.endswith("\r") and data[offset:offset + 1] == b"\n":
        prefix = prefix[:-1]  # Positions inside CRLF map to the preceding line end.
    prefix = prefix.replace("\r\n", "\n").replace("\r", "\n")
    column = len(prefix.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2
    return dict(line=prefix.count("\n"), character=column)


def _envelope(profile, stage, code, message, site=None):
    item = dict(severity=SEVERITY[code], code=code, source="linura-verify", message=message)
    result = dict(format=FORMAT, profile=profile, stage=stage, diagnostics=[item],
                  partial=code == "INCONCLUSIVE")
    if site:
        file, offset, digest, point = site
        result.update(file=file, offset=offset, sha256=digest)
        item["range"] = dict(start=point, end=point)
    return result


def publish(report, sources):
    """Supply only the named document from the extraction snapshot, or {}."""
    validate_error(report)
    file, code = report.get("file"), report["reason"]
    require(type(sources) is dict and set(sources) == ({file} if file else set()),
            "diagnostic source inventory mismatch")
    if not file:
        return _envelope(report["profile"], report["stage"], code, WORKSPACE[code])
    data, offset = sources[file], report["offset"]
    point = _position(data, offset)
    options = MESSAGES[code]
    message = report["detail"] if report["detail"] in options else options[0]
    return _envelope(report["profile"], report["stage"], code, message,
                     (file, offset, sha256(data).hexdigest(), point))


def encode(report, sources):
    return evidence.canonical(publish(report, sources))


def decode(data, *, sources=None):
    """Validate the entire wire shape. Pass the current document to reject stale positions."""
    require(type(data) is bytes and len(data) <= MAX_RECORD and data.endswith(b"\n"),
            "invalid editor diagnostic bytes")
    try:
        scan_json(data[:-1], max_depth=5, max_string=MAX_PATH, ascii_only=True)
        value = json.loads(data, object_pairs_hook=unique_object, parse_int=evidence.integer,
                           parse_float=evidence.reject_number, parse_constant=evidence.reject_number)
    except ValueError:
        raise ValueError("invalid editor diagnostic JSON") from None
    require(type(value) is dict and value.get("format") == FORMAT, "invalid editor diagnostic envelope")
    items = value.get("diagnostics")
    require(type(items) is list and len(items) == 1 and type(items[0]) is dict,
            "expected one diagnostic")
    item = items[0]
    profile, stage, code = value.get("profile"), value.get("stage"), item.get("code")
    _scope(profile, stage, code, "file" in value)
    site = None
    if "file" in value:
        file, offset, digest = value["file"], value.get("offset"), value.get("sha256")
        _site(file, offset)
        require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest), "invalid document digest")
        span = item.get("range")
        require(type(span) is dict and type(span.get("start")) is dict, "missing source range")
        point = span["start"]
        require(set(point) == {"line", "character"} and all(type(v) is int and v >= 0 for v in point.values())
                and sum(point.values()) <= offset, "invalid source position")
        site = file, offset, digest, point
        message = item.get("message")
        require(message in MESSAGES[code], "unknown diagnostic message")
    else:
        message = WORKSPACE[code]
    # Rebuild from the checked fields. Byte equality checks the complete shape,
    # including range end, exact bool/int types, severity, partial flag and source.
    expected = _envelope(profile, stage, code, message, site)
    require(evidence.canonical(expected) == data, "noncanonical editor diagnostics")
    if sources is not None:
        report = dict(format=extract.ERROR_FORMAT, profile=profile, stage=stage, reason=code, detail=message)
        if site:
            report.update(file=file, offset=offset)
        require(encode(report, sources) == data, "stale document or position")
    return expected
