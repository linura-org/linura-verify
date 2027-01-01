# 0133 · Distinguish field loss from a misplaced scanner diagnostic

## Question

Can a regression suite that counts failing cases tell whether it checks
both parts of the [nested scanner](0055-field-sequences.md) result?
Extend [X5](0065-specification-mutations.md) to compare the ordered field
records and the terminal event separately. Keep every original check.
Only the diagnostic comparison may omit either clause.

## Reasoning

The [model](../../lean/ScanAdequacy.lean) projects a report to the
fields, cursor and fault. Work remains a separate obligation. The grammar
implies that the cursor equals the starting position exactly when no
header has been accepted. A child fault advances at least past its parent
header. A suffix starts at or after the end of the current payload.

Compare two changes on failed scans. One discards all fields, preserving
the entire terminal event. The other sets the fault cursor to zero and
preserves the fields. From base zero, each is invisible on a successful
scan or an immediate error and detectable on every delayed error. Lean
proves this coincidence for all model inputs. It also proves that the
two restored clauses recover the complete projected comparison. Audit
the roots with the existing propositional extensionality allowance.

## Reproduction

Run `python3 -I -B tests/test_scan_adequacy.py` for the
[controls](../../tests/test_scan_adequacy.py) and `make check` for
native replay. The [experiment](../../tools/scan_adequacy.py) retains
all 16,153 scanner trials. Reuse the original, reset and ignored-child
Rust transcripts. Compile two additional implementations that clear
fields after an error, one with the reset and one without it. Check the
complete outputs at optimization levels 0 and 3. Compare both failure
masks with Lean for every trial.

| Implementation | All clauses | Fields only | Terminal only |
| --- | ---: | ---: | ---: |
| Original | 0 | 0 | 0 |
| Reset the fault cursor | 2,062 | 0 | 2,062 |
| Clear the prefix on error | 2,062 | 2,062 | 0 |
| Combine both changes | 2,062 | 2,062 | 2,062 |
| Ignore child faults | 1,180 | 20 | 1,180 |

Trial 31, counting from zero, parses `00 00 00` at depth zero. The first
empty field succeeds. The remaining byte is a short header at offset two.
Either lost fact matters even when one comparison leaves it unchecked.
The ignored-child control illustrates a different failure distribution.

Retain the `Scan guarantees` output and `spec.scan` measurement with
source and build pins. A surviving mutation describes the supplied trials
under the selected clause. The theorem concerns the typed model. Extraction,
Rust execution and observation encoding remain assumptions. No independent
reproduction, admission or release qualification follows.
