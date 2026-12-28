//! Emit both R0 fixture results for every ordered byte pair. No admission logic.
#![forbid(unsafe_code)]

mod credit;
#[allow(clippy::implicit_saturating_sub, reason = "R0 excludes method calls")]
mod remaining;

use std::io::{self, Write};

fn main() -> io::Result<()> {
    let mut output = io::BufWriter::new(io::stdout().lock());
    for a in u8::MIN..=u8::MAX {
        for b in u8::MIN..=u8::MAX {
            output.write_all(&[credit::credit(a, b), remaining::remaining(a, b)])?;
        }
    }
    output.flush()
}

#[cfg(test)]
mod tests {
    use super::{credit::credit, remaining::remaining};

    #[test]
    fn checked_boundaries() {
        assert_eq!(credit(254, 1), 255);
        assert_eq!(credit(254, 2), 255);
        assert_eq!(remaining(5, 2), 3);
        assert_eq!(remaining(2, 5), 0);
    }
}
