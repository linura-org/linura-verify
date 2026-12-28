# 0003 · Keep evidence metadata separate from proof bytes

Proposed for [S0.2](../evidence-format.md).

Two tools must agree on which bytes identify a request before they can compare results. Ordinary JSON permits different spacing, number spellings and string escapes. A reader that keeps only the last duplicate key can even see a different request from the one another tool checked.

Use a closed JSON subset for the four metadata records. Keep source, terms, proof objects and trust data outside those records. A typed, length-bound reference preserves their original bytes. This lets a tool compare requests before it knows how to read a proof. It still has to validate the referenced content before replay.

Full Unicode identifiers and floating-point metadata would require additional cross-language ordering and formatting rules. A binary container would also need an inspection tool. Printable ASCII and integers suffice for the first two contracts. New profiles that need more should introduce reviewed revisions with byte vectors. The current layer cannot carry arbitrary display text inline.

A single worker-supplied manifest would simplify transport but let an omitted obligation disappear from both the plan and its evidence. The consumer reconstructs the graph first. The cost is a second derivation and explicit rows even for unanswered goals. The benefit is that an incomplete submission is distinguishable from a changed request.

A single result per claim would hide whether a second submission was checked. Keep a result for each candidate in bundle order. The decision binds the entire bundle, so an index identifies the payload, checker and origin without copying their references into each finding. The sorted reason set is a derived summary. Readers must check it against the individual results.
