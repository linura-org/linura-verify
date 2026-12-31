#![forbid(unsafe_code)]

mod views;

use std::io::{self, Write};
use views::{Loan, acquire, update};

fn probe(loan: Option<&Loan<'_>>, i: usize, out: &mut Vec<u8>) {
    out.extend(match loan {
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

fn main() -> io::Result<()> {
    let data = include_bytes!("subloans.bin");
    assert_eq!(data.len() % 8, 0);
    let mut out = Vec::new();
    for row in data.chunks_exact(8) {
        let [n, a, b, c, d, e, f, i] = <[u8; 8]>::try_from(row).unwrap().map(usize::from);
        let mut owner: Vec<_> = (0..n).map(|p| u8::try_from(3 + 19 * p).unwrap()).collect();
        let parent = acquire(&owner, a, b);
        if let Some(p) = parent.as_ref() {
            assert!(p.subloan(usize::MAX, 1).is_none());
            assert!(p.subloan(1, usize::MAX).is_none());
        }
        let child = parent.as_ref().and_then(|p| p.subloan(c, d));
        let grand = child.as_ref().and_then(|p| p.subloan(e, f));
        probe(parent.as_ref(), i, &mut out);
        probe(child.as_ref(), i, &mut out);
        probe(grand.as_ref(), i, &mut out);
        finish(grand);
        probe(child.as_ref(), i, &mut out);
        finish(child);
        let sibling = parent.as_ref().and_then(|p| p.subloan(c, d));
        probe(sibling.as_ref(), i, &mut out);
        finish(sibling);
        probe(parent.as_ref(), i, &mut out);
        finish(parent);
        out.push(u8::from(update(&mut owner, i, 249)));
        out.extend_from_slice(&owner);
        drop(owner);
    }
    io::stdout().lock().write_all(&out)
}
