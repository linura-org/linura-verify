#![forbid(unsafe_code)]
use crate::views::pair;

/// Copy the entire first span into the second. Both ranges must fit,
/// have equal lengths and borrow successfully before the first write.
pub fn copy(owner: &mut [u8], src: (usize, usize), dst: (usize, usize)) -> bool {
    if src.1 != dst.1 {
        return false;
    }
    let (Some(from), Some(mut into)) = pair(owner, src, dst) else {
        return false;
    };
    for i in 0..src.1 {
        let value = from.read(i).expect("granted source");
        assert!(into.write(i, value));
    }
    into.release();
    from.release();
    true
}
