#![forbid(unsafe_code)]

mod demand;
mod field;
use demand::{Demand, poll};
use std::io::Write;

fn inspect(input: &[u8]) -> (u8, usize) {
    match poll(input) {
        Demand::More(n) => (0, n),
        Demand::Reject => (1, 0),
        Demand::Ready(field) => {
            let used = usize::from(field.consumed);
            assert!(std::ptr::eq(field.payload, &input[2..used]));
            assert!(std::ptr::eq(field.rest, &input[used..]));
            (2, used)
        }
    }
}

// Read no more than the next requested amount. An exhausted input can
// remain incomplete. A following message cannot cure a bad length.
fn receive(input: &[u8], mut seen: usize) -> Option<(u8, usize)> {
    for _ in 0..3 {
        let signal = inspect(&input[..seen]);
        if signal.0 != 0 || seen == input.len() {
            return Some(signal);
        }
        let end = seen.checked_add(signal.1)?;
        if end <= seen
            || end > usize::from(u16::MAX)
            || (end <= input.len() && inspect(&input[..end - 1]) != (0, 1))
        {
            return None;
        }
        seen = end.min(input.len());
    }
    None
}

fn main() {
    let mut cases: &[u8] = include_bytes!("fields.bin");
    let mut out = Vec::new();
    while !cases.is_empty() {
        let (header, bytes) = cases.split_first_chunk::<4>().unwrap();
        let (input, rest) = bytes.split_at(u32::from_be_bytes(*header) as usize);
        cases = rest;
        let signal = inspect(input);
        let mut valid = signal != (0, 0);
        for start in [0, 1, 2, input.len().saturating_sub(1)] {
            valid &= receive(input, start.min(input.len())) == Some(signal);
        }
        out.push(u8::from(valid));
        out.push(signal.0);
        out.extend(u16::try_from(signal.1).unwrap().to_le_bytes());
    }
    std::io::stdout().write_all(&out).unwrap();
}
