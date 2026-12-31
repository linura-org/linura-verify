#![forbid(unsafe_code)]

use std::io::{self, Write};

// Report the first failing addition independently of the wrapping path.
fn mix(x: u8, right: u8) -> [u8; 3] {
    let wrapped = x.wrapping_add(x).wrapping_add(right);
    match x.checked_add(x) {
        None => [1, 0, wrapped],
        Some(twice) => match twice.checked_add(right) {
            None => [2, 0, wrapped],
            Some(result) => [0, result, wrapped],
        },
    }
}

// CPU reference for the numerical pass over successful G1 launches.
// The supplied buffer carries the original data, width, pad and output capacity.
fn stencil(input: &[u8], width: usize, pad: u8, capacity: usize, out: &mut Vec<u8>) {
    assert!((1..=16).contains(&width));
    assert!(input.len() <= capacity && capacity <= 256);
    assert!(input.len().div_ceil(width) * width <= 256);
    out.push(0);
    let flag = out.len();
    out.push(1);
    for (index, &value) in input.iter().enumerate() {
        let local = index % width;
        let peer = if local + 1 == width {
            index - local
        } else {
            index + 1
        };
        let right = input.get(peer).copied().unwrap_or(pad);
        let row = mix(value, right);
        if row[0] != 0 {
            out[flag] = 0;
        }
        out.extend_from_slice(&row);
    }
    for _ in input.len()..capacity {
        out.extend_from_slice(&[3, 0, 0]);
    }
}

fn main() -> io::Result<()> {
    let mut out = Vec::new();
    for x in 0..=u8::MAX {
        for y in 0..=u8::MAX {
            out.extend_from_slice(&mix(x, y));
        }
    }

    let mut cases: &[u8] = include_bytes!("tiles.bin");
    while !cases.is_empty() {
        let (header, tail) = cases.split_at(6);
        let size = usize::from(u16::from_le_bytes([header[0], header[1]]));
        let capacity = usize::from(u16::from_le_bytes([header[2], header[3]]));
        let (input, rest) = tail.split_at(size);
        stencil(input, usize::from(header[4]), header[5], capacity, &mut out);
        cases = rest;
    }
    io::stdout().lock().write_all(&out)
}
