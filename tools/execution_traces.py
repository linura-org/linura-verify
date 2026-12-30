"""Ordered scalar call observations. Diagnostic only, including a complete match."""

from itertools import product, zip_longest

from tools.evidence import canonical
from tools.repository import require

PROFILES = ("plain", "early")
LEVELS = ("0", "3")


def freeze(names, axes, expected):
    """Use the oracle's coordinate system, independent of both drivers."""
    keys = [" ".join(map(str, (name, *args))) for name, grid in zip(names, axes, strict=True)
            for args in product(*grid)]
    require(keys and len(set(keys)) == len(keys), "empty or duplicate scalar cases")
    return list(zip(keys, expected.decode("ascii").splitlines(), strict=True))


def project(value):
    return "fault" if value in ("overflow", "underflow") else value


def reference(cases, *, linked):
    if linked:
        return [f"{profile} {key} {value} {value}" for profile in PROFILES for key, value in cases]
    return [f"{key} {project(value)}" for key, value in cases]


def first_difference(expected, actual):
    """Compare coordinates as well as outcomes, preserving missing and extra calls."""
    require(actual.endswith(b"\n") or not actual, "truncated scalar trace")
    lines = actual[:-1].decode("ascii").split("\n") if actual else []
    for index, (want, got) in enumerate(zip_longest(expected, lines)):
        if want != got:
            return dict(index=index, expected=want, observed=got)


def check(label, expected, actual):
    mismatch = first_difference(expected, actual)
    if mismatch:
        raise ValueError(f"{label} first divergence " + canonical(mismatch).decode("ascii").strip())
