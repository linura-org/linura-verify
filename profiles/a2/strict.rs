pub fn strict(x: u8, y: u8) -> u8 {
    if x > y {
        x - y
    } else {
        0u8
    }
}
