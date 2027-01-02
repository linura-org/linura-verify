#![forbid(unsafe_code)]

//! Accept the current report only after the explicit stack traversal fits.
//! Packet offsets never select borrowed bytes, including on parser faults.
use crate::binding;
use crate::bounded::{self, Blocked};
use crate::packet::receive;
use crate::sequence::{Failure, Report, View};

fn fits(fields: usize, bytes: usize) -> bool {
    fields.checked_mul(8).and_then(|n| n.checked_add(6)) == Some(bytes)
}

fn bind<'a>(input: &'a [u8], raw: bounded::Report, packet: &[u8]) -> Option<Report<'a>> {
    // A report has one eight-byte record per scanned field and one
    // six-byte terminal. Refuse impossible lengths before allocating
    // any decoded descriptors, even when the packet is not well formed.
    if !fits(raw.fields.len(), packet.len()) {
        return None;
    }
    let (observed, []) = receive(packet)? else {
        return None;
    };
    let mut fields = Vec::with_capacity(raw.fields.len());
    for (offset, size, depth) in raw.fields {
        let start = offset.checked_add(2)?;
        let payload = input.get(start..start.checked_add(size)?)?;
        fields.push(View {
            offset,
            depth,
            payload,
        });
    }
    let end = match raw.fault {
        Some((reason, depth)) => Err(Failure {
            offset: raw.cursor,
            depth,
            reason,
        }),
        None => Ok(raw.cursor),
    };
    binding::compare(observed, Report { fields, end })
}

/// The continuation budget belongs to the source traversal. A blocked
/// child takes priority even over a packet with invalid framing.
pub fn checked<'a>(
    input: &'a [u8],
    depth: u8,
    slots: usize,
    packet: &[u8],
) -> Result<Option<Report<'a>>, Blocked> {
    let raw = match bounded::diagnose(input, depth, slots) {
        Ok(report) => report,
        Err(blocked) => return Err(blocked),
    };
    Ok(bind(input, raw, packet))
}

#[cfg(test)]
mod tests {
    use super::fits;

    #[test]
    fn exact_representable_lengths_only() {
        let last = (usize::MAX - 6) / 8;
        assert!(fits(0, 6));
        assert!(fits(last, usize::MAX - 1));
        assert!(!fits(last, usize::MAX));
        assert!(!fits(last + 1, 6));
        assert!(!fits(usize::MAX, usize::MAX - 1));
    }
}
