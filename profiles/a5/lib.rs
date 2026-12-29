pub fn idle() {}

pub fn ceiling() -> u128 {
    340282366920938463463374607431768211455u128
}

pub fn below(left: i8, right: i8) -> bool {
    right > left
}

pub fn advance(value: i8, goal: i8, enabled: bool) -> i8 {
    let rising: bool = below(value, goal);
    let falling: bool = below(goal, value);
    if enabled {
        if rising {
            value + 1i8
        } else {
            if falling {
                value - 1i8
            } else {
                value
            }
        }
    } else {
        value
    }
}

pub fn reflect(value: u16) -> u16 {
    65535u16 - value
}

pub fn offset(base: i32, delta: i32) -> i32 {
    base + delta
}

pub fn debit(balance: u64, amount: u64) -> u64 {
    balance - amount
}

pub fn conditional(enabled: bool, base: i64, delta: i64) -> i64 {
    if enabled {
        base + delta
    } else {
        base
    }
}

pub fn select(flag: bool, count: u32, limit: u32, sample: i16, fallback: i16) -> i16 {
    if flag {
        if count > limit {
            fallback
        } else {
            sample
        }
    } else {
        fallback
    }
}

pub fn choose(index: u8, cutoff: u8, on: i128, off: i128, token: ()) -> i128 {
    if index > cutoff {
        on
    } else {
        off
    }
}

pub fn minimum() -> i128 {
    choose(1u8, 0u8, -170141183460469231731687303715884105728i128, 1i128, idle())
}
