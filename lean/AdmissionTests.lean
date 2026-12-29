import Admission

open Lean Admission

-- Audit the transitive proof dependencies of the named results at build time.
run_cmd do
  for name in [``Admission.precedence, ``Admission.acceptance, ``Admission.aligned,
      ``Admission.referenceBinding, ``Admission.requiredGoal, ``Admission.checkedCandidate,
      ``Admission.rowFacts, ``Admission.coverage, ``Admission.evidenceBound, ``Admission.premise,
      ``Admission.allEligible, ``Admission.noConflict, ``Admission.transitive, ``Admission.acyclic] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then logError m!"unexpected axiom {ax} in {name}"

private def label : Verdict → String
  | .accepted => "ACCEPTED"
  | .refuted => "REFUTED"
  | .invalid => "INVALID"
  | .unsupported => "UNSUPPORTED"
  | .inconclusive => "INCONCLUSIVE"

private structure Sample where
  caseId : Nat
  batch : Batch
  deriving FromJson

-- Only generated development inputs enter this process. No proof import.
def main : IO Unit := do
  let data ← IO.FS.readFile "cases.json"
  let cases ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Sample)))
  for sample in cases do
    let b := sample.batch
    let result := Json.mkObj [
      ("caseId", toJson sample.caseId),
      ("disposition", toJson (label (Admission.evaluate b))),
      ("issues", toJson b.issues),
      ("reasons", toJson (b.rows.map fun r => (Admission.reasons b r).eraseDups))]
    IO.println result.compress
