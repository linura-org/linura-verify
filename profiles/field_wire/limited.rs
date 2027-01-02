#![forbid(unsafe_code)]

//! Accept the current report only after the explicit stack traversal fits.
//! Packet offsets never select borrowed bytes, including on parser faults.
use crate::binding;
use crate::bounded::{self, Blocked};
use crate::packet::receive;
use crate::sequence::{Failure, Report, View};

fn bind<'a>(input: &'a [u8], raw: bounded::Report, packet: &[u8]) -> Option<Report<'a>> {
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
