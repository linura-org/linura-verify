#![forbid(unsafe_code)]

use std::hint::black_box;

fn finish(view: &[u8], at: usize) -> u8 {
    black_box(view[at])
}

pub fn edit(bytes: &mut [u8], at: usize, value: u8) -> [u8; 3] {
    let first = black_box(&*bytes);
    let second = black_box(&*bytes);
    let _ = black_box((first.len(), second.len()));
    let old = finish(first, at);
    let again = finish(second, at);
    let slot = black_box(&mut bytes[at]);
    *slot = value;
    let changed = black_box(*slot);
    [old, again, changed]
}

pub fn grow(bytes: &mut Vec<u8>, extra: usize) {
    bytes.reserve_exact(extra);
}
