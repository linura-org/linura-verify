#![forbid(unsafe_code)]

mod views;

// The caller keeps the original mutable lease across the helper call. The
// helper may retire it; a successful return does not prove that it is usable.
fn helper(schedule: &[u8], original: &mut Option<views::Lease<'_>>) {
    for &event in schedule {
        if event == 0 || event == 2 {
            original.take().map(|lease| lease.release());
        }
    }
}

fn diagnose(rely: u8, schedule: &[u8]) -> u8 {
    let outside_forbidden = schedule.iter().any(|&event| {
        (event == 2) && rely != 2 || (event == 3) && rely == 0
    });
    if outside_forbidden {
        return 2;
    }
    let mut owner = [7u8, 9u8];
    let (lease, _) = views::pair(&mut owner, (0, 1), (1, 0));
    let mut original = lease;
    helper(schedule, &mut original);
    if original.as_ref().and_then(|lease| lease.read(0)).is_some() { 0 } else { 1 }
}

fn main() {
    let input = std::fs::read("routes.bin").unwrap();
    let mut rest = &input[..];
    let mut output = Vec::new();
    while !rest.is_empty() {
        let rely = rest[0];
        let len = rest[1] as usize;
        let (events, tail) = rest[2..].split_at(len);
        let status = diagnose(rely, events);
        output.extend([rely, len as u8, status, (status == 0) as u8]);
        rest = tail;
    }
    std::fs::write("results.bin", output).unwrap();
}
