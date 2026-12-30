#![forbid(unsafe_code)]

mod device;
mod monitor;
include!("credit.rs");
include!("remaining.rs");

fn main() {
    use monitor::{Action, Attempt, Monitor};
    use std::io::Write;
    let input = std::fs::read("attempts.bin").unwrap();
    let mut cases = input.as_slice();
    let mut output = Vec::new();
    while !cases.is_empty() {
        let (size, rest) = cases.split_at(2);
        let count = u16::from_le_bytes(size.try_into().unwrap());
        let (events, rest) = rest.split_at(8 * usize::from(count));
        cases = rest;
        let mut monitor = Monitor::default();
        for &[epoch, tick, granted, ready, op, arg, tag, data] in events.as_chunks::<8>().0 {
            let action = match op {
                0 => Action::Restart { expires: arg },
                1 => Action::Send {
                    sequence: arg,
                    tag,
                    data,
                },
                _ => unreachable!(),
            };
            let reply = monitor.receive(Attempt {
                epoch,
                tick,
                granted: granted == 1,
                ready: ready == 1,
                action,
            });
            let (generation, time, deadline, slot) = monitor.state();
            output.extend(match reply {
                Some((valid, value)) => [valid as u8, value],
                None => [2, 0],
            });
            output.extend([generation, time, deadline]);
            output.extend(slot.to_le_bytes());
        }
    }
    std::io::stdout().write_all(&output).unwrap();
}
