use std::collections::VecDeque;
use std::sync::Mutex;

pub struct Queue<T> {
    capacity: usize,
    items: Mutex<VecDeque<T>>,
}

impl<T> Queue<T> {
    pub fn new(capacity: usize) -> Option<Self> {
        (capacity > 0).then(|| Self {
            capacity,
            items: Mutex::new(VecDeque::new()),
        })
    }

    pub fn try_push(&self, item: T) -> Result<(), T> {
        let mut items = self.items.lock().expect("queue poisoned");
        if items.len() >= self.capacity {
            return Err(item);
        }
        items.push_back(item);
        Ok(())
    }

    pub fn pop(&self) -> Option<T> {
        self.items.lock().expect("queue poisoned").pop_front()
    }
}
