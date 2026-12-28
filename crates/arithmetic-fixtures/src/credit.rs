pub fn credit(used: u8, amount: u8) -> u8 {
    let room: u8 = 255u8 - used;
    if amount > room {
        255u8
    } else {
        used + amount
    }
}
