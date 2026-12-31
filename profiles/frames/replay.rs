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
        let exact = bounded::parse(data, depth, full.peak).unwrap();
        assert_eq!(exact, full);
        if full.peak > 0 {
            assert_eq!(bounded::parse(data, depth, full.peak - 1), None);
        }
        out.push(u8::try_from(exact.peak).unwrap());
        for (offset, size, level) in exact.fields {
            out.extend([3, level]);
            out.extend(u32::try_from(offset).unwrap().to_le_bytes());
            out.extend(u16::try_from(size).unwrap().to_le_bytes());
        }
        let (tag, level) = match exact.fault {
            Some((field::Error::ShortHeader, d)) => (0, d),
            Some((field::Error::LengthOverflow, d)) => (1, d),
            Some((field::Error::ShortPayload, d)) => (2, d),
            None => (4, 0),
        };
        out.extend([tag, level]);
        out.extend(u32::try_from(exact.cursor).unwrap().to_le_bytes());
    }
    io::stdout().lock().write_all(&out)
}
