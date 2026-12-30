pub fn clamp(x: u8, top: u8) -> u8 {
    if x > top {
        return top;
    }
    x
}

pub fn advance(x: u8, skip: bool) -> u8 {
    if skip {
        return x;
    }
    if x > 250u8 {
        return x - 1u8;
    }
    x + 5u8
}

pub fn guarded(x: i8, stop: bool) -> i8 {
    let v: i8 = x + 1i8;
    if stop {
        return v;
    }
    if v + 1i8 > 0i8 {
        return v + 2i8;
    }
    return v - 2i8;
}

pub fn linked(x: u8, skip: bool) -> u8 {
    if skip {
        return clamp(advance(x, false), 251u8);
    }
    clamp(x + 1u8, 240u8)
}

pub fn tick(stop: bool) {
    if stop {
        return;
    }
}
