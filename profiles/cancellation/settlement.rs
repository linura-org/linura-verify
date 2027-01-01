// One cancellation per invocation. A turn performs the entire operation.
// Late cancellation cannot destroy the result waiting for its caller.
use crate::bounded::Queue;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Reply {
    Pushed,
    Full(u8),
    Popped(Option<u8>),
}

pub enum Invocation {
    Pending(Option<u8>),
    Withdrawn,
    Completed(Reply, bool),
}

impl Invocation {
    pub fn cancel(&mut self) -> bool {
        match self {
            Self::Pending(_) => {
                *self = Self::Withdrawn;
                true
            }
            Self::Completed(_, late) if !*late => {
                *late = true;
                false
            }
            _ => panic!("duplicate cancellation"),
        }
    }

    pub fn execute(&mut self, queue: &Queue<u8>) -> bool {
        let reply = match self {
            Self::Withdrawn => return false,
            Self::Completed(..) => panic!("duplicate turn"),
            Self::Pending(Some(item)) => match queue.try_push(*item) {
                Ok(()) => Reply::Pushed,
                Err(rejected) => {
                    assert_eq!(*item, rejected);
                    Reply::Full(rejected)
                }
            },
            Self::Pending(None) => Reply::Popped(queue.pop()),
        };
        *self = Self::Completed(reply, false);
        true
    }

    pub fn finish(self) -> Option<Reply> {
        match self {
            Self::Pending(_) => panic!("unsettled call"),
            Self::Withdrawn => None,
            Self::Completed(reply, _) => Some(reply),
        }
    }
}
