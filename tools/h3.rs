// Fixed differential harness. Only the three reviewed R0 expressions are compiled.
mod high;
mod low;
mod repaired;

fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    assert!(std::panic::catch_unwind(|| high::credit(0, 0)).is_err());
    assert!(std::panic::catch_unwind(|| low::credit(255, 0)).is_err());
    for x in 0..=u8::MAX {
        for y in 0..=u8::MAX {
            assert_eq!(repaired::credit(x, y), x.saturating_add(y));
        }
    }
    println!("2 panics, 65536 returns");
}
