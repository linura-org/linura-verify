#![deny(unsafe_code, unsafe_op_in_unsafe_fn)]

mod client;
#[allow(unsafe_code)]
mod meter;

use meter::measure;
use std::hint::black_box;
use std::io::Write;

fn trial(output: &mut Vec<u8>, n: usize, extra: usize, at: usize, value: u8) {
    let (mut bytes, creation) = measure(|| black_box(vec![0_u8; n]));
    output.extend(creation);
    output.push(u8::try_from(bytes.capacity()).unwrap());

    let (before, update) = measure(|| client::edit(&mut bytes, at, value));
    output.extend(before);
    output.extend(update);
    output.extend_from_slice(&bytes);

    let (_, growth) = measure(|| client::grow(black_box(&mut bytes), black_box(extra)));
    output.extend(growth);
    output.push(u8::try_from(bytes.capacity()).unwrap());
    output.extend_from_slice(&bytes);

    let (after, rewrite) = measure(|| client::edit(&mut bytes, at, !value));
    output.extend(after);
    output.extend(rewrite);
    output.extend_from_slice(&bytes);
    let (_, cleanup) = measure(|| drop(black_box(bytes)));
    output.extend(cleanup);
}

fn main() {
    let inputs = std::fs::read("cycles.bin").unwrap();
    let mut output = Vec::new();
    for row in inputs.chunks_exact(4) {
        trial(
            &mut output,
            usize::from(row[0]),
            usize::from(row[1]),
            usize::from(row[2]),
            row[3],
        );
    }
    assert!(inputs.len().is_multiple_of(4));
    std::io::stdout().write_all(&output).unwrap();
}
