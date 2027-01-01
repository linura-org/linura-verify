"""Compare prefix ownership at a cut with release events on each exit."""

from dataclasses import dataclass

from tools import fixed_buffer, native, owned_buffer
from tools.repository import require

MODEL = (*owned_buffer.MODEL[:-1], "PartialBuffer", "PartialRecords", "PartialBufferTests")
RUST = ("guard.rs", "corpus.rs")
IMPORTS = (("ownership", owned_buffer.RUST, "owned.rs"),)
DRIVERS = (*owned_buffer.DRIVERS, "tools/partial_buffer.py")
FIXTURE = fixed_buffer.Fixture("cleanup", "Partial buffer", MODEL, RUST, DRIVERS, "cuts.bin")
NORMAL, UNWIND, ABORT, UNKNOWN = 0, 1, 2, 255
COMPLETE, BEFORE, STAGED, FULL = range(4)
COUNTS = dict(cases=1280, unwinds=320, aborts=320, unknown=320, partial=632, staged=440, rejected=240,
              normal_faults=280, unwind_faults=280)


@dataclass(frozen=True)
class Cut:
    capacity: int
    planned: int
    attempts: int
    stage: bool
    exit: int

    def request(self):
        require(all(type(v) is int and 0 <= v < 256 for v in
                    (self.capacity, self.planned, self.attempts, self.exit))
                and type(self.stage) is bool, "invalid constructor cut")
        return bytes((self.capacity, self.planned, self.attempts, self.stage, self.exit))

    def observe(self, *, copies=1):
        """One-based token identities. Predict the partition by arithmetic."""
        self.request()
        require(type(copies) is int and copies in (0, 1, 2), "invalid control")
        held = min(self.capacity, self.planned, self.attempts)
        if held == self.planned:
            stop = COMPLETE
        elif held < self.attempts:
            stop = FULL
        else:
            stop = STAGED if self.stage else BEFORE
        pending = held + 1 if stop in (STAGED, FULL) else 0
        issued = max(pending, held)
        result = bytes((stop, pending, self.planned - issued, held, *range(1, held + 1)))
        live = bytes(range(issued, 0, -1))
        if self.exit == ABORT:
            return result + bytes((ABORT, 0, issued)) + live
        if self.exit not in (NORMAL, UNWIND):
            return result + bytes([UNKNOWN])
        # Only the first issued token has a faulty guard in the controls.
        if live:
            live = live[:-1] + bytes([1]) * copies
        return result + bytes((self.exit, len(live), *live, 0))

    def inspect(self, observation):
        require(type(observation) is bytes and observation == self.observe(), "wrong ownership observation")
        if self.exit == ABORT:
            return "abort"
        return "cleaned" if self.exit in (NORMAL, UNWIND) else "unknown"


def cases():
    for capacity in (0, 1, 2, 4, 8):
        for planned in range(capacity + 4):
            for attempts in range(planned + 1):
                for stage in (False, True):
                    for tag in (NORMAL, UNWIND, ABORT, UNKNOWN):
                        yield Cut(capacity, planned, attempts, stage, tag)


def corpus():
    inputs, good, skipped, repeated = (bytearray() for _ in range(4))
    counts = dict(cases=0, unwinds=0, aborts=0, unknown=0, partial=0, staged=0, rejected=0,
                  normal_faults=0, unwind_faults=0)
    for cut in cases():
        inputs.extend(cut.request())
        answer, skip, repeat = (cut.observe(copies=n) for n in (1, 0, 2))
        good.extend(answer)
        skipped.extend(skip)
        repeated.extend(repeat)
        counts["cases"] += 1
        counts["unwinds"] += cut.exit == UNWIND
        counts["aborts"] += cut.exit == ABORT
        counts["unknown"] += cut.exit == UNKNOWN
        counts["partial"] += 0 < answer[3] < cut.capacity
        counts["staged"] += answer[0] == STAGED
        counts["rejected"] += answer[0] == FULL
        if skip != answer or repeat != answer:
            require(cut.exit in (NORMAL, UNWIND) and len({skip, repeat, answer}) == 3,
                    "inconsistent cleanup fault")
            counts["normal_faults" if cut.exit == NORMAL else "unwind_faults"] += 1
    require(counts == COUNTS, "incomplete cleanup trials")
    require(max(map(len, (inputs, good, skipped, repeated))) <= native.MAX_PACKET, "oversized cleanup corpus")
    return bytes(inputs), bytes(good), bytes(skipped), bytes(repeated), counts


def controls(source):
    original = b"drop(token);"
    require(source.count(original) == 1, "review the cleanup control")
    # Repeating the identity is safe. Rust never destroys the same object twice.
    for replacement in (b"if token.id == 1 { std::mem::forget(token); } else { drop(token); }",
                        b"if token.id == 1 { drop(Token { id: token.id, releases: token.releases }); } drop(token);"):
        yield source.replace(original, replacement)


def validate(observed):
    fixed_buffer.validate_phases(observed, FIXTURE.phases(), COUNTS)


def exercise(compiler, root, work, run):
    from tools import guard_program
    fixed_buffer.run_fixture(compiler, root, work, run, FIXTURE, corpus(), controls, imports=IMPORTS,
                             projection=guard_program.exercise)
