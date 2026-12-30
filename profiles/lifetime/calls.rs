#![forbid(unsafe_code)]

mod views;
use std::collections::VecDeque;
use std::io::Write;

// An absent token makes a read fail before dereferencing any view.
struct Loans<'a> {
    owner: &'a [u8],
    issued: Vec<Option<views::Loan<'a>>>,
}

impl Loans<'_> {
    fn apply(&mut self, op: u8) -> Option<()> {
        match op {
            0 | 2 => {
                let key = usize::from(op == 2);
                self.issued.get_mut(key)?.take()?.release();
            }
            1 => self.issued.push(views::acquire(self.owner, 0, 1)),
            _ => panic!("unknown loan operation"),
        }
        Some(())
    }
}

fn fifo_step(q: &mut VecDeque<u8>, op: u8) -> Option<()> {
    match op {
        0 | 2 => {
            let expected = if op == 0 { 17 } else { 18 };
            if q.pop_front()? != expected {
                return None;
            }
        }
        1 if q.len() < 2 => q.push_back(18),
        1 => return None,
        _ => panic!("unknown ticket operation"),
    }
    Some(())
}

fn helper(schedule: &[u8], mut apply: impl FnMut(u8) -> Option<()>) -> Option<()> {
    for &event in schedule {
        apply(event % 3)?;
    }
    Some(())
}

fn call(resource: u8, schedule: &[u8]) -> Option<bool> {
    match resource {
        0 => {
            let mut owner = [0];
            assert!(views::update(&mut owner, 0, 42));
            let mut loans = Loans {
                owner: &owner,
                issued: vec![views::acquire(&owner, 0, 1)],
            };
            helper(schedule, |op| loans.apply(op))?;
            let value = loans.issued[0].as_ref().and_then(|loan| loan.read(0));
            Some(value == Some(42))
        }
        1 => {
            let mut queue = VecDeque::from([17]);
            helper(schedule, |op| fifo_step(&mut queue, op))?;
            Some(queue.pop_front() == Some(17))
        }
        _ => panic!("unknown resource"),
    }
}

fn diagnose(resource: u8, rely: u8, enters: bool, schedule: &[u8]) -> u8 {
    if !enters {
        return 2;
    }
    if resource == 2 {
        return 3;
    }
    if schedule
        .iter()
        .any(|&code| (rely == 0 && code >= 3) || (rely == 1 && code == 3))
    {
        return 4;
    }
    match call(resource, schedule) {
        Some(usable) => {
            if usable {
                0
            } else {
                1
            }
        }
        None => 5,
    }
}

fn main() {
    let input = std::fs::read("routes.bin").unwrap();
    let mut rest = &input[..];
    let mut out = Vec::new();
    while !rest.is_empty() {
        let resource = rest[0];
        let rely = rest[1];
        let enters = rest[2] == 1;
        let (schedule, tail) = rest[4..].split_at(usize::from(rest[3]));
        assert!(resource <= 2 && rely <= 2 && rest[2] <= 1 && schedule.iter().all(|&e| e <= 5));
        let baseline = diagnose(resource, rely, true, &[]);
        let selected = diagnose(resource, rely, enters, schedule);
        out.extend([
            u8::from(enters),
            baseline,
            selected,
            u8::from(baseline == 0 && selected == 0),
        ]);
        rest = tail;
    }
    std::io::stdout().write_all(&out).unwrap();
}
