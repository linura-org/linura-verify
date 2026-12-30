#![forbid(unsafe_code)]

mod device;
include!("credit.rs");
include!("remaining.rs");

fn main() {
    use std::io::Write;
    let input = std::fs::read("frames.bin").unwrap();
    let mut device = device::Meter::default();
    let mut output = Vec::with_capacity(input.len());
    let mut frames = input.chunks_exact(2);
    for frame in &mut frames {
        let (valid, value) = device.receive(frame[0], frame[1]);
        output.extend([valid as u8, value]);
    }
    assert!(frames.remainder().is_empty());
    std::io::stdout().write_all(&output).unwrap();
}
