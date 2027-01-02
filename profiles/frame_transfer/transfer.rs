#![forbid(unsafe_code)]

use crate::append::append;
use crate::field;
use crate::fixed::Buffer;
use crate::sequence;

#[derive(Debug)]
pub enum Failure {
    Outer(field::Error),
    Nested(sequence::Failure),
    Full,
}

/// Publish exactly one validated payload. The inner offsets are relative
/// to the payload, and refusal leaves both arguments available for retry.
pub fn transfer<const N: usize>(
    input: &mut &[u8],
    output: &mut Buffer<N>,
    depth: u8,
) -> Result<(), Failure> {
    let frame = field::parse(*input).map_err(Failure::Outer)?;
    sequence::parse(frame.payload, depth)
        .end
        .map_err(Failure::Nested)?;
    if !append(output, frame.payload) {
        return Err(Failure::Full);
    }
    *input = frame.rest;
    Ok(())
}
