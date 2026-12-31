#![forbid(unsafe_code)]

use crate::device::Meter;

pub enum Action {
    Restart { expires: u8 },
    Send { sequence: u8, tag: u8, data: u8 },
}

/// The caller supplies one complete observation at the instant of use.
pub struct Attempt {
    pub epoch: u8,
    pub tick: u8,
    pub granted: bool,
    pub ready: bool,
    pub action: Action,
}

#[derive(Default)]
pub struct Monitor {
    meter: Meter,
    epoch: u8,
    tick: u8,
    expires: u8,
    sequence: u16,
}

impl Monitor {
    pub fn state(&self) -> (u8, u8, u8, u16) {
        (self.epoch, self.tick, self.expires, self.sequence)
    }

    pub fn receive(&mut self, a: Attempt) -> Option<(bool, u8)> {
        if a.granted && a.ready && a.tick >= self.tick {
            match a.action {
                Action::Restart { expires } if a.epoch > self.epoch && a.tick < expires => {
                    self.epoch = a.epoch;
                    self.tick = a.tick;
                    self.expires = expires;
                    self.sequence = 0;
                    return Some(self.meter.receive(0, 0));
                }
                Action::Send {
                    sequence,
                    tag,
                    data,
                } if a.epoch == self.epoch
                    && u16::from(sequence) == self.sequence
                    && a.tick < self.expires =>
                {
                    self.tick = a.tick;
                    // The largest accepted byte sequence advances to 256, never zero.
                    self.sequence += 1;
                    return Some(self.meter.receive(tag, data));
                }
                _ => {}
            }
        }
        self.epoch = self.epoch.max(a.epoch);
        self.tick = self.tick.max(a.tick);
        self.expires = 0;
        self.sequence = 0;
        None
    }
}
