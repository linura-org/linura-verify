#![forbid(unsafe_code)]

use crate::fixed::Buffer;

/// A batch is all or nothing on normal return. Inspect the remaining
/// capacity before publishing any byte to the caller's buffer.
pub fn append<const N: usize>(buffer: &mut Buffer<N>, batch: &[u8]) -> bool {
    if batch.len() > N - buffer.as_slice().len() {
        return false;
    }
    for &byte in batch.iter() {
        if buffer.push(byte).is_err() {
            return false;
        }
    }
    true
}
