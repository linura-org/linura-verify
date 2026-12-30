#![forbid(unsafe_code)]

mod field;
mod sequence;
use std::io::Write;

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
        let cursor = match report.end {
            Ok(pos) => {
                out.extend([4, 0]);
                pos
            }
            Err(error) => {
                let tag = match error.reason {
                    field::Error::ShortHeader => 0,
                    field::Error::LengthOverflow => 1,
                    field::Error::ShortPayload => 2,
                };
                out.extend([tag, error.depth]);
                error.offset
            }
        };
        out.extend(u32::try_from(cursor).unwrap().to_le_bytes());
    }
    std::io::stdout().write_all(&out).unwrap();
}
