#![forbid(unsafe_code)]

mod views;

use std::io::{self, Write};
use views::Lease;

// Release requests are idempotent. Additions touch only the disjoint slot.
fn helper(schedule: &[u8], original: &mut Option<Lease<'_>>, mut other: Lease<'_>) {
    for &event in schedule {
        assert!(event < 4);
        if event == 0 || event == 2 {
            if let Some(lease) = original.take() {
                lease.release();
            }
        } else {
            assert!(other.write(0, other.read(0).unwrap() + 1));
        }
    }
    other.release();
}

fn diagnose(rely: u8, schedule: &[u8]) -> u8 {
    assert!(rely < 3 && schedule.len() <= 3);
    let outside_forbidden = schedule
        .iter()
        .any(|&event| (event == 2 && rely != 2) || (event == 3 && rely == 0));
    if outside_forbidden {
        return 2;
    }
    let mut owner = [7u8, 9u8];
    let (mut original, other) = views::pair(&mut owner, (0, 1), (1, 1));
    helper(schedule, &mut original, other.unwrap());
    let status = if let Some(mut lease) = original {
        assert_eq!(lease.read(0), Some(7));
        assert!(lease.write(0, 42));
        lease.release();
        0
    } else {
        1
    };
    let additions = schedule.iter().filter(|&&e| e == 1 || e == 3).count() as u8;
    assert_eq!(owner, [if status == 0 { 42 } else { 7 }, 9 + additions]);
    status
}

fn main() -> io::Result<()> {
    let mut rest = include_bytes!("routes.bin").as_slice();
    let mut output = Vec::new();
    while !rest.is_empty() {
        let rely = rest[0];
        let len = rest[1];
        let (events, tail) = rest[2..].split_at(usize::from(len));
        let status = diagnose(rely, events);
        output.extend([rely, len, status, u8::from(status == 0)]);
        rest = tail;
    }
    io::stdout().write_all(&output)
}
