#![forbid(unsafe_code)]

use crate::field::{self, Error, Field};

pub enum Demand<'a> {
    More(usize),
    Reject,
    Ready(Field<'a>),
}

/// A request concerns the next decision point, never the entire stream.
pub fn poll(input: &[u8]) -> Demand<'_> {
    match field::parse(input) {
        Err(Error::ShortHeader) => Demand::More(2 - input.len()),
        Err(Error::LengthOverflow) => Demand::Reject,
        Err(Error::ShortPayload) => {
            let count = usize::from(u16::from_le_bytes([input[0], input[1]]));
            Demand::More(count - (input.len() - 2))
        }
        Ok(field) => Demand::Ready(field),
    }
}
