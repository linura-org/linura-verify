#![forbid(unsafe_code)]

mod append;
mod field;
mod fixed;
mod input;
mod sequence;

use std::io::Write;

fn exercise<const N: usize>(depth: u8, batches: [&[u8]; 3], out: &mut Vec<u8>) {
    let mut buffer = fixed::Buffer::<N>::new();
    for batch in batches {
        let accepted = append::append(&mut buffer, batch);
        let view = input::select(&buffer, batch);
        assert!(std::ptr::eq(view, buffer.as_slice()));
        assert_eq!(buffer.get(view.len()), None);
        out.extend([u8::from(accepted), u8::try_from(view.len()).unwrap()]);
        out.extend_from_slice(view);
        let report = sequence::parse(view, depth);
        for f in report.fields {
            let start = f.offset + 2;
            let end = start + f.payload.len();
            assert!(std::ptr::eq(f.payload, &view[start..end]));
            out.extend([3, f.depth]);
            out.extend(u32::try_from(f.offset).unwrap().to_le_bytes());
            out.extend(u16::try_from(f.payload.len()).unwrap().to_le_bytes());
        }
        let (tag, level, cursor) = match report.end {
            Ok(pos) => (4, 0, pos),
            Err(failure) => {
                let code = match failure.reason {
                    field::Error::ShortHeader => 0,
                    field::Error::LengthOverflow => 1,
                    field::Error::ShortPayload => 2,
                };
                (code, failure.depth, failure.offset)
            }
        };
        out.extend([tag, level]);
        out.extend(u32::try_from(cursor).unwrap().to_le_bytes());
    }
}

fn main() {
    let mut cases: &[u8] = include_bytes!("batches.bin");
    let mut out = Vec::new();
    while !cases.is_empty() {
        let (header, bytes) = cases.split_first_chunk::<14>().unwrap();
        let length = |i| u32::from_be_bytes(header[i..i + 4].try_into().unwrap()) as usize;
        let (first, rest) = bytes.split_at(length(2));
        let (second, rest) = rest.split_at(length(6));
        let (third, rest) = rest.split_at(length(10));
        let batches = [first, second, third];
        match header[0] {
            0 => exercise::<0>(header[1], batches, &mut out),
            1 => exercise::<1>(header[1], batches, &mut out),
            2 => exercise::<2>(header[1], batches, &mut out),
            4 => exercise::<4>(header[1], batches, &mut out),
            8 => exercise::<8>(header[1], batches, &mut out),
            32 => exercise::<32>(header[1], batches, &mut out),
            _ => panic!("unreviewed capacity"),
        }
        cases = rest;
    }
    std::io::stdout().write_all(&out).unwrap();
}
