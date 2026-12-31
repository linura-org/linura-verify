#![forbid(unsafe_code)]

pub struct Loan<'a>(&'a [u8]);

pub fn acquire(owner: &[u8], start: usize, count: usize) -> Option<Loan<'_>> {
    let end = start.checked_add(count)?;
    owner.get(start..end).map(Loan)
}

impl Loan<'_> {
    /// The new borrow ends before this wrapper can be consumed.
    pub fn subloan(&self, start: usize, count: usize) -> Option<Loan<'_>> {
        acquire(self.0, start, count)
    }

    pub fn read(&self, index: usize) -> Option<u8> {
        self.0.get(index).copied()
    }

    pub fn release(self) {}
}

pub fn update(owner: &mut [u8], index: usize, value: u8) -> bool {
    if let Some(slot) = owner.get_mut(index) {
        *slot = value;
        true
    } else {
        false
    }
}
