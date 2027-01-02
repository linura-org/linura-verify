#![forbid(unsafe_code)]
mod copying;
mod views;

use std::io::Write;

fn main() {
    let input = include_bytes!("positions.bin");
    assert!(input.len() <= 1 << 20 && input.len() % 40 == 0);
    let mut out = Vec::new();
    for row in input.chunks_exact(40) {
        let field = |i: usize| usize::from_le_bytes(row[i..i + 8].try_into().unwrap());
        let n = field(0);
        assert!(n <= 256);
        let mut owner: Vec<_> = (0..n).map(|i| i as u8).collect();
        let ok = copying::copy(&mut owner, (field(8), field(16)), (field(24), field(32)));
        out.push(u8::from(ok));
        out.extend(owner);
    }
    assert!(out.len() <= 1 << 20);
    std::io::stdout().write_all(&out).unwrap();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_orders_and_repeated_values() {
        let mut owner = [0, 0, 255, 7, 7, 1, 2];
        assert!(copying::copy(&mut owner, (3, 3), (0, 3)));
        assert_eq!(owner, [7, 7, 1, 7, 7, 1, 2]);
        assert!(copying::copy(&mut owner, (0, 3), (4, 3)));
        assert_eq!(owner, [7, 7, 1, 7, 7, 7, 1]);
    }

    #[test]
    fn reject_before_the_first_write() {
        let mut owner = [1, 2, 3, 4, 5];
        for (src, dst) in [
            ((0, 2), (4, 1)),
            ((0, 1), (2, 2)),
            ((1, 2), (2, 2)),
            ((1, 2), (4, 2)),
            ((usize::MAX, 1), (0, 1)),
            ((0, usize::MAX), (1, usize::MAX)),
        ] {
            assert!(!copying::copy(&mut owner, src, dst));
            assert_eq!(owner, [1, 2, 3, 4, 5]);
        }
        assert!(copying::copy(&mut owner, (2, 0), (5, 0)));
        assert!(!copying::copy(&mut owner, (2, 0), (6, 0)));
        assert_eq!(owner, [1, 2, 3, 4, 5]);
    }
}
