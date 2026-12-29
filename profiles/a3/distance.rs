pub fn distance(x: u8, y: u8) -> u8 {
    let above: u8 = crate::available(x, y);
    let below: u8 = crate::shortfall(x, y);
    crate::credit(above, below)
}
