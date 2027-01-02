# 0166 · Fence partial meter frames at each monitored use

## Decision

The [ordinary stream](0050-meter-stream.md) preserves an unmatched tag
over every chunk boundary. The [complete-frame monitor](0062-meter-monitor.md)
assumes the transport never carries a tag across a generation boundary.
Neither alone can establish a reset boundary inside a fragmented message.

Keep both interfaces. Add a [stamped fragment caller](../../profiles/meter/transport.rs)
to the same Rust monitor and device. An upstream transport supplies an
ordered sequence with explicit event boundaries.

| Event | Pending state | Monitor effect |
| --- | --- | --- |
| Start with generation, slot and tag | Replace any older header and return it to the caller | No attempt and no reply |
| Restart with a sample and deadline | Clear even on failure | Ordinary E3 restart |
| Finish with a sample, slot and operand | Consume even on failure | Submit the pair only when generation and slot match. Otherwise force an ordinary withdrawal |

A sample comprises generation, tick, grant and readiness. A header
makes no assertion about these at a later use. A finish with no header
also forces withdrawal. This retains the high marks of the finish and
requires a newer restart before another delivery. An invalid command
in a valid pair still consumes its slot and returns a device error.

A header can name generation one and slot zero before the first restart
of generation one. A transport checking labels alone could then combine
that tag with a later operand. For a credit tag followed by a restart
at tick two with deadline four and a finish carrying seven at tick two,
the correct replies are reset to zero and a withheld command. Retaining
the header would also deliver a credit of seven.

## Proof

The [Lean model](../../lean/MeterTransport.lean) checks arbitrary finite
event histories. The stateful transducer agrees with a separate recursive
projection to complete attempts. Splitting the sequence at any point
preserves the projected attempts and pending state when the latter is
threaded through. Only a final start can leave a header. A missing or
misbound header produces a withheld position and the E3 withdrawal state,
independently of the rest of the history.

Compose the transport with any implementation satisfying the E3 contract.
Require its schedule to follow the projected attempts, its reply positions
to agree with delivery and its delivered replies to equal the E1
specification. The delivered frames round-trip through the E1 byte codec.
The [restricted replay](../../lean/MeterMonitorReplay.lean) checks
`Replay.fenced` for the device built from the M0 packet. Reusing the
proof for retention must fail at the kernel. Check the separate
`Replay.retained` refutation. Preserve both older replay roots and the
previous-tick rejection. All new roots retain the transitive axiom audit.

## Comparison

Run `python3 -IB -m unittest discover -s tests -p 'test_meter*.py'` and
`make check`. The [Rust driver](../../profiles/meter/fragments.rs)
observes each delivery, withheld position or header, plus the monitor
state and pending header. It checks displaced headers and the absence
of gate changes at each start. The [reference](../../tools/meter_transport.py)
projects complete attempts, calls the existing E3 oracle and restores
the positions without attempts.

Keep all earlier E1 and E3 comparisons. Across 2,206 histories and
9,333 events, including 2,802 headers, require exact agreement for every
variant at Rust optimization levels zero and three. Include all
three-event suffixes over thirteen representative events after a valid
restart, slot 256, stamp changes, duplicate and missing fragments,
invalid commands, expiration and failed restarts.

| Single change | Different monitor observations | Different pending states |
| --- | ---: | ---: |
| Retain across restart | 2 | 438 |
| Ignore generation | 26 | 0 |
| Ignore slot | 23 | 0 |
| Preserve the grant on a missing or misbound header | 366 | 0 |
| Keep header after finish | 0 | 1,038 |

Count event positions including later effects. The last control shows
why checking only monitor outputs misses retained state. Bind the exact
checker, packet, device, monitor, fragments, controls and transcripts in
the existing `e3.monitor` and `e3.rust` measurements.

## Limits

Trust event classification, ordering, label authenticity, stream
isolation, sampling and atomic use. A falsely labeled fragment or an
unreported boundary remains outside this model. The adapter does not
decode raw serial bytes. The single reviewed Rust caller and its
substitutions supply differential evidence, without a Rust translation
proof. The compiler, host and observation harness remain trusted. No
hardware, interrupt, persistence, release or production qualification
follows. Public replay and admission are unchanged.
