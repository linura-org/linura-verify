#![forbid(unsafe_code)]

mod views;

use std::io::Write;
use views::{Loan, acquire, update};

fn probe(loan: Option<&Loan<'_>>, i: usize, output: &mut Vec<u8>) {
    output.extend(match loan {
        None => [0, 0],
        Some(view) => match view.read(i) {
            None => [1, 0],
            Some(value) => [2, value],
        },
    });
}

fn finish(loan: Option<Loan<'_>>) {
    if let Some(view) = loan {
        view.release();
    }
}

fn main() {
    let data = std::fs::read("views.bin").unwrap();
    let mut output = Vec::new();
    assert_eq!(data.len() % 7, 0);
    for case in data.chunks_exact(7) {
        let [n, a, b, c, d, i, order] = <[u8; 7]>::try_from(case).unwrap().map(usize::from);
        let mut owner: Vec<_> = (0..n).map(|p| u8::try_from(3 + 19 * p).unwrap()).collect();
        assert!(acquire(&owner, usize::MAX, 1).is_none());
        let first = acquire(&owner, a, b);
        let second = acquire(&owner, c, d);
        if let Some(view) = first.as_ref() {
            assert!(view.subloan(usize::MAX, 1).is_none());
        }
        probe(first.as_ref(), i, &mut output);
        probe(second.as_ref(), i, &mut output);
        let (leaving, survivor) = match order {
            0 => (first, second),
            1 => (second, first),
            _ => panic!("unknown return order"),
        };
        finish(leaving);
        probe(survivor.as_ref(), i, &mut output);
        finish(survivor);
        output.push(u8::from(update(&mut owner, i, 249)));
        output.extend_from_slice(&owner);
        let fresh = acquire(&owner, a, b);
        probe(fresh.as_ref(), i, &mut output);
        finish(fresh);
        drop(owner);
    }
    std::io::stdout().write_all(&output).unwrap();
}
