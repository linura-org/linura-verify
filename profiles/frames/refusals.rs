#![forbid(unsafe_code)]

mod bounded;
mod field;

use std::io::{self, Write};

fn main() -> io::Result<()> {
    let mut cases: &[u8] = include_bytes!("sequences.bin");
    let mut out = Vec::new();
    while !cases.is_empty() {
        let (&depth, bytes) = cases.split_first().unwrap();
        let (size, bytes) = bytes.split_first_chunk::<4>().unwrap();
        let (data, rest) = bytes.split_at(u32::from_be_bytes(*size) as usize);
        cases = rest;
        let full = bounded::parse(data, depth, usize::from(depth)).unwrap();
        for slots in 0..=full.peak {
            match bounded::diagnose(data, depth, slots) {
                Ok(report) => {
                    assert_eq!(report, full);
                    out.push(0);
                }
                Err(point) => {
                    out.extend([1, point.depth, u8::try_from(point.required).unwrap()]);
                    out.extend(u32::try_from(point.offset).unwrap().to_le_bytes());
                }
            }
        }
    }
    io::stdout().lock().write_all(&out)
}
