# 0127 · Compare independent checker reports over one exact scope

> **Scope.** This decision advances J19. It compares retained checker reports
> and does not authorize admission or qualify a profile.

## Decision

Each checker report binds a checker identity, kernel identity, statement,
inputs, proof object, disposition and ordered unique reasons. All identities
are non-zero SHA-256 digests. The disposition is one of the repository's five
explicit statuses. A comparison requires distinct checker identities and then
compares kernel, statement, input, proof, status and reason fields. Every
changed field remains an explicit gap.

The complete report is required; matching status or matching proof bytes alone
cannot establish independent checking. Unknown or abbreviated statuses,
missing proof identity and duplicate reasons fail closed.

## Evidence boundary

`tools/checker_independence.py` validates report structure and comparison
independence. It does not execute a checker, authenticate a kernel, inspect a
proof object, or establish that a statement is true. Its result is diagnostic
and always `INCONCLUSIVE`; it cannot qualify J1/J19, S4 or V7. A future
consumer must retain the exact statement, inputs and proof bytes and replay
both checkers independently.

The tests cover matching independent reports, all scope/result drift,
same-checker reuse and malformed reason/status/proof controls.
