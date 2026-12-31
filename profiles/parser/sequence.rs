#![forbid(unsafe_code)]

use crate::field::{self, Error};

#[derive(Debug)]
pub struct View<'a> {
    pub offset: usize,
    pub depth: u8,
    pub payload: &'a [u8],
}

#[derive(Debug, PartialEq, Eq)]
pub struct Failure {
    pub offset: usize,
    pub depth: u8,
    pub reason: Error,
}

pub struct Report<'a> {
    pub fields: Vec<View<'a>>,
    pub end: Result<usize, Failure>,
}

fn scan<'a>(
    mut data: &'a [u8],
    mut base: usize,
    depth: u8,
    fields: &mut Vec<View<'a>>,
) -> Result<usize, Failure> {
    while !data.is_empty() {
        let field = field::parse(data).map_err(|reason| Failure {
            offset: base,
            depth,
            reason,
        })?;
        fields.push(View {
            offset: base,
            depth,
            payload: field.payload,
        });
        if depth > 0 {
            scan(field.payload, base + 2, depth - 1, fields)?;
        }
        base += usize::from(field.consumed);
        data = field.rest;
    }
    Ok(base)
}

/// A value of zero selects opaque payloads. At greater depths each
/// payload must itself be a complete sequence. Views on failure only
/// describe the headers seen before the error, including their ancestors.
pub fn parse(input: &[u8], depth: u8) -> Report<'_> {
    let mut fields = Vec::new();
    let end = scan(input, 0, depth, &mut fields);
    Report { fields, end }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_payload_advances_to_the_next_field() {
        let bytes = [0, 0, 2, 0, 0, 0];
        let report = parse(&bytes, 1);
        assert_eq!(report.end, Ok(bytes.len()));
        assert_eq!(report.fields.len(), 3);
        assert!(std::ptr::eq(report.fields[0].payload, &bytes[2..2]));
        assert!(std::ptr::eq(report.fields[2].payload, &bytes[6..]));
    }

    #[test]
    fn nested_read_must_not_steal_a_sibling_byte() {
        let data = [2, 0, 1, 0, 0, 0];
        let report = parse(&data, 1);
        let failure = report.end.unwrap_err();
        assert_eq!(failure.offset, 2);
        assert_eq!(failure.depth, 0);
        assert_eq!(failure.reason, Error::ShortPayload);
        assert_eq!(report.fields.len(), 1);
    }

    #[test]
    fn inner_error_precedes_a_second_error_outside() {
        let data = [0, 0, 4, 0, 2, 0, 254, 255, 7];
        let report = parse(&data, 2);
        let failure = report.end.unwrap_err();
        assert_eq!(failure.offset, 6);
        assert_eq!(failure.reason, Error::LengthOverflow);
        assert_eq!(report.fields.len(), 3);
    }
}
