pub fn net(x: u8, y: u8) -> u8 {
    crate::common::difference(crate::correction::identity(x, y), y)
}
