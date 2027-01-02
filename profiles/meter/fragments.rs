#![forbid(unsafe_code)]

mod device;
mod monitor;
mod transport;
include!("credit.rs");
include!("remaining.rs");

fn main() {
    use std::io::Write;
    use transport::{Header, Sample, Transport};
    let input = std::fs::read("fragments.bin").unwrap();
    let mut cases = input.as_slice();
    let mut output = Vec::new();
    while !cases.is_empty() {
        let (size, rest) = cases.split_at(2);
        let count = u16::from_le_bytes(size.try_into().unwrap());
        let (events, rest) = rest.split_at(8 * usize::from(count));
        cases = rest;
        let mut transport = Transport::default();
        for &[epoch, tick, granted, ready, op, arg, tag, data] in events.as_chunks::<8>().0 {
            let sample = Sample {
                epoch,
                tick,
                granted: granted == 1,
                ready: ready == 1,
            };
            let reply = match op {
                0 => transport.restart(sample, arg),
                1 => transport.finish(sample, arg, data),
                2 => {
                    let before = transport.state();
                    let displaced = transport.start(Header {
                        epoch,
                        slot: arg,
                        tag,
                    });
                    assert_eq!(before.1, displaced);
                    assert_eq!(before.0, transport.state().0);
                    None
                }
                _ => unreachable!(),
            };
            let ((generation, time, deadline, slot), pending) = transport.state();
            output.extend(match reply {
                Some((valid, value)) => [valid as u8, value],
                None if op == 2 => [3, 0],
                None => [2, 0],
            });
            output.extend([generation, time, deadline]);
            output.extend(slot.to_le_bytes());
            output.extend(match pending {
                Some(h) => [1, h.epoch, h.slot, h.tag],
                None => [0; 4],
            });
        }
    }
    assert!(input.len() <= 1 << 20 && output.len() <= 1 << 20);
    std::io::stdout().write_all(&output).unwrap();
}
