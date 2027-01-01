mod bounded;
mod settlement;

use bounded::Queue;
use settlement::{Invocation, Reply};
use std::{io::Write, sync::mpsc::sync_channel, thread};

const PAD: u8 = 255;

fn deliver(reply: Option<Reply>) -> u8 {
    match reply {
        None => 4,
        Some(Reply::Pushed) => 5,
        Some(Reply::Full(item @ 0..=1)) => 6 + item,
        Some(Reply::Popped(None)) => 8,
        Some(Reply::Popped(Some(item @ 0..=1))) => 9 + item,
        _ => panic!("out of domain reply"),
    }
}

fn observe(row: &[u8]) -> [u8; 10] {
    assert!((1..=2).contains(&row[0]));
    let queue = Queue::new(usize::from(row[0])).unwrap();
    let second = match row[1] {
        2 => None,
        item @ 0..=1 => Some(item),
        _ => panic!("bad request"),
    };
    let mut trace = [PAD; 10];
    thread::scope(|scope| {
        let mut workers = Vec::new();
        for item in [Some(0), second] {
            let (send, receive) = sync_channel(0);
            let (done, ack) = sync_channel(0);
            let q = &queue;
            workers.push((send, ack));
            scope.spawn(move || {
                assert_eq!(receive.recv().unwrap(), 0);
                let mut call = Invocation::Pending(item);
                done.send(0).unwrap();
                loop {
                    let result = match receive.recv().unwrap() {
                        1 => {
                            assert!(call.execute(q));
                            1
                        }
                        2 => {
                            if call.cancel() {
                                // Service visits the withdrawn call. No queue turn.
                                assert!(!call.execute(q));
                                2
                            } else {
                                3
                            }
                        }
                        3 => {
                            done.send(deliver(call.finish())).unwrap();
                            break;
                        }
                        _ => panic!("bad worker event"),
                    };
                    done.send(result).unwrap();
                }
            });
        }
        let mut finished = [false; 2];
        for (tick, &event) in row[2..].iter().enumerate() {
            if event == PAD {
                assert!(finished.iter().all(|x| *x));
                continue;
            }
            let worker = usize::from(event / 4);
            let step = event % 4;
            assert!(!finished[worker]);
            let (send, ack) = &workers[worker];
            send.send(step).unwrap();
            trace[tick] = ack.recv().unwrap();
            finished[worker] = step == 3;
        }
        assert!(finished.iter().all(|x| *x));
    });
    for slot in &mut trace[8..] {
        *slot = match queue.pop() {
            None => PAD,
            Some(item @ 0..=1) => item,
            _ => panic!("out of domain item"),
        };
    }
    assert!(queue.pop().is_none());
    trace
}

fn main() {
    let input = std::fs::read("c4.bin").unwrap();
    assert_eq!(input.len(), 1740 * 10);
    let mut transcript = Vec::new();
    for (index, row) in input.chunks_exact(10).enumerate() {
        transcript.extend(u16::try_from(index).unwrap().to_le_bytes());
        transcript.extend(observe(row));
    }
    std::io::stdout().write_all(&transcript).unwrap();
}
