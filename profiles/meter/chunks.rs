#![forbid(unsafe_code)]

mod device;
mod stream;
include!("credit.rs");
include!("remaining.rs");

// Development corpus transport only. Boundaries are explicit, even for
// empty chunks and empty streams. A tag of zero remains distinguishable.
fn length(input: &mut &[u8]) -> usize {
    let (bytes, rest) = input.split_at(2);
    *input = rest;
    u16::from_le_bytes([bytes[0], bytes[1]]) as usize
}

fn main() {
    use std::io::Write;
    let data = std::fs::read("chunks.bin").unwrap();
    let mut input = data.as_slice();
    let mut output = Vec::new();
    while !input.is_empty() {
        let mut receiver = stream::Receiver::default();
        for _ in 0..length(&mut input) {
            let size = length(&mut input);
            let (chunk, rest) = input.split_at(size);
            input = rest;
            let pending = receiver.feed(chunk, |ok, value| output.extend([ok as u8, value]));
            output.extend(match pending {
                None => [2, 0],
                Some(tag) => [3, tag],
            });
        }
        output.extend(match receiver.finish() {
            Ok(()) => [4, 0],
            Err(tag) => [5, tag],
        });
    }
    std::io::stdout().write_all(&output).unwrap();
}
