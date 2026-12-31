#![forbid(unsafe_code)]

mod guard;
use std::io::Write;

fn main() {
    let data = std::fs::read("cuts.bin").unwrap();
    let mut out = Vec::new();
    let mut cuts = data.chunks_exact(5);
    for row in &mut cuts {
        let [cap, total, fuel, stage, exit] = <[u8; 5]>::try_from(row).unwrap();
        assert!(stage <= 1);
        macro_rules! run {
            ($n:literal) => {
                guard::observe::<$n>(total, fuel, stage == 1, exit, &mut out)
            };
        }
        match cap {
            0 => run!(0),
            1 => run!(1),
            2 => run!(2),
            4 => run!(4),
            8 => run!(8),
            _ => panic!("unsupported capacity"),
        }
    }
    assert!(cuts.remainder().is_empty());
    std::io::stdout().write_all(&out).unwrap();
}
