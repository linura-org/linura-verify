#![forbid(unsafe_code)]

use crate::fixed::Buffer;

pub fn select<'a, const N: usize>(_buffer: &'a Buffer<N>, _batch: &'a [u8]) -> &'a [u8] {
    _buffer.as_slice()
}
