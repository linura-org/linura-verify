# 0157 · Distinguish constructor cuts, cleanup order and outstanding owners

## Question

Can a cleanup contract check the right number of destructors and still
miss a lifetime error? Can correct event lists hide why construction
stopped? Use the actual [B4 guard campaign](0143-guard-cleanup.md)
as the fixed input to an X5 specification study. Keep the complete
comparison mandatory. No reduced predicate can authorize a run.

The [experiment](../../tools/cleanup_adequacy.py) consumes the nine
existing checked Rust transcripts directly. Compile two additional
observer changes separately. One moves the pending owner after the
buffer slots in the abort record. The other reports staging as a
rejected push. These change the reported observation alone.
The existing declaration-order mutation changes actual cleanup.
Abort remains a model of withheld cleanup. Unknown exits produce no
account and cannot substitute for a normal exit with empty lists.

## Argument

Suppose a pending token precedes a nonempty stack of distinct owners.
Moving it to the end preserves the length and permutation. The first
token changes. The [Lean proof](../../lean/CleanupAdequacy.lean)
applies this fact to the B3 partition. On normal and unwind paths
the order matters in the release log. On abort it matters in the
outstanding obligations. No order check applies to a missing account.

At capacity, staging the next token and failing a push of that token
can leave identical storage, pending owner, untouched suffix and
account. Their stop reasons remain distinct. The corresponding proof
covers all capacities, including zero, and every modeled exit.
Audit the roots with only propositional extensionality allowed.

## Reproduce

Run `python3 -IB tests/test_cleanup_adequacy.py` and `make check`.
Use the same 1,340 ordered inputs for all eleven implementations and
observers. Require Rust with overflow checks at optimization levels
0 and 3, the Lean observations and the Python reference to agree.
The [mutation evaluator](../../tools/spec_mutations.py) keeps the
first distinguishing case and failure count for each rule. Restoring
all three clauses must recover the exact comparison in full.

| Change | Full comparison | Cut and list lengths | Event lists only |
| --- | ---: | ---: | ---: |
| Baseline and inclusive fuel guard | 0 | 0 | 0 |
| Delay cleanup of the pending owner | 264 | 0 | 264 |
| Report pending abort debt last | 132 | 0 | 132 |
| Report a staged token as refused | 450 | 450 | 0 |
| Suppress destructor observations | 580 | 580 | 580 |

Counts are differing inputs. Dropping only the release comparison
hides the first ordering fault. Dropping only the outstanding list
hides the second. These findings do not establish completeness on
other inputs. The nested I1 phase `spec.cleanup` records the results
and binds the original guard projection, instrumentation, inputs and
transcripts. Its time is already included in `cleanup.correspondence`.

The study assumes stable token identities, the reviewed Rust and Lean
models, the toolchains and the observer. It makes no claim about
panicking destructors, arbitrary Rust unwinding or host abort behavior.
Independent reproduction and production qualification remain open.
