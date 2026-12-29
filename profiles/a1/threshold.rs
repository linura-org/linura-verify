pub fn threshold(value: u8, limit: u8) -> u8 {
    if value > limit {
        value
    } else {
        0u8
    }
}
