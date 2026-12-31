#![forbid(unsafe_code)]

#[path = "owned.rs"]
mod owned;
use owned::Buffer;
use std::cell::RefCell;
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};

#[cfg(not(panic = "unwind"))]
compile_error!("the cleanup comparison requires panic=unwind");

struct Token<'a> {
    id: u8,
    releases: &'a RefCell<Vec<(u8, bool)>>,
}

impl Drop for Token<'_> {
    fn drop(&mut self) {
        self.releases
            .borrow_mut()
            .push((self.id, std::thread::panicking()));
    }
}

// One guard owns one non-Copy token. The two controls change only the
// transfer into drop, leaving the ordinary return value intact.
struct Guard<'a>(Option<Token<'a>>);

impl Guard<'_> {
    fn id(&self) -> u8 {
        self.0.as_ref().unwrap().id
    }
}

impl Drop for Guard<'_> {
    fn drop(&mut self) {
        let token = self.0.take().unwrap();
        drop(token);
    }
}

struct Cut {
    stop: u8,
    pending: u8,
    untouched: u8,
    slots: Vec<u8>,
}

fn construct<const N: usize>(
    total: u8,
    fuel: u8,
    stage: bool,
    exit: u8,
    releases: &RefCell<Vec<(u8, bool)>>,
) -> Cut {
    let mut buffer = Buffer::<_, N>::new();
    // Declare the temporary after the buffer so it unwinds first.
    let mut pending = None;
    let mut issued = 0;
    let stop = loop {
        if issued == total {
            break 0;
        }
        let interrupted = issued == fuel;
        if interrupted && !stage {
            break 1;
        }
        issued += 1;
        let token = Guard(Some(Token {
            id: issued,
            releases,
        }));
        if interrupted {
            pending = Some(token);
            break 2;
        }
        if let Err(returned) = buffer.push(token) {
            pending = Some(returned);
            break 3;
        }
    };
    let cut = Cut {
        stop,
        pending: pending.as_ref().map_or(0, Guard::id),
        untouched: total - issued,
        slots: buffer.iter().map(Guard::id).collect(),
    };
    assert!(releases.borrow().is_empty());
    match exit {
        0 => cut,
        // A typed payload lets the observer distinguish this injection from
        // a real fault in the client or its destructors.
        1 => resume_unwind(Box::new(cut)),
        _ => {
            // Model a stop with no cleanup. No process abort is executed.
            std::mem::forget(pending);
            std::mem::forget(buffer);
            cut
        }
    }
}

pub fn observe<const N: usize>(total: u8, fuel: u8, stage: bool, exit: u8, out: &mut Vec<u8>) {
    let releases = RefCell::new(Vec::new());
    let outcome = catch_unwind(AssertUnwindSafe(|| {
        construct::<N>(total, fuel, stage, exit, &releases)
    }));
    let cut = match outcome {
        Ok(cut) => {
            assert_ne!(exit, 1);
            cut
        }
        Err(payload) => {
            assert_eq!(exit, 1);
            *payload.downcast::<Cut>().expect("unexpected unwind")
        }
    };
    out.extend([
        cut.stop,
        cut.pending,
        cut.untouched,
        u8::try_from(cut.slots.len()).unwrap(),
    ]);
    out.extend(&cut.slots);
    let log = releases.into_inner();
    if exit > 2 {
        assert!(log.is_empty());
        out.push(255);
        return;
    }
    out.extend([exit, u8::try_from(log.len()).unwrap()]);
    for (id, panicking) in log {
        assert_eq!(panicking, exit == 1);
        out.push(id);
    }
    if exit == 2 {
        let local = (cut.pending != 0).then_some(cut.pending);
        out.push(u8::try_from(cut.slots.len() + usize::from(local.is_some())).unwrap());
        out.extend(local);
        out.extend(cut.slots.into_iter().rev());
    } else {
        out.push(0);
    }
}

#[cfg(test)]
mod tests {
    use super::observe;

    #[test]
    fn unwind_cleans_the_unpublished_local_first() {
        let mut out = Vec::new();
        observe::<4>(4, 2, true, 1, &mut out);
        assert_eq!(out, [2, 3, 1, 2, 1, 2, 1, 3, 3, 2, 1, 0]);
    }

    #[test]
    fn full_at_zero_leaves_a_local_and_no_slot() {
        let mut out = Vec::new();
        observe::<0>(3, 1, false, 2, &mut out);
        assert_eq!(out, [3, 1, 2, 0, 2, 0, 1, 1]);
    }
}
