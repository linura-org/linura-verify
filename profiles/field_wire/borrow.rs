#![forbid(unsafe_code)]
mod binding;
mod field;
mod packet;
mod sequence;

use std::io::Write;

fn main() {
    let sources = std::fs::read("sequences.bin").unwrap();
    let trials = std::fs::read("bindings.bin").unwrap();
    assert!(sources.len() <= 1 << 20 && trials.len() <= 1 << 20);
    let mut cases = sources.as_slice();
    let mut probes = trials.as_slice();
    let mut answer = Vec::new();
    while !cases.is_empty() {
        let (&[depth, a, b, c, d], tail) = cases.split_first_chunk().unwrap();
        let size = u32::from_be_bytes([a, b, c, d]) as usize;
        let (source, rest) = tail.split_at(size);
        cases = rest;
        let (&count, tail) = probes.split_first().unwrap();
        probes = tail;
        assert!(count > 0);
        for index in 0..count {
            let (len, tail) = probes.split_first_chunk().unwrap();
            let (packet, remaining) = tail.split_at(u16::from_le_bytes(*len).into());
            probes = remaining;
            let report = binding::checked(source, depth, packet);
            answer.push(u8::from(report.is_some()));
            if index == 0 {
                for view in report.unwrap().fields {
                    let start = view.offset + 2;
                    let bytes = &source[start..start + view.payload.len()];
                    assert!(std::ptr::eq(view.payload, bytes));
                    answer.extend(u16::try_from(bytes.len()).unwrap().to_le_bytes());
                    answer.extend(view.payload);
                }
            }
        }
    }
    assert!(probes.is_empty());
    std::io::stdout().write_all(&answer).unwrap();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn equal_metadata_borrows_current_bytes() {
        let report = [3, 0, 0, 0, 0, 0, 1, 0, 4, 0, 3, 0, 0, 0];
        for source in [[1, 0, 42], [1, 0, 99]] {
            let result = binding::checked(&source, 0, &report).unwrap();
            assert!(std::ptr::eq(result.fields[0].payload, &source[2..]));
        }
        assert!(binding::checked(&[1, 0, 42], 1, &report).is_none());
        assert!(binding::checked(&[0, 0, 42], 0, &report).is_none());
        assert!(binding::checked(&[1, 0, 42], 0, &[report, report].concat()).is_none());
        for len in 0..report.len() {
            assert!(binding::checked(&[1, 0, 42], 0, &report[..len]).is_none());
        }
    }
}
