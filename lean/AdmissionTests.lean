import Reference

open Lean Admission

-- Audit the transitive proof dependencies of the named results at build time.
run_cmd do
  for name in [``Admission.eligible, ``Admission.permitted, ``Admission.soundRow,
      ``Admission.shape, ``Admission.valid, ``Admission.complete, ``Admission.evaluate,
      ``Admission.Reference.limit, ``Admission.Reference.allowed, ``Admission.Reference.encode,
      ``Admission.Reference.decode, ``Admission.Reference.decodeSound, ``Admission.Reference.malformed,
      ``Admission.Reference.encodedWidth, ``Admission.Reference.decodeComplete,
      ``Admission.Reference.decodeExact, ``Admission.Reference.uniqueReference,
      ``Admission.Reference.wireBinding, ``Admission.Reference.wireExact,
      ``Admission.precedence, ``Admission.acceptance, ``Admission.aligned,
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
  wire : Admission.Reference.WireLinks
  deriving FromJson

private structure Probe where
  caseId : Nat
  role : String
  raw : Array Nat
  deriving FromJson

-- Only generated development inputs enter this process. No proof import.
def main : IO Unit := do
  let data ← IO.FS.readFile "cases.json"
  let cases ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Sample)))
  for sample in cases do
    let b := sample.batch
    let result := Json.mkObj [
      ("caseId", toJson sample.caseId),
      ("wireDisposition", toJson (label (Admission.Reference.evaluateWire b sample.wire))),
      ("disposition", toJson (label (Admission.evaluate b))),
      ("issues", toJson b.issues),
      ("reasons", toJson (b.rows.map fun r => (Admission.reasons b r).eraseDups))]
    IO.println result.compress
  let input ← IO.FS.readFile "references.json"
  let probes ← IO.ofExcept (Json.parse input >>= (fromJson? (α := Array Probe)))
  for probe in probes do
    let decoded := Admission.Reference.decode probe.role probe.raw
    let result := Json.mkObj [("caseId", toJson probe.caseId), ("reference", toJson decoded)]
    IO.println result.compress
