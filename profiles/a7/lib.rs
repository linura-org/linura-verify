#![forbid(unsafe_code)]

pub fn drain(mut x: u8, stride: u8) -> u8 {
    assert!(stride > 0);
    while x > 0 {
        x = if x > stride { x - stride } else { 0 };
    }
    x
}

pub fn fill(mut x: u8, limit: u8) -> u8 {
    while limit > x {
        x += 1;
    }
    x
}
