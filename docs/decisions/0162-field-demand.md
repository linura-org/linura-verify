# 0162 · Request exactly the next missing field bytes

## Decision

Reuse the [checked length decoder](0110-checked-slice-projection.md)
when a caller has only a prefix. A short payload alone does not determine
how many bytes the caller should request. With `03 00 61`, asking for three
bytes repeats the declared length. It can delay delivery until one byte
of a following message arrives. Two bytes suffice.

The [Rust caller](../../profiles/demand/demand.rs) requests the missing
header bytes first. With a complete header it either rejects a length
whose consumed count would overflow, requests the missing body bytes,
or returns the original borrowed field. A short prefix at end of input
remains incomplete. No retry can repair an overflowing header.

## Proof

The [A13 consumer](../../lean/FieldDemand.lean) checks the projected
decoder and all four caller arms together. For every admitted slice it
retains the original field contract and gives the exact next decision.
A short-payload reply implies two readable header bytes, a positive
remaining length and an end position at most 65,535.

The extension premise requires the same visible bytes in order, even
if the backing allocation changes. A shorter delivery leaves exactly
the outstanding deficit. Reaching the payload boundary yields that
consumed length. A rejected or complete first field keeps its status
and consumed count when more bytes appear. The unused suffix can grow.

Starting with any such prefix, offering at most two further reads capped
at the available end gives the same answer as polling the complete
input. The bound counts logical requests. The diagnostic probes at one
byte before a requested end are separate test observations.

## Checks

Run `python3 -IB -m unittest discover -s tests -p test_field_demand.py`
for regressions and `make check` for the integrated campaign. The existing
parser job passes its exact decoder packet and 66,075 cases to the
[Lean driver](../../lean/FieldDemandTests.lean). Of 60 combinations,
the three accepted decoder variants paired with the original caller pass.
Only the reviewed caller and four exact source substitutions are modeled.
Unrecognized source fails before compilation.

The [Rust receiver](../../profiles/demand/receive.rs) compares direct
polls and four initial visibility choices per case. Check the original
payload and remainder addresses. Compare every reply and retry decision
at optimization levels 0 and 3. Asking for an entire header, retrying
overflow, repeating the declared size and requesting zero on success
change 256, 4, 7 and 274 direct replies respectively. Each also violates
the retry checks. The [driver](../../tools/field_demand.py) binds
`parser.demand` to the decoder measurements, source, layouts, whole
case batch, expected bytes and effective controls. The 991,185-byte Lean
output fits the existing packet limit.

## Limits

Trust the Rust projection and module wiring, standard library, compiler,
host and test transport. The proof covers immutable prefix extension.
The retries model bytes already available to the receiver. They give no
guarantee about asynchronous arrival, cancellation, physical timing or
reuse of earlier borrows after a buffer change. There is no new R0
admission, public proof format, release authority or qualification claim.
