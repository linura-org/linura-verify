#![forbid(unsafe_code)]

mod fixed;

use fixed::Buffer;
use std::io::Write;

fn record<const N: usize>(b: &Buffer<N>, output: &mut Vec<u8>) {
    let len = b.as_slice().len();
    output.extend(u16::try_from(len).unwrap().to_le_bytes());
    output.extend_from_slice(b.as_slice());
    for i in [len.saturating_sub(1), len, N, usize::from(u16::MAX)] {
        let byte = b.get(i);
        output.extend([u8::from(byte.is_some()), byte.unwrap_or(0)]);
    }
    assert_eq!(b.get(usize::MAX), None);
}

fn trial<const N: usize>(input: &[u8], output: &mut Vec<u8>) {
    let mut buffer = Buffer::<N>::new();
    record(&buffer, output);
    for &byte in input {
        let previous = buffer.as_slice();
        let base = previous.as_ptr();
        let len = previous.len();
        match buffer.push(byte) {
            Ok(()) => output.extend([1, 0]),
            Err(value) => {
                assert_eq!(len, N);
                assert_eq!(buffer.as_slice().len(), len);
                assert_eq!(buffer.as_slice().as_ptr(), base);
                output.extend([0, value]);
            }
        }
        record(&buffer, output);
    }
}

fn main() {
    let data = std::fs::read("pushes.bin").unwrap();
    let mut rest = data.as_slice();
    let mut output = Vec::new();
    while !rest.is_empty() {
        let cap = u16::from_le_bytes(rest[..2].try_into().unwrap());
        let count = u16::from_le_bytes(rest[2..4].try_into().unwrap());
        let (input, next) = rest[4..].split_at(usize::from(count));
        match cap {
            0 => trial::<0>(input, &mut output),
            1 => trial::<1>(input, &mut output),
            2 => trial::<2>(input, &mut output),
            7 => trial::<7>(input, &mut output),
            31 => trial::<31>(input, &mut output),
            32 => trial::<32>(input, &mut output),
            257 => trial::<257>(input, &mut output),
            _ => panic!("unreviewed capacity"),
        }
        rest = next;
    }
    std::io::stdout().write_all(&output).unwrap();
}
