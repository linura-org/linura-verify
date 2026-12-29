pub fn shift(value: u8, goal: u8) -> u8 {
    if goal > value {
        value + 1u8
    } else {
        value
    }
}
