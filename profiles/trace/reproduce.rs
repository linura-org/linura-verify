#![forbid(unsafe_code)]
include!("lib.rs");

// Deliberate observer error, reduced to one call without the grid driver.
fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    let observation = std::panic::catch_unwind(|| shift_u8(0, false));
    assert!(observation.is_err());
    println!("shift_u8 0 0 {}", observation.unwrap_or(0));
}
