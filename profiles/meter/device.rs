#![forbid(unsafe_code)]

use crate::{credit, remaining};

/// A complete frame has one operation byte and one payload byte.
#[derive(Default)]
pub struct Meter(u8);

impl Meter {
    pub fn receive(&mut self, tag: u8, data: u8) -> (bool, u8) {
        self.0 = match (tag, data) {
            (0, 0) => 0,
            (1, amount) => credit(self.0, amount),
            (2, amount) => remaining(self.0, amount),
            (3, 0) => self.0,
            _ => return (false, self.0),
        };
        (true, self.0)
    }
}
