"""A10. Compare the Rust split guards with two ordered mutable borrow attempts."""

from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, mutable_checks, mutable_views, native, r0, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "mutable.selection"
REVIEWED = "4994cc055501a3d39c11cabd1a8b2e043625315a4c1a85f3b9243c994c1e5a00"
MAX = (1 << 64) - 1
# Each row gives the reviewed source, a distinct equivalent spelling if any,
# and the negative control. The rest of the implementation stays byte exact.
SITES = {
    "leftEnd": (b"a.checked_add(b).filter(|&end| end <= n)",
                b"a.checked_add(b).filter(|&end| n >= end)", b"a.checked_add(b).filter(|&end| end < n)"),
    "rightEnd": (b"c.checked_add(d).filter(|&end| end <= n)",
                 b"c.checked_add(d).filter(|&end| n >= end)", b"c.checked_add(d).filter(|&end| end < n)"),
    "leftEmpty": (b"if b == 0", b"if 0 == b", b"if false /* b */"),
    "rightEmpty": (b"if d == 0", b"if 0 == d", b"if false /* d */"),
    "forward": (b"if x <= c", b"if c >= x", b"if x < c"),
    "reverse": (b"if y <= a", b"if a >= y", b"if y < a"),
    "firstWins": (b"(Some(end), Some(_)) => (Some(single(owner, a, end)), None),",
                  b"(Some(last), Some(_)) => (Some(single(owner, a, last)), None),",
                  b"(Some(_), Some(end)) => (None, Some(single(owner, c, end))),"),
}


def project(source):
    require(type(source) is bytes and 0 < len(source) <= r0.MAX_SOURCE, "invalid split source")
    result = {}
    for key, choices in SITES.items():
        matches = [piece for piece in choices if piece in source]
        require(len(matches) == 1 and source.count(matches[0]) == 1, "ambiguous split guard")
        result[key] = matches[0] != choices[-1]
        source = source.replace(matches[0], choices[0])
    require(sha256(source).hexdigest() == REVIEWED, "unreviewed split implementation")
    return result


def trials(source):
    require(all(project(source).values()) and sha256(source).hexdigest() == REVIEWED,
            "changed primary mutable source")
    yield source
    equivalent = source
    for original, alternative, _ in SITES.values():
        equivalent = equivalent.replace(original, alternative)
    yield equivalent
    for original, _, wrong in SITES.values():
        yield source.replace(original, wrong)


def cases():
    for n in range(5):
        for positions in product(range(n+2), repeat=4):
            yield n, *positions
    for spans in ((MAX, 1, 0, 4), (0, 4, 1, MAX), (MAX, 0, MAX, MAX), (4, 0, 0, MAX)):
        yield 4, *spans


def answer(p, n, a, b, c, d):
    left = a+b <= n if p["leftEnd"] else a+b < n
    right = c+d <= n if p["rightEnd"] else c+d < n
    if left and right:
        forward = a+b <= c if p["forward"] else a+b < c
        reverse = c+d <= a if p["reverse"] else c+d < a
        if not (forward or reverse or (b == 0 and p["leftEmpty"]) or (d == 0 and p["rightEmpty"])):
            left, right = p["firstWins"], not p["firstWins"]
    return int(left) + 2 * int(right)


def sequential(n, a, b, c, d):
    owner = mutable_views.initial(7, list(range(n)))
    first, after = mutable_views.acquire(owner, a, b)
    second, _ = mutable_views.acquire(after, c, d)
    return int(first is not None) + 2 * int(second is not None)


def driver(size):
    return ["#![forbid(unsafe_code)]", "#![allow(dead_code)]",
            *[f"mod v{i};" for i in range(size)],
            "use std::io::Write;",
            "fn main() {",
            "let input = include_bytes!(\"positions.bin\");",
            "let mut out = Vec::new();",
            "for row in input.chunks_exact(40) {",
            "let field = |i:usize| usize::from_le_bytes(row[i..i+8].try_into().unwrap());",
            "let (n,a,b,c,d) = (field(0),field(8),field(16),field(24),field(32));",
            "let mut owner = vec![0u8; n];",
            *[f"{{ let (x,y) = v{i}::pair(&mut owner, (a,b), (c,d)); "
              "out.push(u8::from(x.is_some()) + 2*u8::from(y.is_some())); }" for i in range(size)],
            "} std::io::stdout().write_all(&out).unwrap(); }"]


def prepare(source, subject):
    codes = tuple(trials(source))
    selected = [project(raw) for raw in codes]
    require(len(set(codes)) == len(codes) == 9, "duplicate mutable control")
    flags = [dict(zip(SITES, values, strict=True)) for values in product((True, False), repeat=len(SITES))]
    requests = list(cases())
    packet = canonical(dict(rust=selected, combinations=flags,
                            cases=[dict(zip("nabcd", row, strict=True)) for row in requests]))
    decisions = [all(p.values()) for p in selected + flags]
    data, transcript = bytearray(), bytearray()
    mismatches = [0] * len(codes)
    for case in requests:
        data.extend(b"".join(x.to_bytes(8, "little") for x in case))
        good = sequential(*case)
        for i, program in enumerate(selected):
            actual = answer(program, *case)
            mismatches[i] += actual != good
            transcript.append(actual)
    rows = [list(transcript[i:i+len(codes)]) for i in range(0, len(transcript), len(codes))]
    expected = canonical([decisions, rows])
    require(len(requests) == len(set(requests)) == 2278 and len(data) == 2278 * 40 and len(transcript) == 2278 * len(codes)
            and max(len(data), len(transcript), len(packet), len(expected)) <= native.MAX_PACKET, "incomplete split trials")
    require(mismatches[:2] == [0, 0] and all(mismatches[2:]), "ineffective mutable guard control")
    lines = driver(len(codes))
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/PairProgram.lean", "lean/PairTests.lean", "tools/pair_program.py", "tools/r0.py")}
    inputs.update(corpus=bytes(data), output=bytes(transcript), programs=packet, answers=expected,
                  codes=canonical([sha256(code).hexdigest() for code in codes]),
                  driver=canonical(lines), subject=canonical(subject))
    details = dict(subject=subject, projection=replay.identity(inputs), decisions=len(selected)+len(flags),
                   cases=2278, mismatches=mismatches)
    return codes, packet, expected, bytes(data), bytes(transcript), lines, details


def exercise(inputs, scope, work, stage, build, execute, run):
    codes, packet, expected, data, transcript, lines, details = prepare(inputs["views.rs"], scope["subject"])
    with phase(PHASE, **details):
        path = work / "pair-programs.json"
        path.write_bytes(packet)
        build("PairProgram")
        proof = stage("PairTests")
        actual = execute(proof, cwd=work, limit=len(expected))
        require(actual == expected and path.read_bytes() == packet, "split projection disagreement")
        require(all((work / name).read_bytes() == (native.ROOT / "lean" / name).read_bytes()
                    for name in (proof, "PairProgram.lean")), "changed split proof")
        with TemporaryDirectory(dir=work) as directory:
            rust = Path(directory)
            files = {f"v{i}.rs": raw for i, raw in enumerate(codes)}
            files["positions.bin"] = data
            for key, raw in files.items():
                (rust / key).write_bytes(raw)
            debug, optimized = a1.rust_outputs(run, rust, lines, len(transcript))
            require(debug == optimized == transcript, "mutable pair disagreement")
            require(all((rust / key).read_bytes() == raw for key, raw in files.items())
                    and (rust / "__driver.rs").read_bytes() == "\n".join(lines).encode("ascii"),
                    "changed split tests")
        require(prepare(inputs["views.rs"], scope["subject"])[-1] == details, "changed split inputs")
    return details


def validate(observed):
    inputs = mutable_checks.sources(native.ROOT)
    subject = replay.identity(inputs)
    expected = prepare(inputs["views.rs"], subject)[-1]
    require(all(type(observed.get(name)) is dict and observed[name].get("subject") == subject
                for name in mutable_checks.PHASES) and canonical(observed.get(PHASE)) == canonical(expected),
            "missing or stale mutable selection")
