"""B5. Interpret one closed Rust Vec client and replay its alias and D5 obligations."""

from dataclasses import dataclass
from hashlib import sha256

from tools import a1, a4, allocation_provenance as provenance, buffer_allocation, buffer_program, native, replay
from tools.benchmark import phase
from tools.evidence import canonical
from tools.repository import require

PHASE = "allocation.handles"
SIZES = ((1, 2), (8, 16), (19, 32), (64, 128))
DRIVERS = ("lean/AllocationHandles.lean", "tools/allocation_client.py", "tools/allocation_provenance.py",
           "tools/buffer_allocation.py", "tools/buffer_program.py", "tools/r0.py", "tools/a1.py")
# The fixed caller owns creation, call order, observation windows and final drop.
OBSERVER = {"trial.rs": "955bbb611f1862bd6c36130a9f2e6f3c3d205776898304578e2af623ade1357d",
            "meter.rs": "f6439546a8bd8a7d6403c4c92313196938f5824b8ce16cce228bfc38dec225f8"}


@dataclass(frozen=True)
class Program:
    first: int
    second: int
    invert: bool
    additional: int

    def trace(self, size, capacity):
        def edit(g, base):
            return (("share", g, base + 1), ("share", g, base + 2),
                    ("finish", g, base + self.first), ("finish", g, base + self.second),
                    ("borrow", g, base + 3), ("write", g, base + 3), ("close", g, base + 3))

        return (("alloc", 0, size), *edit(1, 0), ("grow", 1, capacity + self.additional),
                *edit(2, 3), ("drop", 2, 0))


class Parser(buffer_program.Parser):
    def handle(self):
        if self.word not in ("first", "second"):
            self.fail("unbound shared handle")
        return 1 if self.take()[0] == "first" else 2

    def extract(self):
        self.words("# ! [ forbid ( unsafe_code ) ] use std :: hint :: black_box ;")
        self.words("fn finish ( view : & [ u8 ] , at : usize ) -> u8 { black_box ( view [ at ] ) }")
        self.words("pub fn edit ( bytes : & mut [ u8 ] , at : usize , value : u8 ) -> [ u8 ; 3 ] {")
        self.words("let first = black_box ( & * bytes ) ; let second = black_box ( & * bytes ) ;")
        self.words("let _ = black_box ( ( first . len ( ) , second . len ( ) ) ) ;")
        self.words("let old = finish (")
        first = self.handle()
        self.words(", at ) ; let again = finish (")
        second = self.handle()
        self.words(", at ) ; let slot = black_box ( & mut bytes [ at ] ) ; * slot =")
        invert = self.word == "!"
        if invert:
            self.take("!")
        self.words("value ; let changed = black_box ( * slot ) ; [ old , again , changed ] }")
        self.words("pub fn grow ( bytes : & mut Vec < u8 > , extra : usize ) { bytes . reserve_exact ( extra")
        additional = 0
        if self.word == "+":
            self.take("+")
            additional = self.number()
        self.words(") ; }")
        if self.word or additional > 1:
            self.fail("outside allocation client", "UNSUPPORTED")
        return Program(first, second, invert, additional)


def variants(source):
    def replace(site, replacement):
        require(source.count(site) == 1, "review allocation mutation site")
        return source.replace(site, replacement)

    yield "baseline", source, Program(1, 2, False, 0)
    yield "reordered", replace(b"finish(first, at);\n    let again = finish(second, at);",
                               b"finish(second, at);\n    let again = finish(first, at);"), Program(2, 1, False, 0)
    yield "duplicate", replace(b"again = finish(second", b"again = finish(first"), Program(1, 1, False, 0)
    yield "wrong_byte", replace(b"*slot = value;", b"*slot = !value;"), Program(1, 2, True, 0)
    yield "extra_byte", replace(b"reserve_exact(extra)", b"reserve_exact(extra + 1)"), Program(1, 2, False, 1)


def cases():
    for n, cap in SIZES:
        for index in sorted({0, n // 2, n - 1}):
            for value in range(256):
                yield n, cap - n, index, value


def observation(program, n, extra, index, value):
    """Check all initialized bytes at each boundary, including immediately after growth."""
    cap = n + extra + program.additional
    a = value ^ (255 if program.invert else 0)
    b = a ^ 255
    data = bytearray(n)
    data[index] = a
    result = bytearray((0, 1, 0, 0, n, 0, n))
    result.extend(bytes((0, 0, a)) + bytes(6) + data)
    result.extend(bytes((0, 0, 1, 0, cap, n, cap)) + data)
    data[index] = b
    result.extend(bytes((a, a, b)) + bytes(6) + data)
    result.extend((0, 0, 0, 1, 0, cap))
    return bytes(result)


def controls(trace):
    # Keep a live alias serial and change just its generation.
    for i, (op, g, arg) in enumerate(trace):
        yield trace[:i] + ((op, g + 1, arg),)
        if g == 2:
            yield trace[:i] + ((op, 1, arg),)
    for count, event in (
        (1, ("grow", 1, 0)), (1, ("grow", 1, 2**64)), (2, ("borrow", 1, 2)),
        (2, ("grow", 1, 9)), (2, ("write", 1, 1)), (3, ("drop", 1, 0)),
        (4, ("finish", 1, 1)), (5, ("share", 1, 1)), (6, ("share", 1, 4)),
        (6, ("write", 1, 2)), (6, ("grow", 1, 12)), (8, ("close", 1, 3)),
        (9, ("borrow", 2, 3)), (9, ("alloc", 2, 1)), (17, ("share", 2, 7)),
    ):
        yield trace[:count] + (event,)


def accepts(trace):
    try:
        provenance.audit_handles(trace)
        return True
    except provenance.ProvenanceError:
        return False


def compliant(program, observation_bytes, reference):
    """Both the linear-use protocol and byte/resource contract must hold."""
    return (all(accepts(program.trace(*sizes)) for sizes in SIZES)
            and observation_bytes == reference)


def inputs():
    root = native.ROOT / "profiles"
    files = a4.read_crate(root / "generation")
    require(set(files) == {"trial.rs", "client.rs"}, "allocation client inventory")
    files["meter.rs"] = buffer_allocation.sources(root / "allocation")["meter.rs"]
    require(all(sha256(files[k]).hexdigest() == v for k, v in OBSERVER.items()), "allocation observer drift")
    return files | {path: (native.ROOT / path).read_bytes() for path in DRIVERS}


def prepare(units):
    rows = list(cases())
    data = b"".join(map(bytes, rows))
    require(len(rows) == len(set(rows)) == 2560, "generation corpus drift")
    products, checks, hashes = {}, {}, {}
    for name, source, expected in variants(units["client.rs"]):
        program = Parser(source).extract()
        require(program == expected, "allocation interpretation drift")
        for size, capacity in SIZES:
            trace = program.trace(size, capacity)
            for i in range(1, len(trace) + 1):
                checks[trace[:i]] = name != "duplicate" or i < 5
            if name == "baseline":
                for negative in controls(trace):
                    require(negative not in checks, "overlapping allocation control")
                    checks[negative] = False
            if name != "duplicate":
                require(provenance.audit_handles(trace) == (2, capacity + program.additional, False, 0, False),
                        "allocation terminal drift")
        answer = b"".join(observation(program, *row) for row in rows)
        require(len(answer) <= native.MAX_PACKET, "oversized allocation observations")
        products[name] = (source, answer)
        hashes[name] = replay.identity(dict(source=source, output=answer))
    baseline = products["baseline"][1]
    require(len({code for code, _ in products.values()}) == 5, "duplicate allocation client")
    require(len({answer for _, answer in products.values()}) == 3, "ineffective allocation control")
    require(products["duplicate"][1] == products["reordered"][1] == baseline,
            "handle edits changed observations")
    require(all(accepts(trace) == verdict for trace, verdict in checks.items()), "unexpected handle verdict")
    trials = [[dict(op=op, generation=g, arg=arg) for op, g, arg in trace] for trace in checks]
    packet, results = canonical(trials), canonical(list(checks.values()))
    require(len(packet) <= native.MAX_PACKET, "oversized handle packet")
    settings = canonical([native.HOST, native.lean_pin(), native.rust_pin(), "2024", [0, 3], True])
    scope = dict(subject=replay.identity(dict(units, settings=settings, variants=canonical(hashes))),
                 corpus=replay.identity(dict(data=data, packet=packet, results=results)),
                 trials=len(rows), clients=len(products), accepted=sum(checks.values()),
                 rejected=len(checks) - sum(checks.values()))
    return data, products, packet, results, scope


def validate(observed):
    require(canonical(observed.get(PHASE)) == canonical(prepare(inputs())[-1]),
            "missing or stale allocation handle measurements")


def exercise(compiler, root, work, run):
    units = inputs()
    data, products, packet, results, scope = prepare(units)
    work.mkdir()
    with phase(PHASE, **scope):
        stage, _, _, execute = native.lean_tools(compiler, root / "lean", work)
        module = stage("AllocationHandles")
        staged = {module: units["lean/" + module], "handles.json": packet, "meter.rs": units["meter.rs"],
                  "cycles.bin": data, "__driver.rs": units["trial.rs"].removesuffix(b"\n")}
        require((work / module).read_bytes() == staged[module], "stale handle checker")
        for file in ("handles.json", "meter.rs", "cycles.bin"):
            (work / file).write_bytes(staged[file])
        require(execute(module, cwd=work, limit=len(results)) == results, "allocation replay disagreement")
        for name, (source, expected) in products.items():
            (work / "client.rs").write_bytes(source)
            outputs = a1.rust_outputs(run, work, units["trial.rs"].decode("ascii").splitlines(), len(expected))
            for level, actual in zip((0, 3), outputs, strict=True):
                buffer_allocation.compare(actual, expected, name, level)
                program = Parser((work / "client.rs").read_bytes()).extract()
                require(compliant(program, actual, products["baseline"][1]) == (name in ("baseline", "reordered")),
                        "wrong combined allocation verdict")
                require(all((work / key).read_bytes() == value
                            for key, value in (staged | {"client.rs": source}).items()),
                        "allocation client staging drift")
        require(units == inputs(), "allocation client checkout drift")
