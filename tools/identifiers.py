"""Read the roadmap, claim registry and release inventory as diagnostic metadata."""

import argparse
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import repository as repo  # noqa: E402
from tools.repository import require  # noqa: E402

MILESTONES = "| Milestone | Owner | Responsibility | Requires | Layers | Reference |"
TRACKS = "ABCDEFGHIJX"
RESERVED = "KNOTUYZ"
TARGETS = (30, 20, 15, 15, 10, 5, 5)
EFFORT = {
    "W1": "Rust semantics and source correspondence",
    "W2": "End-to-end verification and composition",
    "W3": "Compiler, native and hardware verification",
    "W4": "Verifier assurance and production qualification",
    "W5": "Real-world experiments and comparative research",
    "W6": "Performance and development infrastructure",
    "W7": "AI-assisted proof automation",
}
# This is a field-specific decoder, never an alias for a development track.
HISTORICAL_EFFORT = dict(zip("ABCDEFG", EFFORT, strict=True))


def rows(text, header):
    """Read one complete Markdown table, including malformed or repeated rows."""
    lines = text.splitlines()
    require(lines.count(header) == 1, f"missing or repeated identifier table {header}")
    start = lines.index(header) + 1
    columns = header.count("|") - 1
    require(lines[start:start + 1] == ["| " + " | ".join(["---"] * columns) + " |"],
            "invalid identifier table separator")
    for line in lines[start+1:]:
        if not line:
            break
        fields = line.removeprefix("| ").removesuffix(" |").split(" | ")
        require(line.startswith("| ") and line.endswith(" |") and len(fields) == columns
                and all(v and v == v.strip() and "|" not in v for v in fields), "invalid identifier row")
        yield fields


def unique(pairs, context):
    found = {}
    for key, name in pairs:
        require(key not in found and name not in found.values(), f"duplicate {context} identity")
        found[key] = name
    return found


def references(field, allowed):
    values = [] if field == "-" else field.split(", ")
    require(len(values) == len(set(values)) and all(key in allowed for key in values),
            f"unknown or repeated reference {field}")
    return values


def gates(text):
    """The wire authority is the original ordered list of names, never a V token."""
    header = "| Validation gate | Existing record name |"
    pairs = list(rows(text, header))
    require(dict(pairs) == repo.validation_gates() and len(pairs) == len(repo.RELEASE_GATES)
            and [key for key, _ in pairs] == list(repo.validation_gates()),
            "conflicting validation gate references")
    require(len(re.findall(r"^\| [Vv][0-9]+ \|", text, re.M)) == len(pairs),
            "detached validation gate row")
    return dict(pairs)


def tracks(roadmap):
    header = "| Track | Starts from | First deliverable | Limits to document |"
    parents = []
    for label, *_ in rows(roadmap, header):
        key, sep, title = label.partition(" · ")
        require(sep and title, "invalid track name")
        parents.append((key, title))
    result = unique(parents, "development track")
    require(result.keys() == set(TRACKS), "missing or unassigned development track")
    return result


# First inventory of permanent milestone meanings. Preserve this subset
# when extending the roadmap. Numbers outside it need not be contiguous.
ORIGINAL = """
A1 A2 A3 A4 A5 A6 A7 A8 A9 A10 A11 A12 A13 A14 A15
B1 B2 B3 B4 B5 B6 B7 B8
C1 C2 C3 C4 C5
D1 D2 D3 D4 D5 D6 D7
E1 E2 E3 E4 E5 E6 E7 E8
F1 F2 F3 F4 F5 F6 F7 F8 F9
G1 G2 G3 G4 G5
H1 H2 H3 H4 H5
I1 I2 I3 I4 I5 I6 I7 I8 I9 I10 I11 I12 I13 I14 I15 I16 I17
J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19
X1 X2 X3 X4 X5 X6 X7 X8
""".split()
ORIGINAL_NAMES = "9d45e5e6945f8cc420289670b811d082dd87186c41eaa818ca984f8932755386"


def milestones(roadmap, parents, stages, layers):
    records = list(rows(roadmap, MILESTONES))
    require(len(re.findall(r"^\| `[A-Z][0-9]+` \|", roadmap, re.M)) == len(records),
            "detached milestone row")
    names = unique(((key, name) for key, _, name, *_ in records), "milestone")
    available = set(stages) | {key.strip("`") for key in names}
    items = {}
    for token, owner, name, requires, topics, source in records:
        key = token.strip("`")
        require(token == "`" + key + "`" and owner in parents and key.startswith(owner)
                and re.fullmatch(r"[A-Z][1-9][0-9]*", key), f"invalid milestone or owner {token}")
        link = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", source)
        require(link and link[2].split("#")[0].endswith(".md") and not link[2].startswith(("/", "http"))
                and ".." not in link[2], f"invalid milestone reference {source}")
        if link[2].startswith("docs/decisions/"):
            require(link[1] == "ADR " + Path(link[2]).name[:4], "wrong ADR reference")
        items[key] = dict(owner=owner, name=name, requires=references(requires, available),
                          layers=references(topics, layers), reference=link[2])
    preserved = {key: items[key]["name"] for key in ORIGINAL if key in items}
    require(sha256(json.dumps(preserved, sort_keys=True).encode()).hexdigest() == ORIGINAL_NAMES,
            "missing or reassigned milestone")
    require({item["owner"] for item in items.values()} == parents.keys(), "missing track milestones")
    try:
        TopologicalSorter({k: r["requires"] for k, r in items.items()}).prepare()
    except CycleError as exc:
        raise ValueError("cyclic roadmap prerequisites") from exc
    return items


# Historical spellings are a closed set for this migration. Keep their
# targets stable even when two valid milestones have the same owner.
ORIGINAL_ALIASES = "7dfbc1b5483248fe305af955fd15b2c8ccd6cba08255dd08262297a20fade2dd"


def aliases(roadmap, codes):
    """Only whole historical labels refer to the current responsibilities."""
    lookup = {}
    for label, keys in rows(roadmap, "| Historical label | Responsibility |"):
        require(label not in lookup, f"duplicate historical alias {label}")
        lookup[label] = references(keys, codes)
    require(sha256(json.dumps(lookup, sort_keys=True).encode()).hexdigest() == ORIGINAL_ALIASES,
            "missing or reassigned historical alias")
    return lookup


def check_decisions(pages, index):
    """Read only explicitly marked editorial notes. Leave historical prose and code alone."""
    ids = set(index["profiles"]) | set(index["initial_steps"])
    for family in ("stages", "release_activities", "milestones", "priorities", "layers",
                   "validation_gates", "effort"):
        ids.update(index[family])
    ids.update(case for group in index["qualification_cases"].values() for case in group)
    seen = set()
    for path, text in pages.items():
        if path.parent != repo.ROOT / "docs/decisions":
            continue
        number = path.name.partition("-")[0]
        require(re.fullmatch(r"[0-9]{4}", number) and number not in seen, "duplicate or invalid ADR number")
        seen.add(number)
        for line in text.splitlines():
            if not line.startswith("> **Current cross-reference.** "):
                continue
            # Exclude inline examples, quoted historical names and link destinations.
            prose = re.sub(r"`[^`]*`|“[^”]*”|\]\([^)]+\)", " ", line)
            for key in re.findall(r"\b[A-Z][0-9]+(?:\.[0-9]+)?\b", prose):
                require(key in ids, f"{path}: undefined cross-reference {key}")


def inventory(architecture, roadmap, qualification, claims):
    """Resolve references within named tables only. Prose and code do not declare IDs."""
    layers, owners = repo.check_mapping(architecture, roadmap, qualification)
    layer_names = unique(re.findall(r"^\| (L\d+) · ([^|]+) \|", architecture, re.M), "layer")
    require(list(layer_names) == layers and list(layer_names.items()) ==
            re.findall(r"^\| (L\d+) · ([^|]+) \|", roadmap, re.M), "conflicting layer names")
    main = unique(re.findall(r"^### (S\d+) · (.+)$", roadmap, re.M), "stage")
    require(list(main) == [f"S{i}" for i in range(5)], "unknown release stage")
    steps = re.findall(r"^\| (S\d+\.\d+) \|", roadmap, re.M)
    final = unique(re.findall(r"^\d+\. \*\*(S\d+\.\d+) · (.+?)\.\*\* ", roadmap, re.M), "release activity")
    require(list(final) == ["S4.1", "S4.2", "S4.3", "S4.4"], "missing or repeated S4 activity")
    priorities = unique(re.findall(r"^#### (P\d+) · (.+)$", roadmap, re.M), "priority")
    require(list(priorities) == ["P0", "P1", "P2"], "invalid roadmap priorities")
    parents = tracks(roadmap)
    stages = set(main) | set(steps) | set(final)
    items = milestones(roadmap, parents, stages, layers)
    phases = []
    for phase, prerequisites, *_ in rows(roadmap, "| Phase | Depends on | Deliverable | Completion test |"):
        key, sep, title = phase.partition(" · ")
        require(sep and title and key in items and prerequisites.split(" and ") == items[key]["requires"],
                "inconsistent H prerequisites")
        phases.append(key)
    require(phases == [f"H{i}" for i in range(1, 6)], "missing or repeated H phase")
    # A parent is determined by the containing stage, not by ordering alone.
    for block in roadmap.split("\n### "):
        for activity in re.findall(r"^\d+\. \*\*(S\d+\.\d+) · ", block, re.M):
            require(block.startswith("S4 · ") and activity in final, "wrong release activity parent")
        for step in re.findall(r"^\| (S\d+\.\d+) \|", block, re.M):
            require(block.startswith(step.partition(".")[0] + " · "), "wrong release-step parent")
    for row in re.findall(r"^\| S\d+\.\d+ \|.*", roadmap, re.M):
        require(all(len(suffix) == 2 for suffix in re.findall(r"\bQ([0-9]+)\b", row)),
                "qualification case IDs require two digits")
    # Check references at the start of the audit table only. A single
    # milestone can have several audit rows, for example both A3 experiments.
    codes = parents.keys() | stages | items.keys() | {case for group in owners.values() for case in group}
    for area, *_ in rows(roadmap, "| Area | Evidence in the repository | Limit and next step |"):
        labels, sep, subject = area.partition(" · ")
        require(sep and subject and references(labels, codes), "undefined audit responsibility")
    require(set(claims["profiles"]) == {"M0", "R0"}, "unknown model or Rust profile")
    return dict(format="linura-verify.identifier-index/v1", diagnostic_only=True,
                tracks=parents, reserved=list(RESERVED), milestones=items, layers=layer_names,
                stages=main, initial_steps=steps, release_activities=final, priorities=priorities,
                profiles=list(claims["profiles"]), qualification_cases=owners, validation_gates=gates(qualification),
                historical_labels=aliases(roadmap, codes),
                effort=repo.delivery_plan(roadmap), historical_effort_fields=HISTORICAL_EFFORT)


def status(index):
    """Generate navigation from the same parsed rows used for the diagnostic JSON."""
    items = index["milestones"]
    yield from ["## Identifier index", "",
                "Use the [milestone table](ROADMAP.md#identifier-inventory) for scope, prerequisites and layers. "
                "The [audit](ROADMAP.md#implementation-audit) and [release policy](docs/qualification.md) "
                "record limits. This index grants no qualification.", "",
                "| Track | Assigned milestones |", "| --- | --- |"]
    for key, name in index["tracks"].items():
        members = ", ".join(k for k, row in items.items() if row["owner"] == key)
        yield f"| {key} · {name} | {members} |"
    yield from ["", "### Release evidence", "",
                "Use the [frozen profile and platform](ROADMAP.md#s4--release-qualification) for every activity. "
                "The [validation gates](docs/qualification.md#validation-gate-identifiers) "
                "remain pending for every configuration.", ""]
    for key, name in index["release_activities"].items():
        yield f"- **{key}** · {name}"
    yield from ["", "| Validation gate | Existing record name |", "| --- | --- |"]
    for key, name in index["validation_gates"].items():
        yield f"| {key} | {name} |"
    yield ""


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.parse_args()
    try:
        root = repo.ROOT
        claims = repo.read_json(root / "contracts/claims.json")
        pages = repo.documents()
        repo.check_registry(claims, pages[root / "docs/first-profile.md"])
        index = inventory(pages[root / "ARCHITECTURE.md"], pages[root / "ROADMAP.md"],
                          pages[root / "docs/qualification.md"], claims)
        check_decisions(pages, index)
        repo.check_links(root, pages)
        require("\n".join(status(index)) in pages[root / "STATUS.md"], "stale identifier index")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(2, f"Invalid identifier inventory. {exc}\n")
    print(json.dumps(index, sort_keys=True))


if __name__ == "__main__":
    main()
