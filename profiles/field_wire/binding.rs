//! Borrow only through the scanner. Decoded offsets never index the source.
use crate::field::Error;
use crate::packet::{Terminal, receive};
use crate::sequence::{self, Report};

fn terminal(result: &Result<usize, sequence::Failure>) -> Option<Terminal> {
    Some(match result {
        Ok(pos) => Terminal::Success(u32::try_from(*pos).ok()?),
        Err(fault) => {
            let at = u32::try_from(fault.offset).ok()?;
            match fault.reason {
                Error::ShortHeader => Terminal::ShortHeader(fault.depth, at),
                Error::LengthOverflow => Terminal::Overflow(fault.depth, at),
                Error::ShortPayload => Terminal::ShortPayload(fault.depth, at),
            }
        }
    })
}

/// The report certifies no payload contents. Return the current views, even
/// on a matching fault, only after consuming exactly one matching packet.
pub fn checked<'a>(input: &'a [u8], depth: u8, packet: &[u8]) -> Option<Report<'a>> {
    let (observed, []) = receive(packet)? else {
        return None;
    };
    let report = sequence::parse(input, depth);
    compare(observed, report)
}

pub(crate) fn compare<'a>(
    observed: crate::packet::Report,
    report: Report<'a>,
) -> Option<Report<'a>> {
    let same = observed.fields.len() == report.fields.len()
        && observed
            .fields
            .iter()
            .zip(&report.fields)
            .all(|(got, view)| {
                got.depth == view.depth
                    && got.offset as usize == view.offset
                    && usize::from(got.size) == view.payload.len()
            })
        && observed.end == terminal(&report.end)?;
    same.then_some(report)
}
