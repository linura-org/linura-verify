#![forbid(unsafe_code)]
mod binding;
mod bounded;
mod field;
mod limited;
#[path = "packet.rs"]
mod wire;

// Observe the actual entry to the same packet decoder used without
// instrumentation. A disabled length guard can leave every verdict intact.
mod packet {
    pub use crate::wire::{Report, Terminal};
    use std::cell::Cell;

    type Access = Option<(usize, usize)>;
    thread_local!(static OBSERVED: Cell<Option<Access>> = const { Cell::new(None) });

    pub fn begin() {
        assert!(OBSERVED.replace(Some(None)).is_none());
    }

    pub fn finish() -> Access {
        OBSERVED.take().unwrap()
    }

    pub fn receive(bytes: &[u8]) -> Option<(Report, &[u8])> {
        let result = crate::wire::receive(bytes);
        if let Some(prior) = OBSERVED.get() {
            assert!(prior.is_none(), "multiple packet reads");
            let count = result.as_ref().map_or(0, |(report, _)| report.fields.len());
            OBSERVED.set(Some(Some((bytes.len(), count))));
        }
        result
    }
}
mod sequence;

use std::io::Write;

fn stress(routing: &mut Vec<u8>) {
    // All packets fit in one MiB. The largest consists entirely of
    // valid field records followed by a well-formed success terminal.
    let mut over = [3, 0, 0, 0, 0, 0, 0, 0].repeat(120_000);
    over.extend([4, 0, 0, 0, 0, 0]);
    let input = [0, 0, 0, 0];
    let real = [
        3, 0, 0, 0, 0, 0, 0, 0, 3, 0, 2, 0, 0, 0, 0, 0, 4, 0, 4, 0, 0, 0,
    ];
    // Every cut, a doubled packet, a valid early terminal with ignored
    // padding, a final field missing its size and three long records.
    let mut bad = real;
    bad[0] = 4;
    let mut short = real;
    short[16] = 3;
    let mut test = |bytes: &[u8], depth, packet: &[u8], expected| {
        packet::begin();
        let outcome = limited::checked(bytes, depth, 0, packet);
        assert_eq!(
            match outcome {
                Err(_) => 0,
                Ok(None) => 0,
                Ok(Some(_)) => 1,
            },
            expected
        );
        let access = packet::finish();
        let mut count = 0;
        if let Some((n, fields)) = access {
            assert_eq!(n, packet.len());
            count = u32::try_from(fields).unwrap();
        }
        routing.push(u8::from(access.is_some()));
        routing.extend(count.to_le_bytes());
    };
    for cut in 0..=real.len() {
        test(&input, 0, &real[..cut], u8::from(cut == real.len()));
    }
    test(&input, 0, &[real, real].concat(), 0);
    test(&input, 0, &bad, 0);
    test(&input, 0, &short, 0);
    test(&[], 0, &over, 0);
    test(&input, 0, &over[..over.len() - 1], 0);
    test(&[2, 0, 0, 0], 2, &over, 0);
}

fn main() {
    let sources = std::fs::read("sequences.bin").unwrap();
    let trials = std::fs::read("bindings.bin").unwrap();
    let limits = std::fs::read("peaks.bin").unwrap();
    assert!(sources.len() <= 1 << 20 && trials.len() <= 1 << 20 && limits.len() <= 1 << 20);
    let mut cases = sources.as_slice();
    let mut probes = trials.as_slice();
    let mut answer = Vec::new();
    let mut routing = Vec::new();
    for peak in limits {
        let (&[depth, a, b, c, d], tail) = cases.split_first_chunk().unwrap();
        let size = u32::from_be_bytes([a, b, c, d]) as usize;
        let (source, rest) = tail.split_at(size);
        cases = rest;
        let (&count, tail) = probes.split_first().unwrap();
        probes = tail;
        assert!(count > 0 && peak <= depth);
        // Check the independently supplied endpoint before driving any trials.
        assert_eq!(
            bounded::parse(source, depth, peak.into()).unwrap().peak,
            usize::from(peak)
        );
        for index in 0..count {
            let (len, tail) = probes.split_first_chunk().unwrap();
            let (packet, remaining) = tail.split_at(u16::from_le_bytes(*len).into());
            probes = remaining;
            assert_eq!(
                binding::checked(source, depth, packet).is_some(),
                index == 0
            );
            for slots in 0..=peak {
                packet::begin();
                let result = limited::checked(source, depth, slots.into(), packet);
                let access = packet::finish();
                if let Some((bytes, _)) = access {
                    assert_eq!(bytes, packet.len());
                }
                routing.push(u8::from(access.is_some()));
                match result {
                    Err(blocked) => {
                        answer.extend([2, blocked.depth, u8::try_from(blocked.required).unwrap()]);
                        answer.extend(u32::try_from(blocked.offset).unwrap().to_le_bytes());
                    }
                    Ok(None) => answer.push(0),
                    Ok(Some(report)) => {
                        answer.push(1);
                        let original = binding::checked(source, depth, packet).unwrap();
                        assert_eq!(original.end, report.end);
                        assert_eq!(original.fields.len(), report.fields.len());
                        for (expected, actual) in original.fields.iter().zip(report.fields) {
                            assert_eq!(
                                (actual.depth, actual.offset),
                                (expected.depth, expected.offset)
                            );
                            answer.push(u8::from(std::ptr::eq(expected.payload, actual.payload)));
                            answer
                                .extend(u16::try_from(actual.payload.len()).unwrap().to_le_bytes());
                            answer.extend(actual.payload);
                        }
                    }
                }
            }
        }
    }
    stress(&mut routing);
    answer.extend(routing);
    assert!(cases.is_empty() && probes.is_empty() && answer.len() <= 1 << 20);
    std::io::stdout().write_all(&answer).unwrap();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn block_before_packet_checks_even_for_empty_children() {
        let input = [0, 0, 4, 0, 2, 0, 254, 255];
        let report = [
            3, 2, 0, 0, 0, 0, 0, 0, 3, 2, 2, 0, 0, 0, 4, 0, 3, 1, 4, 0, 0, 0, 2, 0, 1, 0, 6, 0, 0,
            0,
        ];
        for cut in 0..=report.len() {
            for (slots, offset, depth) in [(0, 0, 2), (1, 4, 1)] {
                let Err(block) = limited::checked(&input, 2, slots, &report[..cut]) else {
                    panic!("no refusal")
                };
                assert_eq!(
                    (block.offset, block.depth, block.required),
                    (offset, depth, slots + 1)
                );
            }
            assert_eq!(
                limited::checked(&input, 2, 2, &report[..cut])
                    .unwrap()
                    .is_some(),
                cut == report.len()
            );
        }
        let accepted = limited::checked(&input, 2, usize::MAX, &report)
            .unwrap()
            .unwrap();
        assert_eq!(accepted.end.unwrap_err().offset, 6);
        assert!(std::ptr::eq(accepted.fields[0].payload, &input[2..2]));
        assert!(std::ptr::eq(accepted.fields[2].payload, &input[6..]));
        assert!(
            limited::checked(&input, 2, 2, &[report, report].concat())
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn same_shape_yields_the_current_bytes() {
        let record = [3, 0, 0, 0, 0, 0, 1, 0, 4, 0, 3, 0, 0, 0];
        for byte in 0..=255 {
            let input = [1, 0, byte];
            let checked = limited::checked(&input, 0, 0, &record).unwrap().unwrap();
            assert!(std::ptr::eq(checked.fields[0].payload, &input[2..]));
            assert_eq!(checked.fields[0].payload, [byte]);
        }
    }
}
