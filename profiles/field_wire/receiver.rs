#![forbid(unsafe_code)]

// A standalone receiver. Neither the original byte slice nor a field count
// is available to this process.
use std::io::Write;

mod packet;
use packet::{Report, Terminal, receive};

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
