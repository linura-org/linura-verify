#![forbid(unsafe_code)]

use crate::{credit, remaining, strict};

pub fn minimum(x: u8, y: u8) -> u8 {
    strict(x, remaining(x, y))
}

pub fn maximum(x: u8, y: u8) -> u8 {
    credit(y, remaining(x, y))
}

pub fn spread(x: u8, y: u8) -> u8 {
    remaining(maximum(x, y), minimum(x, y))
}

pub fn alternate(x: u8, y: u8) -> u8 {
    strict(maximum(x, y), minimum(x, y))
}

pub fn broken_maximum(x: u8, y: u8) -> u8 {
    strict(y, remaining(x, y))
}

pub fn broken_spread(x: u8, y: u8) -> u8 {
    remaining(broken_maximum(x, y), minimum(x, y))
}
