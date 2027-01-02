#![forbid(unsafe_code)]

use crate::fixed::Buffer;
use core::mem::{align_of, offset_of, size_of};

#[repr(C)]
#[derive(Clone, Copy)]
pub struct Frame {
    len: u8,
    first: u8,
    second: u8,
}

#[repr(C)]
pub struct Reply {
    status: u8,
    value: u8,
    frame: Frame,
}

const _: () = {
    assert!(size_of::<Frame>() == 3 && align_of::<Frame>() == 1);
    assert!(offset_of!(Frame, len) == 0);
    assert!(offset_of!(Frame, first) == 1);
    assert!(offset_of!(Frame, second) == 2);
    assert!(size_of::<Reply>() == 5 && align_of::<Reply>() == 1);
    assert!(offset_of!(Reply, status) == 0);
    assert!(offset_of!(Reply, value) == 1);
    assert!(offset_of!(Reply, frame) == 2);
};

fn report(buffer: &Buffer<2>, status: u8, value: u8) -> Reply {
    Reply {
        status,
        value,
        frame: Frame {
            len: buffer.as_slice().len() as u8,
            first: buffer.get(0).unwrap_or(0),
            second: buffer.get(1).unwrap_or(0),
        },
    }
}

pub fn invoke(frame: Frame, tag: u8, operand: u8) -> Reply {
    let mut buffer = Buffer::<2>::new();
    if frame.len > 2 {
        return report(&buffer, 4, 0);
    }
    if tag > 1 {
        return report(&buffer, 5, 0);
    }
    for byte in [frame.first, frame.second]
        .into_iter()
        .take(usize::from(frame.len))
    {
        if buffer.push(byte).is_err() {
            return report(&Buffer::new(), 4, 0);
        }
    }
    let (status, value) = if tag == 0 {
        match buffer.get(usize::from(operand)) {
            Some(byte) => (0, byte),
            None => (1, 0),
        }
    } else {
        match buffer.push(operand) {
            Ok(()) => (2, 0),
            Err(byte) => (3, byte),
        }
    };
    report(&buffer, status, value)
}

// One synchronous foreign call, after validation and before publication.
// The callback receives only a normalized copy, never a borrow into the buffer.
pub type Guard = extern "C" fn(Frame, u8) -> u8;

pub fn guarded(frame: Frame, operand: u8, guard: Option<Guard>) -> Reply {
    if frame.len >= 2 {
        return invoke(frame, 1, operand);
    }
    let visible = invoke(frame, 0, 0).frame;
    let Some(allow) = guard else {
        return Reply {
            status: 6,
            value: operand,
            frame: visible,
        };
    };
    if allow(visible, operand) != 0 {
        return Reply {
            status: 7,
            value: operand,
            frame: visible,
        };
    }
    invoke(visible, 1, operand)
}
