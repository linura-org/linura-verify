#![deny(unsafe_code, unsafe_op_in_unsafe_fn)]

#[cfg(not(panic = "unwind"))]
compile_error!("allocation trials require unwinding");

mod fixed;
#[allow(unsafe_code)]
mod meter;

use fixed::Buffer;
use meter::measure;
use std::cell::Cell;
use std::hint::black_box;
use std::io::Write;
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};

struct Owner<'a, T> {
    buffer: Option<T>,
    release: &'a Cell<Option<(bool, [u8; 6])>>,
}

impl<T> Drop for Owner<'_, T> {
    fn drop(&mut self) {
        let buffer = self.buffer.take().unwrap();
        let (_, events) = measure(|| drop(black_box(buffer)));
        let previous = self
            .release
            .replace(Some((std::thread::panicking(), events)));
        assert!(previous.is_none());
    }
}

fn observe<const N: usize>(buffer: &Buffer<N>, output: &mut Vec<u8>, log: &mut Vec<u8>) {
    let mut prefix = [0; N];
    let (len, iteration) = measure(|| {
        let slice = black_box(buffer).as_slice();
        for (i, &value) in slice.iter().enumerate() {
            prefix[i] = value;
        }
        slice.len()
    });
    let (reads, indexing) = measure(|| {
        [
            len.saturating_sub(1),
            len,
            N,
            usize::from(u16::MAX),
            usize::MAX,
        ]
        .map(|i| black_box(buffer).get(black_box(i)))
    });
    log.extend(iteration);
    log.extend(indexing);
    output.extend(u16::try_from(len).unwrap().to_le_bytes());
    output.extend_from_slice(&prefix[..len]);
    assert!(reads[4].is_none());
    for byte in &reads[..4] {
        output.extend([u8::from(byte.is_some()), byte.unwrap_or(0)]);
    }
}

fn trial<const N: usize>(input: &[u8], unwind: bool, output: &mut Vec<u8>) {
    let mut log = Vec::new();
    let (mut buffer, creation) = measure(|| black_box(Buffer::<N>::new()));
    log.extend(creation);
    observe(&buffer, output, &mut log);
    for &byte in input {
        let (reply, push) = measure(|| black_box(&mut buffer).push(black_box(byte)));
        log.extend(push);
        output.extend(match reply {
            Ok(()) => [1, 0],
            Err(value) => [0, value],
        });
        observe(&buffer, output, &mut log);
    }

    // Only the release of the buffer is metered during unwinding. Payload
    // creation, raising, catching and disposing of the panic are outside it.
    let release = Cell::new(None);
    let owner = Owner {
        buffer: Some(buffer),
        release: &release,
    };
    if unwind {
        let payload = Box::new(42_u8);
        // Only a completed release record is read after the caught unwind.
        let held = AssertUnwindSafe(owner);
        let raised = catch_unwind(move || {
            let _held = held;
            resume_unwind(payload)
        });
        let caught = raised.unwrap_err().downcast::<u8>().unwrap();
        assert_eq!(*caught, 42);
    } else {
        drop(owner);
    }
    let (panicking, cleanup) = release.get().unwrap();
    output.extend(log);
    output.push(u8::from(panicking));
    output.extend(cleanup);
}

fn main() {
    let data = std::fs::read("pushes.bin").unwrap();
    let mut rest = data.as_slice();
    let mut output = Vec::new();
    let (_, probe) = measure(|| {
        drop(black_box(Box::new([42_u8; 23])));
        let mut zeroed = black_box(vec![0_u8; 19]);
        zeroed.reserve_exact(13);
        drop(black_box(zeroed));
    });
    output.extend(probe);
    while !rest.is_empty() {
        let cap = u16::from_le_bytes(rest[..2].try_into().unwrap());
        let count = u16::from_le_bytes(rest[2..4].try_into().unwrap());
        let (input, next) = rest[4..].split_at(usize::from(count));
        for unwind in [false, true] {
            match cap {
                0 => trial::<0>(input, unwind, &mut output),
                1 => trial::<1>(input, unwind, &mut output),
                2 => trial::<2>(input, unwind, &mut output),
                7 => trial::<7>(input, unwind, &mut output),
                31 => trial::<31>(input, unwind, &mut output),
                32 => trial::<32>(input, unwind, &mut output),
                257 => trial::<257>(input, unwind, &mut output),
                _ => panic!("unreviewed capacity"),
            }
        }
        rest = next;
    }
    std::io::stdout().write_all(&output).unwrap();
}
