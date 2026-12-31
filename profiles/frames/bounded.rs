#![forbid(unsafe_code)]

use crate::field::{self, Error};

#[derive(Clone, Copy)]
struct Sequence<'a> {
    remaining: &'a [u8],
    base: usize,
    depth: u8,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Report {
    pub peak: usize,
    pub fields: Vec<(usize, usize, u8)>,
    pub cursor: usize,
    pub fault: Option<(Error, u8)>,
}

/// Count suspended suffixes only. None means insufficient continuation
/// capacity. A field error within budget still returns its diagnostic.
pub fn parse(input: &[u8], depth: u8, slots: usize) -> Option<Report> {
    let mut stack = [None; u8::MAX as usize];
    let mut live = 0;
    let mut peak = 0;
    let mut fields = Vec::new();
    let mut current = Sequence {
        remaining: input,
        base: 0,
        depth,
    };
    loop {
        let Sequence {
            remaining,
            base,
            depth,
        } = current;
        if remaining.is_empty() {
            if live == 0 {
                return Some(Report {
                    peak,
                    fields,
                    cursor: base,
                    fault: None,
                });
            }
            live -= 1;
            current = stack[live].take().expect("saved suffix");
            continue;
        }
        let item = match field::parse(remaining) {
            Ok(view) => view,
            Err(error) => {
                return Some(Report {
                    peak,
                    fields,
                    cursor: base,
                    fault: Some((error, depth)),
                });
            }
        };
        fields.push((base, item.payload.len(), depth));
        let suffix = Sequence {
            remaining: item.rest,
            base: base + usize::from(item.consumed),
            depth,
        };
        if depth == 0 {
            current = suffix;
        } else {
            if live >= slots {
                return None;
            }
            stack[live] = Some(suffix);
            live += 1;
            peak = peak.max(live);
            current = Sequence {
                remaining: item.payload,
                base: base + 2,
                depth: depth - 1,
            };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_children_return_their_slot() {
        let siblings = [0; 20];
        assert_eq!(parse(&siblings, 255, 0), None);
        let report = parse(&siblings, 255, 1).unwrap();
        assert_eq!((report.peak, report.cursor), (1, 20));
        assert_eq!(report.fields.len(), 10);
        assert_eq!(parse(&siblings, 0, 0).unwrap().peak, 0);
    }

    #[test]
    fn first_fault_precedes_an_unaffordable_sibling() {
        let bytes = [1, 0, 9, 2, 0, 0, 0];
        let report = parse(&bytes, 2, 1).unwrap();
        assert_eq!(report.fault, Some((Error::ShortHeader, 1)));
        assert_eq!(report.cursor, 2);
        assert_eq!(report.fields, [(0, 1, 2)]);
        assert_eq!(report.peak, 1);
    }

    #[test]
    fn blocked_descent_withholds_inner_error() {
        let bytes = [4, 0, 2, 0, 254, 255];
        assert_eq!(parse(&bytes, 2, 1), None);
        let report = parse(&bytes, 2, 2).unwrap();
        assert_eq!(report.fault, Some((Error::LengthOverflow, 0)));
        assert_eq!((report.peak, report.cursor), (2, 4));
    }
}
