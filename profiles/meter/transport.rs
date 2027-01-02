#![forbid(unsafe_code)]

//! Stamped, ordered fragments. Permission is sampled at use.
//! A header alone has no authority and cannot call the meter.
use crate::monitor::{Action, Attempt, Monitor};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Header {
    pub epoch: u8,
    pub slot: u8,
    pub tag: u8,
}

pub struct Sample {
    pub epoch: u8,
    pub tick: u8,
    pub granted: bool,
    pub ready: bool,
}

#[derive(Default)]
pub struct Transport {
    gate: Monitor,
    pending: Option<Header>,
}

impl Transport {
    pub fn state(&self) -> ((u8, u8, u8, u16), Option<Header>) {
        (self.gate.state(), self.pending)
    }

    /// A new header replaces an unfinished one and returns the displaced value.
    pub fn start(&mut self, header: Header) -> Option<Header> {
        self.pending.replace(header)
    }

    pub fn restart(&mut self, s: Sample, expires: u8) -> Option<(bool, u8)> {
        self.pending = None;
        self.gate.receive(Attempt {
            epoch: s.epoch,
            tick: s.tick,
            granted: s.granted,
            ready: s.ready,
            action: Action::Restart { expires },
        })
    }

    pub fn finish(&mut self, s: Sample, slot: u8, data: u8) -> Option<(bool, u8)> {
        let header = self
            .pending
            .take()
            .filter(|h| h.epoch == s.epoch && h.slot == slot);
        // Missing and mismatched fragments must still pass through the
        // normal withdrawal path, retaining both observation high marks.
        self.gate.receive(Attempt {
            epoch: s.epoch,
            tick: s.tick,
            granted: s.granted && header.is_some(),
            ready: s.ready,
            action: Action::Send {
                sequence: slot,
                tag: header.map_or(0, |h| h.tag),
                data,
            },
        })
    }
}
