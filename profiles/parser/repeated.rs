#![forbid(unsafe_code)]

mod field;
mod sequence;
use std::io::Write;

fn terminal(end: Result<usize, sequence::Failure>) -> (u8, u8, usize) {
    match end {
        Ok(pos) => (4, 0, pos),
        Err(sequence::Failure {
            reason: field::Error::ShortHeader,
            depth,
            offset,
        }) => (0, depth, offset),
        Err(sequence::Failure {
            reason: field::Error::LengthOverflow,
            depth,
            offset,
        }) => (1, depth, offset),
        Err(sequence::Failure {
            reason: field::Error::ShortPayload,
            depth,
            offset,
        }) => (2, depth, offset),
    }
}

fn main() {
    let cases = std::fs::read("sequences.bin").unwrap();
    let mut input = cases.as_slice();
    let mut out = Vec::new();
    while !input.is_empty() {
        let (&depth, bytes) = input.split_first().unwrap();
        let (size, bytes) = bytes.split_first_chunk::<4>().unwrap();
        let (case, remaining) = bytes.split_at(u32::from_be_bytes(*size) as usize);
        input = remaining;
        let report = sequence::parse(case, depth);
        for view in report.fields {
            let start = view.offset + 2;
            let end = start + view.payload.len();
            assert!(std::ptr::eq(view.payload, &case[start..end]));
            out.extend([3, view.depth]);
            out.extend(u32::try_from(view.offset).unwrap().to_le_bytes());
            out.extend(u16::try_from(view.payload.len()).unwrap().to_le_bytes());
        }
        let (tag, level, cursor) = terminal(report.end);
        out.extend([tag, level]);
        out.extend(u32::try_from(cursor).unwrap().to_le_bytes());
    }
    std::io::stdout().write_all(&out).unwrap();
}

#[cfg(test)]
mod terminal_tests {
    use super::{field::Error, sequence::Failure, terminal};

    #[test]
    fn terminal_keeps_the_full_position_before_serialization() {
        assert_eq!(terminal(Ok(usize::MAX)), (4, 0, usize::MAX));
        for (reason, tag) in [
            (Error::ShortHeader, 0),
            (Error::LengthOverflow, 1),
            (Error::ShortPayload, 2),
        ] {
            let failure = Failure {
                reason,
                depth: u8::MAX,
                offset: usize::MAX,
            };
            assert_eq!(terminal(Err(failure)), (tag, u8::MAX, usize::MAX));
        }
    }
}
