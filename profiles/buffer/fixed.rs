#![forbid(unsafe_code)]

pub struct Buffer<const N: usize> {
    bytes: [u8; N],
    len: usize,
}

impl<const N: usize> Buffer<N> {
    pub const fn new() -> Self {
        Self {
            bytes: [0; N],
            len: 0,
        }
    }

    pub fn as_slice(&self) -> &[u8] {
        &self.bytes[..self.len]
    }

    pub fn get(&self, index: usize) -> Option<u8> {
        self.as_slice().get(index).copied()
    }

    pub fn push(&mut self, value: u8) -> Result<(), u8> {
        if self.len == N {
            return Err(value);
        }
        self.bytes[self.len] = value;
        self.len += 1;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::Buffer;

    #[test]
    fn zero_capacity_never_exposes_storage() {
        let mut b = Buffer::<0>::new();
        assert_eq!(b.get(0), None);
        assert_eq!(b.push(42), Err(42));
        assert!(b.as_slice().is_empty());
    }

    #[test]
    fn writes_only_the_new_slot_and_rejects_without_mutation() {
        let mut b = Buffer::<2>::new();
        assert_eq!(b.bytes, [0, 0]);
        assert_eq!(b.get(0), None);
        assert_eq!(b.push(42), Ok(()));
        assert_eq!(b.bytes, [42, 0]);
        assert_eq!(b.get(1), None);
        assert_eq!(b.push(0), Ok(()));
        assert_eq!(b.get(1), Some(0));
        for value in 0..=u8::MAX {
            assert_eq!(b.push(value), Err(value));
            assert_eq!(b.bytes, [42, 0]);
            assert_eq!(b.as_slice(), &[42, 0]);
        }
        assert_eq!(b.get(2), None);
        assert_eq!(b.get(usize::MAX), None);
    }
}
