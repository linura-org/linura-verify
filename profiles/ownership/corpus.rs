#![forbid(unsafe_code)]

mod owned;
use owned::Buffer;
use std::cell::RefCell;
use std::io::Write;

// This value is neither Copy nor Clone. Log actual destructor invocations.
struct Token<'a> {
    id: u8,
    log: &'a RefCell<Vec<u8>>,
}

impl Drop for Token<'_> {
    fn drop(&mut self) {
        self.log.borrow_mut().push(self.id);
    }
}

fn client<const N: usize>(ops: &[u8], log: &RefCell<Vec<u8>>, out: &mut Vec<u8>) {
    let mut buffer = Buffer::<Token, N>::new();
    for (index, op) in ops.iter().enumerate() {
        let before = log.borrow().len();
        let returned = match op {
            0 => buffer.pop(),
            1 => buffer
                .push(Token {
                    id: u8::try_from(index + 1).unwrap(),
                    log,
                })
                .err(),
            2 => return,
            _ => panic!("unknown command"),
        };
        assert_eq!(before, log.borrow().len());
        let id = returned.as_ref().map_or(0, |token| token.id);
        let len = buffer.iter().count();
        out.extend([id, u8::try_from(len).unwrap()]);
        out.extend(buffer.iter().map(|token| token.id));
        drop(returned);
        assert_eq!(before + usize::from(id != 0), log.borrow().len());
    }
}

fn main() {
    let data = std::fs::read("owners.bin").unwrap();
    let mut rest = &data[..];
    let mut out = Vec::new();
    while !rest.is_empty() {
        let (ops, remaining) = rest[2..].split_at(usize::from(rest[1]));
        let log = RefCell::new(Vec::new());
        match rest[0] {
            0 => client::<0>(ops, &log, &mut out),
            1 => client::<1>(ops, &log, &mut out),
            2 => client::<2>(ops, &log, &mut out),
            4 => client::<4>(ops, &log, &mut out),
            8 => client::<8>(ops, &log, &mut out),
            _ => panic!("unknown capacity"),
        }
        let dropped = log.into_inner();
        out.push(u8::try_from(dropped.len()).unwrap());
        out.extend(dropped);
        rest = remaining;
    }
    std::io::stdout().write_all(&out).unwrap();
}
