#![forbid(unsafe_code)]

mod shared;
mod views;

fn main() {
    let mut owner = [3u8, 4u8];
    let loan = shared::acquire(&owner, 0, 1).unwrap();
    let other = shared::acquire(&owner, 0, 1).unwrap();
    assert_eq!(loan.read(0), Some(3));
    assert_eq!(other.read(0), Some(3));
    assert_eq!(loan.subloan(0, 1).unwrap().read(0), Some(3));
    other.release();
    loan.release();
    let (mut lease, empty) = views::pair(&mut owner, (0, 1), (1, 0));
    assert!(lease.as_mut().unwrap().write(0, 9));
    assert_eq!(lease.as_ref().unwrap().read(0), Some(9));
    empty.unwrap().release();
    lease.unwrap().release();
    assert_eq!(owner[0], 9);

    let after = shared::acquire(&owner, 0, 1).unwrap();
    assert_eq!(after.read(0), Some(9));
    after.release();
    assert!(shared::update(&mut owner, 1, 7));
    assert_eq!(owner, [9, 7]);
    println!("{} {}", owner[0], owner[1]);
}
