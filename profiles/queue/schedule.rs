mod bounded;
use bounded::Queue;
use std::{io::Write, sync::mpsc::sync_channel, thread};

fn encode(value: Option<u8>) -> Option<u8> {
    match value {
        Some(x @ 0..=1) => Some(x),
        None => Some(2),
        _ => None,
    }
}

fn observe(capacity: usize, turns: &[u8]) -> [u8; 4] {
    let queue = Queue::new(capacity).unwrap();
    let mut replies = [255; 4];
    thread::scope(|scope| {
        let mut workers = Vec::new();
        for id in 0..2u8 {
            let (send, receive) = sync_channel::<()>(0);
            let (done, ack) = sync_channel(0);
            let q = &queue;
            workers.push((send, ack));
            scope.spawn(move || {
                receive.recv().unwrap();
                done.send(None).unwrap(); // invoke push
                receive.recv().unwrap();
                let accepted = match q.try_push(id) {
                    Ok(()) => true,
                    Err(item) => {
                        assert_eq!(item, id);
                        false
                    }
                };
                done.send(None).unwrap();
                receive.recv().unwrap();
                done.send(Some(u8::from(accepted))).unwrap();
                receive.recv().unwrap();
                done.send(None).unwrap(); // invoke pop
                receive.recv().unwrap();
                let value = q.pop();
                done.send(None).unwrap();
                receive.recv().unwrap();
                done.send(Some(encode(value).expect("out of domain")))
                    .unwrap();
            });
        }
        let mut steps = [0; 2];
        for &turn in turns {
            let worker = usize::from(turn);
            let (send, ack) = &workers[worker];
            send.send(()).unwrap();
            let reply = ack.recv().unwrap();
            let step = steps[worker];
            if step == 2 || step == 5 {
                replies[2 * worker + step / 3] = reply.unwrap();
            } else {
                assert!(reply.is_none());
            }
            steps[worker] += 1;
        }
        assert_eq!(steps, [6, 6]);
    });
    replies
}

fn main() {
    assert!(Queue::<u8>::new(0).is_none());
    assert_eq!(encode(None), Some(2));
    assert_eq!(encode(Some(2)), None);
    let data = std::fs::read("turns.bin").unwrap();
    assert_eq!(data.len(), 1848 * 13);
    let mut output = Vec::new();
    for row in data.chunks_exact(13) {
        output.extend(observe(usize::from(row[0]), &row[1..]));
    }
    std::io::stdout().write_all(&output).unwrap();
}
