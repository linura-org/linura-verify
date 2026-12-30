#![forbid(unsafe_code)]

mod field;
use field::{Error, parse};
use std::io::Write;

fn main() {
    let cases = std::fs::read("fields.bin").unwrap();
    let mut input = cases.as_slice();
    let mut output = Vec::new();
    while !input.is_empty() {
        let (size, bytes) = input.split_first_chunk::<4>().unwrap();
        let (case, remaining) = bytes.split_at(u32::from_be_bytes(*size) as usize);
        input = remaining;
        match parse(case) {
            Err(Error::ShortHeader) => output.push(0),
            Err(Error::LengthOverflow) => output.push(1),
            Err(Error::ShortPayload) => output.push(2),
            Ok(value) => {
                let end = usize::from(value.consumed);
                assert!(std::ptr::eq(value.payload, &case[2..end]));
                assert!(std::ptr::eq(value.rest, &case[end..]));
                output.push(3);
                output.extend(value.consumed.to_le_bytes());
                output.extend(u16::try_from(value.payload.len()).unwrap().to_le_bytes());
                output.extend(value.payload);
                output.extend(value.rest);
            }
        }
    }
    std::io::stdout().write_all(&output).unwrap();
}
