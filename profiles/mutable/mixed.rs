#![forbid(unsafe_code)]

#[path = "../borrow/views.rs"]
mod shared;
mod views;

fn main() {
    let mut owner = [3u8, 4u8];
    let loan = shared::acquire(&owner, 0, 1).unwrap();
    assert_eq!(loan.read(0), Some(3));
    loan.release();
    let (mut lease, empty) = views::pair(&mut owner, (0, 1), (1, 0));
    assert!(lease.as_mut().unwrap().write(0, 9));
    empty.unwrap().release();
    lease.unwrap().release();
    assert_eq!(owner[0], 9);
}
