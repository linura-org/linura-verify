#![forbid(unsafe_code)]

use std::io::{self, Write};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;

fn wait(counter: &AtomicUsize, generation: usize) -> usize {
    loop {
        let observed = counter.load(Ordering::Acquire);
        if observed == generation {
            return observed;
        }
        assert!(observed < generation);
        thread::yield_now();
    }
}

fn main() -> io::Result<()> {
    let items = include_bytes!("items.bin");
    assert!(items.len() <= u16::MAX as usize);
    let payload = AtomicUsize::new(0);
    let ready = AtomicUsize::new(0);
    let free = AtomicUsize::new(0);

    // Keep observations thread-local until after both workers finish.
    let mut acks = Vec::with_capacity(items.len());
    let mut reads = Vec::with_capacity(items.len());
    thread::scope(|scope| {
        scope.spawn(|| {
            for (i, &item) in items.iter().enumerate() {
                let ack = wait(&free, i);
                payload.store(((i + 1) << 8) | usize::from(item), Ordering::Relaxed);
                ready.store(i + 1, Ordering::Release);
                acks.push(ack);
            }
        });
        scope.spawn(|| {
            for i in 0..items.len() {
                let observed = wait(&ready, i + 1);
                let word = payload.load(Ordering::Relaxed);
                free.store(i + 1, Ordering::Release);
                reads.push((observed, word));
            }
        });
    });

    let mut out = io::stdout().lock();
    for (ack, (observed, word)) in acks.into_iter().zip(reads) {
        out.write_all(&(ack as u16).to_le_bytes())?;
        out.write_all(&(observed as u16).to_le_bytes())?;
        out.write_all(&(word as u32).to_le_bytes())?;
    }
    Ok(())
}
