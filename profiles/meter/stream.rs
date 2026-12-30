#![forbid(unsafe_code)]

use crate::device::Meter;

/// An ordered stream for one meter. Each complete pair delivers a reply
/// immediately, including invalid frames and repeated commands.
#[derive(Default)]
pub struct Receiver {
    device: Meter,
    pending: Option<u8>,
}

impl Receiver {
    /// Return the outstanding tag, if any, without consuming it.
    pub fn feed(&mut self, bytes: &[u8], mut reply: impl FnMut(bool, u8)) -> Option<u8> {
        for &byte in bytes {
            if let Some(tag) = self.pending.take() {
                let (ok, balance) = self.device.receive(tag, byte);
                reply(ok, balance);
            } else {
                self.pending = Some(byte);
            }
        }
        self.pending
    }

    /// Finalization cannot create a frame. Report the exact unmatched tag.
    pub fn finish(self) -> Result<(), u8> {
        match self.pending {
            None => Ok(()),
            Some(tag) => Err(tag),
        }
    }
}
