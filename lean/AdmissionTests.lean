import Admission

open Lean Admission

#print axioms Admission.eligible
#print axioms Admission.permitted
#print axioms Admission.proved
#print axioms Admission.counter
#print axioms Admission.supports
#print axioms Admission.soundRow
#print axioms Admission.shape
#print axioms Admission.valid
#print axioms Admission.complete
#print axioms Admission.evaluate
#print axioms Admission.coverage
#print axioms Admission.acyclic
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
      ("reasons", toJson (b.rows.map fun r => (Admission.reasons r).eraseDups))]
    IO.println result.compress
