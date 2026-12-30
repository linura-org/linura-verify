#![forbid(unsafe_code)]

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    ShortHeader,
    LengthOverflow,
    ShortPayload,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Field<'a> {
    pub payload: &'a [u8],
    pub consumed: u16,
    pub rest: &'a [u8],
}

/// Consume one little-endian length-prefixed field. The protocol's consumed
/// count includes both header bytes and must also fit in a u16.
pub fn parse(input: &[u8]) -> Result<Field<'_>, Error> {
    let (header, bytes) = input.split_first_chunk::<2>().ok_or(Error::ShortHeader)?;
    let len = u16::from_le_bytes(*header);
    let consumed = len.checked_add(2).ok_or(Error::LengthOverflow)?;
    let (payload, rest) = bytes
        .split_at_checked(usize::from(len))
        .ok_or(Error::ShortPayload)?;
    Ok(Field {
        payload,
        consumed,
        rest,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_inputs_are_distinct() {
        assert_eq!(parse(&[]), Err(Error::ShortHeader));
        assert_eq!(parse(&[0]), Err(Error::ShortHeader));
        assert_eq!(parse(&[1, 0]), Err(Error::ShortPayload));
    }

    #[test]
    fn overflow_precedes_truncation() {
        assert_eq!(parse(&[254, 255]), Err(Error::LengthOverflow));
        assert_eq!(parse(&[255, 255]), Err(Error::LengthOverflow));
        assert_eq!(parse(&[253, 255]), Err(Error::ShortPayload));
    }

    #[test]
    fn chained_views_preserve_trailing_bytes() {
        let data = [1, 0, 42, 0, 0, 99];
        let first = parse(&data).unwrap();
        assert_eq!(first.consumed, 3);
        assert!(std::ptr::eq(first.payload, &data[2..3]));
        let next = parse(first.rest).unwrap();
        assert_eq!(next.consumed, 2);
        assert!(next.payload.is_empty());
        assert!(std::ptr::eq(next.rest, &data[5..]));
    }
}
