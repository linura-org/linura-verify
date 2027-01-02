# 0100 · Compare independently retained F6 observations

> **Current cross-reference.** [G4](../../ROADMAP.md#identifier-inventory) concerns the provenance and independence of the target observations. [F6](0071-native-leaves.md) supplies the expected result for each stream.

## Decision

Two captures can agree even if both miss the same borrow. Compare every
stream against the existing [F6 oracle](../../tools/f6.py) and then compare
the two streams directly. Keep each side's first differing entry, operands,
register and raw bytes. The [comparison tool](../../tools/target_evidence.py)
accepts only the [F6 corpus](../../lean/F6Corpus.lean). It does not collect
compiled scalar traces or execute supplied bytes.

The [G and I roadmap](../../ROADMAP.md) requires independent hardware
evidence before a portability claim. This check can expose disagreement
and missing evidence. Actual independent physical collection remains open.

## Record the inputs

Start on a reviewed immutable checkout. Record its full lowercase Git
commit ID and the following scope before each collection. On the consumer
side, derive the expected scope independently.

```sh
revision=$(git rev-parse HEAD)
python3 -I -B tools/target_evidence.py scope "$revision"
```

The revision is supplied externally. It does not authenticate the checkout.
The artifact and workload are the exact image and checker input identities
used in [F6 replay](0071-native-leaves.md). Campaign `source` is now required
to equal the same checked-input identity as `workload`; a nonzero
self-reported source digest cannot substitute for the repository inputs.
The contract digest covers the
register convention, entry order, pair count and lane order.

Retain a binary stream of 589,824 bytes. In order, use add, subtract and
wrapping add. For each, enumerate left and then right from 0 to 255,
with the right operand varying fastest. Emit AL, DL and BL in that order,
including raw AL on fault. The model starts with BL equal to 37. The
stream omits stack and control-flow state. Replay still checks the full
model and its substitution controls separately.

The collection record is a canonical JSON object of at most 4,096 bytes
with sorted keys, compact separators and one final newline. Include all
four scope fields plus the following fields.

| Field | Value |
| --- | --- |
| `format` | `linura-verify.f6-observation/v1` |
| `run` | Unique pseudonymous identifier for this collection |
| `target` | Stable pseudonymous identifier for the observed target |
| `runtime` | Runtime identifier of 1–128 ASCII letters, digits or `._+~-` |
| `result` | SHA-256 digest of the complete binary stream |

Identifiers for run, target and collection site use 64 lowercase hex
characters. Preserve the digest of the record through a separate trusted
channel. Use a stable site identifier for the collecting host. Supply
the digest, site and classification independently of record content.
Use `simulation` for model output even on a physical host. Reserve
`physical` for independently documented hardware collection. Otherwise
use `unverified`. An unsupported or unobserved second target remains open.

## Compare offline

```sh
python3 -I -B tools/target_evidence.py compare "$revision" \
  first.json "$FIRST_PIN" simulation "$FIRST_SITE" first.bin \
  repeat.json "$REPEAT_PIN" unverified "$REPEAT_SITE" repeat.bin
```

Omit the last five arguments when no repeat exists. The consumer chooses
both files for each observation. The record cannot select paths. Bounded
regular-file reads reject redirects, trailing bytes and truncation.
Malformed records, wrong file digests, reused runs, shared targets or
shared sites stop comparison with exit 2 and no report.

A complete diagnostic exits 5 and remains `INCONCLUSIVE`. Read `gaps`
for every stale scope field, unavailable repeat, unconfirmed physical
site, runtime change, oracle mismatch or disagreement. A match means there
were no detected gaps under the supplied classifications. It establishes
neither independent collection nor hardware identity. No admission,
qualification, trust policy or proof replay consumes the result.

Run the [offline regressions](../../tests/test_target_evidence.py) with
`python3 -I -B -m unittest discover -s tests -p test_target_evidence.py`.
They generate a separate arithmetic fixture over all 196,608 calls,
reproduce a shared missed borrow and locate a final saved-byte clobber.
The fixture labels exercise the reader and convey no physical evidence.
