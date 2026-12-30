pub fn identity(x: u8, y: u8) -> u8 {
    if x > y {
        x + 0u8
    } else {
        x
    }
}
