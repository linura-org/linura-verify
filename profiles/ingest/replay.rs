#![forbid(unsafe_code)]

mod feed;
mod field;
mod fixed;
mod sequence;
use std::io::Write;

fn word(out: &mut Vec<u8>, value: usize) {
    out.extend(u32::try_from(value).unwrap().to_le_bytes());
}

fn visit<const N: usize>(prior: &[u8], data: &[u8], depth: u8, out: &mut Vec<u8>) {
    let mut buffer = fixed::Buffer::<N>::new();
    for &byte in prior {
        buffer.push(byte).unwrap();
    }
    let origin = buffer.as_slice().as_ptr();
    let (report, rest) = feed::feed(&mut buffer, data, depth);
    let offset = rest
        .as_ptr()
        .addr()
        .checked_sub(data.as_ptr().addr())
        .unwrap();
    assert!(std::ptr::eq(rest, &data[offset..offset + rest.len()]));
    word(out, offset);
    word(out, rest.len());
    let mut peak = 0;
    for field in report.fields {
        if field.depth != 0 {
            peak = peak.max(depth - field.depth + 1);
        }
        let start = field.offset + 2;
        assert_eq!(field.payload.as_ptr(), origin.wrapping_add(start));
        out.extend([3, field.depth]);
        word(out, field.offset);
        out.extend(u16::try_from(field.payload.len()).unwrap().to_le_bytes());
    }
    match report.end {
        Ok(pos) => {
            out.extend([4, 0]);
            word(out, pos);
        }
        Err(fault) => {
            let code = match fault.reason {
                field::Error::ShortHeader => 0,
                field::Error::LengthOverflow => 1,
                field::Error::ShortPayload => 2,
            };
            out.extend([code, fault.depth]);
            word(out, fault.offset);
        }
    }
    out.push(peak);
    let bytes = buffer.as_slice();
    out.push(u8::try_from(bytes.len()).unwrap());
    out.extend(bytes);
    for (i, &byte) in bytes.iter().enumerate() {
        assert_eq!(buffer.get(i), Some(byte));
    }
    assert_eq!(buffer.get(bytes.len()), None);
}

fn main() {
    let cases = std::fs::read("requests.bin").unwrap();
    let mut batch = cases.as_slice();
    let mut out = Vec::new();
    while !batch.is_empty() {
        let (header, bytes) = batch.split_first_chunk::<7>().unwrap();
        let size = u32::from_be_bytes(header[3..].try_into().unwrap());
        let (prior, offered) = bytes.split_at(usize::from(header[2]));
        let (data, rest) = offered.split_at(usize::try_from(size).unwrap());
        batch = rest;
        match header[0] {
            0 => visit::<0>(prior, data, header[1], &mut out),
            1 => visit::<1>(prior, data, header[1], &mut out),
            2 => visit::<2>(prior, data, header[1], &mut out),
            4 => visit::<4>(prior, data, header[1], &mut out),
            8 => visit::<8>(prior, data, header[1], &mut out),
            32 => visit::<32>(prior, data, header[1], &mut out),
            _ => panic!("unreviewed capacity"),
        }
    }
    std::io::stdout().write_all(&out).unwrap();
}
