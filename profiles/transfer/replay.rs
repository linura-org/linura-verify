#![forbid(unsafe_code)]

mod movement;
mod owned;
use movement::{Outcome, transfer};
use owned::Buffer;
use std::cell::RefCell;
use std::io::Write;
use std::ptr;

struct Token<'a> {
    id: Box<u8>,
    drops: &'a RefCell<Vec<u8>>,
}

impl Drop for Token<'_> {
    fn drop(&mut self) {
        self.drops.borrow_mut().push(*self.id);
    }
}

fn seed<'a, const N: usize>(
    count: u8,
    addresses: &mut Vec<*const u8>,
    drops: &'a RefCell<Vec<u8>>,
) -> Buffer<Token<'a>, N> {
    let mut store = Buffer::new();
    for _ in 0..count {
        let id = Box::new(u8::try_from(addresses.len() + 1).unwrap());
        addresses.push(ptr::from_ref(id.as_ref()));
        assert!(store.push(Token { id, drops }).is_ok());
    }
    store
}

fn inspect<const N: usize>(store: &Buffer<Token, N>, addresses: &[*const u8], out: &mut Vec<u8>) {
    out.push(u8::try_from(store.iter().count()).unwrap());
    for token in store.iter() {
        let index = usize::from(*token.id) - 1;
        assert!(ptr::eq(addresses[index], token.id.as_ref()));
        out.push(*token.id);
    }
}

fn play<const A: usize, const B: usize>(x: u8, y: u8, ops: &[u8], out: &mut Vec<u8>) {
    let drops = RefCell::new(Vec::new());
    let mut addresses = Vec::new();
    let mut left = seed::<A>(x, &mut addresses, &drops);
    let mut right = seed::<B>(y, &mut addresses, &drops);
    for op in ops {
        let result = match op {
            0 => transfer(&mut right, &mut left),
            1 => transfer(&mut left, &mut right),
            _ => panic!("bad direction"),
        };
        out.push(match result {
            Outcome::Empty => 0,
            Outcome::Full => 1,
            Outcome::Moved => 2,
        });
        inspect(&left, &addresses, out);
        inspect(&right, &addresses, out);
        out.push(u8::try_from(drops.borrow().len()).unwrap());
    }
    drop(left);
    drop(right);
    let released = drops.into_inner();
    assert_eq!(released.len(), addresses.len());
    out.extend(released);
}

fn choose<const A: usize>(b: u8, x: u8, y: u8, ops: &[u8], out: &mut Vec<u8>) {
    match b {
        0 => play::<A, 0>(x, y, ops, out),
        1 => play::<A, 1>(x, y, ops, out),
        2 => play::<A, 2>(x, y, ops, out),
        4 => play::<A, 4>(x, y, ops, out),
        _ => panic!("bad target capacity"),
    }
}

fn main() {
    let mut input: &[u8] = include_bytes!("moves.bin");
    let mut out = Vec::new();
    while !input.is_empty() {
        let (&[a, b, x, y, n], rest) = input.split_first_chunk().unwrap();
        let (ops, remaining) = rest.split_at(usize::from(n));
        match a {
            0 => choose::<0>(b, x, y, ops, &mut out),
            1 => choose::<1>(b, x, y, ops, &mut out),
            2 => choose::<2>(b, x, y, ops, &mut out),
            4 => choose::<4>(b, x, y, ops, &mut out),
            127 if b == 128 => play::<127, 128>(x, y, ops, &mut out),
            _ => panic!("bad source capacity"),
        }
        input = remaining;
    }
    std::io::stdout().write_all(&out).unwrap();
}
