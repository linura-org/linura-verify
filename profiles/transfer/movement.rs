#![forbid(unsafe_code)]

use crate::owned::Buffer;

#[derive(Debug, PartialEq, Eq)]
pub enum Outcome {
    Empty,
    Full,
    Moved,
}

pub fn transfer<T, const A: usize, const B: usize>(
    source: &mut Buffer<T, A>,
    target: &mut Buffer<T, B>,
) -> Outcome {
    let Some(value) = source.pop() else {
        return Outcome::Empty;
    };
    if let Err(rejected) = target.push(value) {
        assert!(source.push(rejected).is_ok());
        return Outcome::Full;
    }
    Outcome::Moved
}
