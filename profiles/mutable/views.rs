#![forbid(unsafe_code)]

// A live empty lease carries a lifetime but no mutable byte reference.
// It may lie strictly inside the other lease.
pub struct Lease<'a>(Option<&'a mut [u8]>);

impl Lease<'_> {
    pub fn read(&self, index: usize) -> Option<u8> {
        self.0.as_ref()?.get(index).copied()
    }

    pub fn write(&mut self, index: usize, value: u8) -> bool {
        if let Some(slot) = self.0.as_mut().and_then(|view| view.get_mut(index)) {
            *slot = value;
            true
        } else {
            false
        }
    }

    pub fn release(self) {}
}

fn single(owner: &mut [u8], start: usize, end: usize) -> Lease<'_> {
    if start == end {
        Lease(None)
    } else {
        Lease(Some(&mut owner[start..end]))
    }
}

/// First request has priority. Each pair is (start, count).
pub fn pair(
    owner: &mut [u8],
    (a, b): (usize, usize),
    (c, d): (usize, usize),
) -> (Option<Lease<'_>>, Option<Lease<'_>>) {
    let n = owner.len();
    let x = a.checked_add(b).filter(|&end| end <= n);
    let y = c.checked_add(d).filter(|&end| end <= n);
    match (x, y) {
        (None, None) => (None, None),
        (Some(end), None) => (Some(single(owner, a, end)), None),
        (None, Some(end)) => (None, Some(single(owner, c, end))),
        (Some(_), Some(end)) if b == 0 => (Some(Lease(None)), Some(single(owner, c, end))),
        (Some(end), Some(_)) if d == 0 => (Some(single(owner, a, end)), Some(Lease(None))),
        (Some(x), Some(_)) if x <= c => {
            let (left, right) = owner.split_at_mut(c);
            (Some(single(left, a, x)), Some(single(right, 0, d)))
        }
        (Some(_), Some(y)) if y <= a => {
            let (left, right) = owner.split_at_mut(a);
            (Some(single(right, 0, b)), Some(single(left, c, y)))
        }
        (Some(end), Some(_)) => (Some(single(owner, a, end)), None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn checked_extent_and_owner_edge() {
        let mut bytes = [0; 256];
        let (bad, last) = pair(&mut bytes, (usize::MAX, 1), (255, 1));
        assert!(bad.is_none());
        let mut last = last.unwrap();
        assert!(last.write(0, 7));
        last.release();
        let (empty, bad) = pair(&mut bytes, (256, 0), (1, usize::MAX));
        assert!(bad.is_none());
        assert_eq!(empty.unwrap().read(0), None);
        assert_eq!(bytes[255], 7);
    }

    #[test]
    fn both_live_with_empty_inside() {
        let mut bytes = [3; 4];
        let (full, empty) = pair(&mut bytes, (0, 4), (2, 0));
        let mut full = full.unwrap();
        let mut empty = empty.unwrap();
        assert!(!empty.write(0, 99));
        assert!(full.write(2, 7));
        assert_eq!(empty.read(0), None);
        assert_eq!(full.read(2), Some(7));
    }
}
