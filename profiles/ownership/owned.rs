#![forbid(unsafe_code)]

pub struct Buffer<T, const N: usize> {
    slots: [Option<T>; N],
    len: usize,
}

impl<T, const N: usize> Buffer<T, N> {
    pub fn new() -> Self {
        Self {
            slots: [const { None }; N],
            len: 0,
        }
    }

    pub fn push(&mut self, value: T) -> Result<(), T> {
        if self.len == N {
            return Err(value);
        }
        self.slots[self.len] = Some(value);
        self.len += 1;
        Ok(())
    }

    pub fn pop(&mut self) -> Option<T> {
        let last = self.len.checked_sub(1)?;
        let value = self.slots[last].take();
        self.len = last;
        value
    }

    pub fn iter(&self) -> impl Iterator<Item = &T> {
        self.slots[..self.len].iter().map(|x| x.as_ref().unwrap())
    }
}

impl<T, const N: usize> Drop for Buffer<T, N> {
    fn drop(&mut self) {
        while let Some(value) = self.pop() {
            drop(value);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Buffer;

    #[test]
    fn zero_capacity_returns_the_same_owner() {
        let mut b = Buffer::<_, 0>::new();
        let owner = Box::new(4);
        let before = std::ptr::from_ref(owner.as_ref());
        let returned = b.push(owner).unwrap_err();
        assert_eq!(before, std::ptr::from_ref(returned.as_ref()));
        assert!(b.pop().is_none());
    }

    #[test]
    fn popped_and_rejected_owners_can_outlive_storage() {
        let (popped, rejected) = {
            let mut b = Buffer::<String, 2>::new();
            for label in ["first", "second"] {
                b.push(label.into()).unwrap();
            }
            let rejected = b.push("last".into()).unwrap_err();
            let popped = b.pop().unwrap();
            assert!(b.slots[1].is_none());
            b.push("replacement".into()).unwrap();
            assert_eq!(b.iter().collect::<Vec<_>>(), ["first", "replacement"]);
            (popped, rejected)
        };
        assert_eq!(popped, "second");
        assert_eq!(rejected, "last");
    }
}
