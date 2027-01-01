"""Validate live FIFO captures before exposing any advisory result."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys


def require(condition):
    if not condition:
        raise ValueError("invalid forecast capture")


def commit(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value) and value != "0" * 40


def canonical(pages):
    """Distinguish a real empty API page from missing, partial or ambiguous output."""
    require(type(pages) is list and pages)
    seen = set()
    rows = []
    for index, page in enumerate(pages):
        require(type(page) is list and len(page) <= 100)
        require(len(page) < 100 if index == len(pages) - 1 else len(page) == 100)
        for row in page:
            require(type(row) is list and len(row) == 5)
            number, origin, branch, head, target = row
            require(type(number) is int and 0 < number < 2**53 and number not in seen)
            require(isinstance(origin, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", origin))
            require(commit(head))
            for name in (branch, target):
                require(isinstance(name, str) and name and not re.search(r"[\x00-\x20\x7f]", name))
            rows.append(row)
            seen.add(number)
    return json.dumps(sorted(rows), separators=(",", ":")).encode("ascii") + b"\n"


def observe(root, expected, pin=None):
    """Only live drift can discard work. Corrupt local inputs must fail even on drift."""
    require(commit(expected))
    main = (root / "main").read_bytes().decode("ascii").removesuffix("\n")
    require(commit(main))
    live = canonical(json.loads((root / "pages").read_bytes()))
    before = root / "before"
    if pin is None:
        before.write_bytes(live)
        pin = sha256(live).hexdigest()
    else:
        original = before.read_bytes()
        require(sha256(original).hexdigest() == pin)
        if live != original:
            return "discarded"
    return pin if main == expected else "discarded"


def reports(root, report_pin, build_pin):
    """Return only the exact bytes committed by the two producing steps."""
    data = []
    for path, digest in (("report", report_pin), ("build", build_pin)):
        raw = (root / path).read_bytes()
        require(raw.endswith(b"\n") and b"\0" not in raw and sha256(raw).hexdigest() == digest)
        data.append(raw)
    return b"".join(data)


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--reports":
            sys.stdout.buffer.write(reports(Path(sys.argv[2]), *sys.argv[3:]))
        else:
            print(observe(Path(sys.argv[1]), *sys.argv[2:]))
    except (OSError, ValueError, RecursionError):
        sys.exit("Invalid or unavailable FIFO capture. No forecast published.")
