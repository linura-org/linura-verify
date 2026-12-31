#![forbid(unsafe_code)]

mod views;

use std::io::{self, Write};
use views::{Lease, pair};

fn probe(key: &Option<Lease<'_>>, i: usize, out: &mut Vec<u8>) {
    out.extend(match key {
        None => [0, 0],
        Some(lease) => match lease.read(i) {
            None => [1, 0],
            Some(v) => [2, v],
        },
    });
}

fn finish(key: Option<Lease<'_>>) {
    if let Some(lease) = key {
        lease.release();
    }
}

fn main() -> io::Result<()> {
    let data = include_bytes!("leases.bin");
    assert_eq!(data.len() % 7, 0);
    let mut out = Vec::new();
    for row in data.chunks_exact(7) {
        let [n, a, b, c, d, i, order] = <[u8; 7]>::try_from(row).unwrap().map(usize::from);
        let mut owner: Vec<_> = (0..n).map(|p| u8::try_from(3 + 19 * p).unwrap()).collect();
        let (mut first, mut second) = pair(&mut owner, (a, b), (c, d));
        probe(&first, i, &mut out);
        probe(&second, i, &mut out);
        out.push(u8::from(first.as_mut().is_some_and(|x| x.write(i, 201))));
        probe(&first, i, &mut out);
        probe(&second, i, &mut out);
        out.push(u8::from(second.as_mut().is_some_and(|x| x.write(i, 202))));
        probe(&first, i, &mut out);
        probe(&second, i, &mut out);
        let (leaving, survivor) = match order {
            0 => (first, second),
            1 => (second, first),
            _ => panic!("unknown return order"),
        };
        finish(leaving);
        probe(&survivor, i, &mut out);
        finish(survivor);
        out.extend_from_slice(&owner);
        out.push(u8::from(i < n));
        if i < n {
            owner[i] = 249;
        }
        out.extend_from_slice(&owner);
    }
    io::stdout().lock().write_all(&out)
}
