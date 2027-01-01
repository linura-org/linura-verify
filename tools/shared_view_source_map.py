"""Source locations for the checked A9 program and its indexed-effect controls."""

from hashlib import sha256

from tools import r0
from tools.evidence import canonical
from tools.repository import require

FORMAT = "linura-verify.shared-source-map/v1"
SOURCE = "profiles/borrow/views.rs"
_NEEDLES = (
    ("loan_type", "pub struct Loan<'a>(&'a [u8]);"),
    ("acquire_signature", "pub fn acquire(owner: &[u8], start: usize, count: usize) -> Option<Loan<'_>> {"),
    ("checked_extent", "let end = start.checked_add(count)?;"),
    ("acquire_slice", "owner.get(start..end).map(Loan)"),
    ("subloan_method", "pub fn subloan(&self, start: usize, count: usize) -> Option<Loan<'_>> {"),
    ("read_method", "pub fn read(&self, index: usize) -> Option<u8> {"),
    ("release_method", "pub fn release(self) {}"),
    ("update_signature", "pub fn update(owner: &mut [u8], index: usize, value: u8) -> bool {"),
    ("update_get_mut", "if let Some(slot) = owner.get_mut(index) {"),
    ("update_assign", "*slot = value;"),
)


def map_source(path, data):
    """Use the same bounded parser that supplies programs to Lean."""
    from tools import view_program

    require(type(path) is str and path == SOURCE and type(data) is bytes
            and 0 < len(data) <= r0.MAX_SOURCE and data.isascii()
            and b"\r" not in data and data.endswith(b"\n"), "invalid shared source")
    parser = view_program.Parser(data)
    try:
        program = parser.extract()
    except r0.SourceError as error:
        raise ValueError("outside checked shared source") from error
    require(tuple(parser.sites) == tuple(label for label, _ in _NEEDLES), "incomplete shared source occurrence")
    # Only the actual primary fixture supplies the two indexed operands.
    # All control programs, including the paired mutation, still receive
    # their own decision from ViewProgram.accepts.
    require(program["indexedRead"] and program["indexedWrite"], "unchecked shared indices")
    spans = []
    for label, spelling in _NEEDLES:
        offset = parser.sites[label]
        code = spelling.encode("ascii")
        require(data.startswith(code, offset) and data.count(code) == 1, "changed shared source occurrence")
        line = 1 + data.count(b"\n", 0, offset)
        column = offset - data.rfind(b"\n", 0, offset)
        spans.append((label, line, column))
    return dict(format=FORMAT, path=path, source_sha256=sha256(data).hexdigest(),
                spans=spans, program=program, indices=parser.indices)


def validate(record, path, data):
    require(canonical(record) == canonical(map_source(path, data)), "shared source map is stale")
    return True


def coupled(data):
    """Keep both operations well-typed but send them to the same wrong byte."""
    record = map_source(SOURCE, data)
    (read, read_end), (write, write_end) = record["indices"]
    require(0 < read < read_end < write < write_end < len(data), "wrong shared operand order")
    return data[:read] + b"0" + data[read_end:write] + b"0" + data[write_end:]


def mutations(data):
    map_source(SOURCE, data)
    edits = (
        (b"let end = start.checked_add(count)?;", b"let end = start + count;"),
        (b"owner.get(start..end).map(Loan)", b"owner.get(start..end).map(|_| Loan(&[]))"),
        (b"*slot = value;", b"let _ = value;"),
    )
    out = []
    for old, new in edits:
        require(data.count(old) == 1, "shared mutation site is not unique")
        out.append(data.replace(old, new, 1))
    return tuple(out)
