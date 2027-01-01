//! Single-writer model after an ordered append and an atomic publication cut.
//! An interruption returns both the durable snapshot and the reader's view.

pub struct Log<T> {
    data: Vec<T>,
    mark: usize,
}

impl<T> Log<T> {
    pub fn append(
        mut committed: Vec<T>,
        batch: Vec<T>,
        staged: usize,
        published: bool,
    ) -> Option<Self> {
        if staged > batch.len() || (published && staged != batch.len()) {
            return None;
        }
        let mark = committed.len();
        committed.extend(batch.into_iter().take(staged));
        Some(Self {
            mark: if published { committed.len() } else { mark },
            data: committed,
        })
    }

    pub fn snapshot(&self) -> (&[T], &[T]) {
        (&self.data, &self.data[..self.mark])
    }

    pub fn interrupt(&mut self, fuel: usize) -> (&[T], &[T]) {
        let remove = fuel.min(self.data.len() - self.mark);
        self.data.truncate(self.data.len() - remove);
        self.snapshot()
    }

    pub fn finish(&mut self) -> &[T] {
        self.interrupt(usize::MAX).0
    }
}

#[cfg(test)]
mod tests {
    use super::Log;

    #[test]
    fn rejects_torn_publication_or_unknown_bytes() {
        assert!(Log::append(vec![2], vec![3], 0, true).is_none());
        assert!(Log::append(vec![2], vec![3], 2, false).is_none());
    }

    #[test]
    fn only_a_published_batch_becomes_visible() {
        let mut done = Log::append(vec![7], vec![7, 7], 2, true).unwrap();
        assert_eq!(done.interrupt(usize::MAX).1, [7, 7, 7]);
        assert_eq!(done.finish(), [7, 7, 7]);
        let mut log = Log::append(vec![7], vec![7, 7], 2, false).unwrap();
        assert_eq!(log.interrupt(0), (&[7, 7, 7][..], &[7][..]));
        assert_eq!(log.interrupt(1), (&[7, 7][..], &[7][..]));
        assert_eq!(log.finish(), [7]);
        assert_eq!(log.finish(), [7]);
    }
}
