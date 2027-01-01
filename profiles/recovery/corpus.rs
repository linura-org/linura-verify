#![forbid(unsafe_code)]
mod log;
use log::Log;
use std::io::{self, Write};

fn byte(data: &mut &[u8]) -> u8 {
    let (&n, rest) = data.split_first().unwrap();
    *data = rest;
    n
}

fn vector(data: &mut &[u8]) -> Vec<u8> {
    let n = usize::from(byte(data));
    let (slice, rest) = data.split_at(n);
    *data = rest;
    slice.to_vec()
}

fn main() -> io::Result<()> {
    let input = std::fs::read("recovery.bin")?;
    let mut data = &input[..];
    let mut output = io::BufWriter::new(io::stdout().lock());
    while !data.is_empty() {
        let old = vector(&mut data);
        let batch = vector(&mut data);
        let staged = byte(&mut data);
        let published = match byte(&mut data) {
            0 => false,
            1 => true,
            _ => panic!("invalid publication cut"),
        };
        let mut log = Log::append(old, batch, staged.into(), published).unwrap();
        let (stored, seen) = log.snapshot();
        let mut frames = vec![stored.to_vec(), seen.to_vec()];
        for fuel in vector(&mut data) {
            let (stored, seen) = log.interrupt(fuel.into());
            frames.extend([stored.to_vec(), seen.to_vec()]);
        }
        frames.push(log.finish().to_vec());
        frames.push(log.finish().to_vec());
        writeln!(output, "{}", format!("{frames:?}").replace(' ', ""))?;
    }
    output.flush()
}
