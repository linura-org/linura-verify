#![forbid(unsafe_code)]

// A standalone receiver. Neither the original byte slice nor a field count
// is available to this process.
use std::io::Write;

struct Field {
    depth: u8,
    offset: u32,
    size: u16,
}

enum Terminal {
    ShortHeader(u8, u32),
    Overflow(u8, u32),
    ShortPayload(u8, u32),
    Success(u32),
}

struct Report {
    fields: Vec<Field>,
    end: Terminal,
}

fn receive(mut bytes: &[u8]) -> Option<(Report, &[u8])> {
    let mut fields = Vec::new();
    loop {
        let (&[tag, depth, a, b, c, d], tail) = bytes.split_first_chunk::<6>()?;
        let offset = u32::from_le_bytes([a, b, c, d]);
        let end = match tag {
            0 => Terminal::ShortHeader(depth, offset),
            1 => Terminal::Overflow(depth, offset),
            2 => Terminal::ShortPayload(depth, offset),
            3 => {
                let (size, rest) = tail.split_first_chunk::<2>()?;
                fields.push(Field {
                    depth,
                    offset,
                    size: u16::from_le_bytes(*size),
                });
                bytes = rest;
                continue;
            }
            4 if depth == 0 => Terminal::Success(offset),
            _ => return None,
        };
        return Some((Report { fields, end }, tail));
    }
}

impl Report {
    fn emit(&self, out: &mut Vec<u8>) {
        out.extend(b"[[");
        for (i, f) in self.fields.iter().enumerate() {
            if i > 0 {
                out.push(b',');
            }
            write!(out, "[{},{},{}]", f.depth, f.offset, f.size).unwrap();
        }
        let (tag, depth, cursor) = match self.end {
            Terminal::ShortHeader(d, c) => (0, d, c),
            Terminal::Overflow(d, c) => (1, d, c),
            Terminal::ShortPayload(d, c) => (2, d, c),
            Terminal::Success(c) => (4, 0, c),
        };
        write!(out, "],[{tag},{depth},{cursor}]]").unwrap();
    }
}

fn main() {
    // The test probes have external boundaries. Production-format reports
    // are concatenated without lengths or counts.
    let probes = std::fs::read("field-packets.bin").unwrap();
    let stream = std::fs::read("field-wire.bin").unwrap();
    assert!(stream.len() <= 1 << 20 && probes.len() <= 1 << 20);
    let mut out = Vec::new();
    out.extend(b"[[");
    let mut remaining = probes.as_slice();
    while !remaining.is_empty() {
        let (&len, tail) = remaining.split_first().unwrap();
        let (raw, next) = tail.split_at(usize::from(len));
        match receive(raw) {
            Some((report, [])) => report.emit(&mut out),
            _ => out.extend(b"null"),
        }
        remaining = next;
        if !remaining.is_empty() {
            out.push(b',');
        }
    }
    out.extend(b"],[");
    remaining = stream.as_slice();
    while !remaining.is_empty() {
        let (report, next) = receive(remaining).expect("incomplete or invalid report");
        report.emit(&mut out);
        remaining = next;
        if !remaining.is_empty() {
            out.push(b',');
        }
    }
    out.extend(b"]]\n");
    std::io::stdout().write_all(&out).unwrap();
}
