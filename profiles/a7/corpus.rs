#![forbid(unsafe_code)]

mod loops;

fn main() {
    use std::io::Write;
    let mut replies = Vec::new();
    for (down, parameter) in [(true, 7), (false, 240), (true, 13), (false, 255)] {
        for x in u8::MIN..=u8::MAX {
            let end = if down {
                loops::drain(x, parameter)
            } else {
                loops::fill(x, parameter)
            };
            replies.push(end);
        }
    }
    std::io::stdout().write_all(&replies).unwrap();
}
