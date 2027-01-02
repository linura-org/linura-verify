#![forbid(unsafe_code)]

use crate::{fixed::Buffer, sequence};

pub fn feed<'store, 'batch, const N: usize>(
    buffer: &'store mut Buffer<N>,
    input: &'batch [u8],
    depth: u8,
) -> (sequence::Report<'store>, &'batch [u8]) {
    let mut used = 0;
    for &byte in input {
        if buffer.push(byte).is_err() {
            break;
        }
        used += 1;
    }
    (sequence::parse(buffer.as_slice(), depth), &input[used..])
}
