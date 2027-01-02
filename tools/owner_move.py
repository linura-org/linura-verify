"""B1 transfer between distinct owned buffers with rollback on full."""

from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import a1, fixed_buffer, native, owned_buffer, owner_program, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "ownership.transfer"
SITES = {
    "rename": (b"value", b"candidate"),
    "fromEmpty": (b"return Outcome::Empty;", b"return Outcome::Full;"),
    "toTarget": (b"target.push(value)", b"source.push(value)"),
    "restore": (b"assert!(source.push(rejected).is_ok());", b"drop(rejected);"),
    "onFull": (b"return Outcome::Full;", b"return Outcome::Moved;"),
    "onMove": (b"    Outcome::Moved\n", b"    Outcome::Empty\n"),
}


class Parser(owner_program.Parser):
    def extract(self):
        self.words("""
            # ! [ forbid ( unsafe_code ) ] use crate :: owned :: Buffer ;
            # [ derive ( Debug , PartialEq , Eq ) ]
            pub enum Outcome { Empty , Full , Moved , }
            pub fn transfer < T , const A : usize , const B : usize > (
              source : & mut Buffer < T , A > , target : & mut Buffer < T , B > ,
            ) -> Outcome { let Some (
        """)
        value = self.local()
        if value in ("source", "target"):
            self.fail("shadowed transfer input")
        self.words(") = source . pop ( ) else { return Outcome ::")
        empty = self.word == "Empty"
        self.take("Empty" if empty else "Full")
        self.words("; } ; if let Err (")
        rejected = self.local()
        if rejected in ("source", "target", value):
            self.fail("shadowed rollback binding")
        self.words(") =")
        target = self.word == "target"
        self.take("target" if target else "source")
        self.words(f". push ( {value} ) {{")
        restore = self.word == "assert"
        if restore:
            self.words(f"assert ! ( source . push ( {rejected} ) . is_ok ( ) ) ;")
        else:
            self.words(f"drop ( {rejected} ) ;")
        self.words("return Outcome ::")
        full = self.word == "Full"
        self.take("Full" if full else "Moved")
        self.words("; } Outcome ::")
        move = self.word == "Moved"
        self.take("Moved" if move else "Empty")
        self.take("}")
        if self.word:
            self.fail("extra transfer effect")
        return dict(fromEmpty=empty, toTarget=target, restore=restore, onFull=full, onMove=move)


def cases():
    for a, b in product((0, 1, 2, 4), repeat=2):
        for x, y in product(range(a+1), range(b+1)):
            for n in range(4):
                for ops in product((0, 1), repeat=n):
                    yield a, b, x, y, bytes(ops)
    for x, y in ((127, 128), (126, 128), (127, 127)):
        yield 127, 128, x, y, bytes([1, 0, 0, 1]) * 8


def observe(a, b, x, y, ops, control):
    require(0 <= x <= a and 0 <= y <= b and x+y <= 255 and set(ops) <= {0, 1}, "invalid transfer")
    left, right = list(range(1, x+1)), list(range(x+1, x+y+1))
    out, dropped = bytearray(), []
    for forward in ops:
        src, dst, limit = (left, right, b) if forward else (right, left, a)
        if not src:
            code = int(control == "fromEmpty")
        elif control == "toTarget":
            code = 2
        elif len(dst) == limit:
            if control == "restore":
                dropped.append(src.pop())
            code = 2 if control == "onFull" else 1
        else:
            dst.append(src.pop())
            code = 0 if control == "onMove" else 2
        out.extend((code, len(left), *left, len(right), *right, len(dropped)))
    dropped.extend(reversed(left))
    dropped.extend(reversed(right))
    require(sorted(dropped) == list(range(1, x+y+1)), "lost owner token")
    out.extend(dropped)
    return bytes(out)


def prepare():
    fixture = owned_buffer.FIXTURE
    files = fixed_buffer.fixture_sources(fixture, ())
    owner = files["owned.rs"]
    previous = fixed_buffer.subject(fixed_buffer.fixture_inputs(fixture, native.ROOT), files)
    _, packet, decisions, dependency = owner_program.prepare(owner, previous)
    files.update(fixed_buffer.sources(native.ROOT / "profiles/transfer", ("movement.rs", "replay.rs")))
    raw = files["movement.rs"]
    codes = {"original": raw}
    for key, (original, changed) in SITES.items():
        require(raw.count(original) == (2 if key == "rename" else 1), "changed transfer site")
        codes[key] = raw.replace(original, changed)
    projections = []
    for key, code in codes.items():
        caller = Parser(code).extract()
        require(caller == {k: key != k for k in SITES if k != "rename"}, "wrong transfer projection")
        projections.append(caller)
    request = canonical(dict(owners=json.loads(packet), callers=projections))
    matrix = bytes(ok and all(c.values()) for ok in json.loads(decisions) for c in projections)
    require(len(matrix) == 84 and sum(matrix) == 6 and matrix[0], "incomplete transfer matrix")
    jobs = list(cases())
    data = b"".join(bytes((a, b, x, y, len(ops))) + ops for a, b, x, y, ops in jobs)
    reference = [observe(*case, "original") for case in jobs]
    outputs, effects = {}, {}
    for key in codes:
        rows = [observe(*case, key) for case in jobs]
        outputs[key] = b"".join(rows)
        effects[key] = sum(x != y for x, y in zip(rows, reference, strict=True))
    require(len(set(outputs.values())) == 6 and len(jobs) == 1818 and effects == {
        "original": 0, "rename": 0, "fromEmpty": 864, "toTarget": 1305,
        "restore": 563, "onFull": 563, "onMove": 952,
    }, "ineffective owner control")
    answer = matrix + outputs["original"]
    require(max(map(len, (answer, request, data, *outputs.values()))) <= native.MAX_PACKET, "large moves corpus")
    inputs = {path: (native.ROOT / path).read_bytes() for path in
              ("lean/OwnerMove.lean", "lean/OwnerMoveTests.lean", "tools/owner_move.py")}
    subject = replay.identity({**inputs, **files, **{"trial/" + k: v for k, v in codes.items()},
                               **{"oracle/" + k: v for k, v in outputs.items()},
                               "provider": canonical(dependency), "matrix": answer, "request": request, "cases": data})
    details = dict(subject=subject, provider=dependency["projection"], cases=len(jobs),
                   actions=sum(len(c[-1]) for c in jobs), tokens=sum(c[2]+c[3] for c in jobs),
                   changes=effects, pairs=len(matrix), accepted=sum(matrix))
    return files, codes, outputs, data, request, answer, details


def exercise(compiler, root, work, run):
    with phase(PHASE) as details:
        files, programs, outputs, data, request, answer, expected = prepare()
        stage, build, _, execute = native.lean_tools(compiler, root / "lean", work)
        for name, value in (("moves.json", request), ("moves.bin", data)):
            (work / name).write_bytes(value)
        build("OwnerMove")
        actual = execute(stage("OwnerMoveTests"), cwd=work, limit=len(answer))
        require(actual == answer and (work / "moves.json").read_bytes() == request
                and (work / "moves.bin").read_bytes() == data, "wrong transfer model")
        for module in (*owned_buffer.MODEL[:-1], "OwnerMove", "OwnerMoveTests"):
            name = module + ".lean"
            require((work / name).read_bytes() == (native.ROOT / "lean" / name).read_bytes(),
                    "changed transfer checker")
        lines = files["replay.rs"].decode("ascii").split("\n")
        for key, program in programs.items():
            with TemporaryDirectory(dir=work) as directory:
                rust = Path(directory)
                inputs = {"owned.rs": files["owned.rs"], "movement.rs": program, "moves.bin": data}
                for name, value in inputs.items():
                    (rust / name).write_bytes(value)
                slow, fast = a1.rust_outputs(run, rust, lines, len(outputs[key]))
                require(slow == fast == outputs[key] and (rust / "__driver.rs").read_bytes() == files["replay.rs"]
                        and all((rust / name).read_bytes() == raw for name, raw in inputs.items()),
                        f"wrong transfer client for {key}")
        require(prepare()[-1] == expected, "changed transfer scope")
        details.update(expected)


def validate(observed):
    expected = prepare()[-1]
    require(canonical(observed.get(PHASE)) == canonical(expected)
            and observed.get(owner_program.PHASE, {}).get("projection") == expected["provider"],
            "detached transfer evidence")
