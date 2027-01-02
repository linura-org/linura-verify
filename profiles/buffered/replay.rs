#![forbid(unsafe_code)]

mod bounded;
mod field;
mod fixed;
mod input;
mod sequence;
use std::io::Write;

fn scan<const N: usize>(depth: u8, bytes: &[u8], out: &mut Vec<u8>) {
    let mut buffer = fixed::Buffer::<N>::new();
    let mut rejected = 0u32;
    for (i, &byte) in bytes.iter().enumerate() {
        match buffer.push(byte) {
            Ok(()) => assert!(i < N),
            Err(returned) => {
                assert!(i >= N);
                assert_eq!(returned, byte);
                rejected += 1;
            }
        }
    }

    out.extend(rejected.to_le_bytes());
    let published = buffer.as_slice();
    out.push(u8::try_from(published.len()).unwrap());
    out.extend_from_slice(published);
    let input = input::select(&buffer, bytes);
    let report = sequence::parse(input, depth);
    let upper = usize::from(depth).min(input.len() / 2);
    let measured = bounded::parse(input, depth, upper).unwrap();
    let exact = bounded::parse(input, depth, measured.peak).unwrap();
    assert_eq!(measured, exact);
    assert!(exact.peak <= upper);
    if exact.peak != 0 {
        assert_eq!(bounded::parse(input, depth, exact.peak - 1), None);
    }
    for slots in 0..exact.peak {
        let point = bounded::diagnose(input, depth, slots).unwrap_err();
        let first = report
            .fields
            .iter()
            .find(|f| f.depth != 0 && usize::from(depth - f.depth) == slots)
            .unwrap();
        assert_eq!(point.offset, first.offset);
        assert_eq!(point.depth, first.depth);
        assert_eq!(point.required, slots + 1);
    }
    assert_eq!(report.fields.len(), exact.fields.len());
    for (f, recorded) in report.fields.into_iter().zip(exact.fields) {
        assert_eq!((f.offset, f.payload.len(), f.depth), recorded);
        let start = f.offset + 2;
        let size = f.payload.len();
        assert!(std::ptr::eq(f.payload, &input[start..start + size]));
        out.extend([3, f.depth]);
        out.extend(u32::try_from(f.offset).unwrap().to_le_bytes());
        out.extend(u16::try_from(size).unwrap().to_le_bytes());
    }
    let position = match report.end {
        Ok(pos) => {
            assert_eq!(exact.fault, None);
            out.extend([4, 0]);
            pos
        }
        Err(fault) => {
            let code = match fault.reason {
                field::Error::ShortHeader => 0,
                field::Error::LengthOverflow => 1,
                field::Error::ShortPayload => 2,
            };
            assert_eq!(exact.fault, Some((fault.reason, fault.depth)));
            out.extend([code, fault.depth]);
            fault.offset
        }
    };
    assert_eq!(position, exact.cursor);
    out.extend(u32::try_from(position).unwrap().to_le_bytes());
    out.push(u8::try_from(exact.peak).unwrap());
}

fn main() {
    let data = std::fs::read("batch.bin").unwrap();
    let mut rest = data.as_slice();
    let mut out = Vec::new();
    while !rest.is_empty() {
        let (header, bytes) = rest.split_first_chunk::<6>().unwrap();
        let size = u32::from_be_bytes(header[2..].try_into().unwrap());
        let (input, next) = bytes.split_at(usize::try_from(size).unwrap());
        rest = next;
        match header[0] {
            0 => scan::<0>(header[1], input, &mut out),
            1 => scan::<1>(header[1], input, &mut out),
            2 => scan::<2>(header[1], input, &mut out),
            4 => scan::<4>(header[1], input, &mut out),
            8 => scan::<8>(header[1], input, &mut out),
            32 => scan::<32>(header[1], input, &mut out),
            _ => panic!("unexpected capacity"),
        }
    }
    std::io::stdout().write_all(&out).unwrap();
}
