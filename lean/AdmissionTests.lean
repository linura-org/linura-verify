import Admission

open Lean Admission

private def natMember (n : Nat) (ns : List Nat) := decide (n ∈ ns)
private def natUnique (ns : List Nat) := decide ns.Nodup
private def natContains (n : Nat) (ns : List Nat) := ns.contains n
private def enumDec (c : Admission.Code) := decide (c = Admission.Code.CHECKED)
private def enumBEq (c : Admission.Code) := c == Admission.Code.CHECKED
private def enumIn (c : Admission.Code) (cs : List Admission.Code) := decide (c ∈ cs)
private def goalEq (g h : Admission.Goal) := decide (g = h)
private def okShape (b : Batch) := decide (Admission.shape b)
private def canUse (b : Batch) (c : Admission.Candidate) := decide (Admission.eligible b c)
#print axioms natMember
#print axioms natUnique
#print axioms natContains
#print axioms enumDec
#print axioms enumBEq
#print axioms enumIn
#print axioms goalEq
#print axioms okShape
#print axioms canUse
#print axioms List.map
#print axioms List.any
#print axioms List.all
#print axioms List.mem_flatMap
#print axioms Admission.codes
#print axioms Admission.permitted
#print axioms Admission.proved
#print axioms Admission.counter
#print axioms Admission.supports
#print axioms Admission.rank
#print axioms Admission.soundRow
#print axioms Admission.valid
#print axioms Admission.complete
#print axioms Admission.evaluate
#print axioms Admission.coverage
#print axioms Admission.transitive
#print axioms Admission.evidenceBound

-- Audit the transitive proof dependencies of the named results at build time.
run_cmd do
  for name in [``Admission.precedence, ``Admission.acceptance, ``Admission.aligned,
      ``Admission.coverage, ``Admission.evidenceBound, ``Admission.premise,
      ``Admission.allEligible, ``Admission.noConflict, ``Admission.transitive, ``Admission.acyclic] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

private def label : Verdict → String
  | .accepted => "ACCEPTED"
  | .refuted => "REFUTED"
  | .invalid => "INVALID"
  | .unsupported => "UNSUPPORTED"
  | .inconclusive => "INCONCLUSIVE"

-- Only generated development inputs enter this process. No proof import.
def main : IO Unit := do
  let data ← IO.FS.readFile "cases.json"
  let cases ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Batch)))
  for b in cases do
    let result := Json.mkObj [
      ("disposition", toJson (label (Admission.evaluate b))),
      ("issues", toJson b.issues),
      ("reasons", toJson (b.rows.map fun r => (Admission.reasons b r).eraseDups))]
    IO.println result.compress
