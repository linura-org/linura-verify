pub struct Field {
    pub depth: u8,
    pub offset: u32,
    pub size: u16,
}

#[derive(PartialEq, Eq)]
pub enum Terminal {
    ShortHeader(u8, u32),
    Overflow(u8, u32),
    ShortPayload(u8, u32),
    Success(u32),
}

pub struct Report {
    pub fields: Vec<Field>,
    pub end: Terminal,
}

pub fn receive(mut bytes: &[u8]) -> Option<(Report, &[u8])> {
    let mut fields = Vec::new();
    loop {
        let (&[tag, depth, a, b, c, d], tail) = bytes.split_first_chunk::<6>()?;
        let offset = u32::from_le_bytes([a, b, c, d]);
        let end = match tag {
            0 => Terminal::ShortHeader(depth, offset),
            1 => Terminal::Overflow(depth, offset),
            2 => Terminal::ShortPayload(depth, offset),
            3 => {
                let (size, rest) = tail.split_first_chunk::<2>()?;
                fields.push(Field {
                    depth,
                    offset,
                    size: u16::from_le_bytes(*size),
                });
                bytes = rest;
                continue;
            }
            4 if depth == 0 => Terminal::Success(offset),
            _ => return None,
        };
        return Some((Report { fields, end }, tail));
    }
}
