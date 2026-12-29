// Move up or down by at most two units without crossing the requested goal.
pub fn twice(value: u8, goal: u8) -> u8 {
    let next: u8 = toward(value, goal);
    self::toward(next, goal)
}

pub fn toward(value: u8, goal: u8) -> u8 {
    backward::shift(crate::forward::shift(value, goal), goal)
}

pub mod forward;

pub mod backward {
    pub fn shift(value: u8, goal: u8) -> u8 {
        if value > goal {
            value - 1u8
        } else {
            value
        }
    }

    pub fn pair(value: u8, goal: u8) -> u8 {
        super::twice(goal, value)
    }
}
