#![forbid(unsafe_code)]

mod append;
mod field;
mod fixed;
mod sequence;
mod transfer;

use std::io::Write;
use transfer::Failure;

fn reason(e: field::Error) -> u8 {
    match e {
        field::Error::ShortHeader => 0,
        field::Error::LengthOverflow => 1,
        field::Error::ShortPayload => 2,
    }
}

fn run<const N: usize>(data: &[u8], initial: &[u8], depth: u8, out: &mut Vec<u8>) {
    let mut buffer = fixed::Buffer::<N>::new();
    for &byte in initial {
        buffer.push(byte).unwrap();
    }
    let mut input = data;
    for _ in 0..2 {
        let start = input;
        let (tag, level, offset) = match transfer::transfer(&mut input, &mut buffer, depth) {
            Err(Failure::Outer(e)) => (reason(e), 0, 0),
            Err(Failure::Nested(e)) => (3 + reason(e.reason), e.depth, e.offset),
            Err(Failure::Full) => (6, 0, 0),
            Ok(()) => (7, 0, 0),
        };
        let consumed = start.len() - input.len();
        assert!(std::ptr::eq(input, &start[consumed..]));
        let view = buffer.as_slice();
        assert_eq!(buffer.get(view.len()), None);
        out.extend([tag, level]);
        out.extend(u32::try_from(offset).unwrap().to_be_bytes());
        out.extend(u32::try_from(input.len()).unwrap().to_be_bytes());
        out.push(u8::try_from(view.len()).unwrap());
        out.extend_from_slice(view);
    }
}

fn main() {
    let mut cases: &[u8] = include_bytes!("frames.bin");
    let mut out = Vec::new();
    while !cases.is_empty() {
        let (header, bytes) = cases.split_first_chunk::<7>().unwrap();
        let size = u32::from_be_bytes(header[3..].try_into().unwrap()) as usize;
        let (initial, bytes) = bytes.split_at(usize::from(header[2]));
        let (data, rest) = bytes.split_at(size);
        match header[0] {
            0 => run::<0>(data, initial, header[1], &mut out),
            1 => run::<1>(data, initial, header[1], &mut out),
            2 => run::<2>(data, initial, header[1], &mut out),
            4 => run::<4>(data, initial, header[1], &mut out),
            8 => run::<8>(data, initial, header[1], &mut out),
            32 => run::<32>(data, initial, header[1], &mut out),
            _ => panic!("unreviewed capacity"),
        }
        cases = rest;
    }
    std::io::stdout().write_all(&out).unwrap();
}
