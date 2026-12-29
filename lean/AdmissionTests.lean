import RequestBinding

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
      ``Admission.RecordBinding.accepts, ``Admission.RecordBinding.fixedLayout,
      ``Admission.RecordBinding.acceptanceExact, ``Admission.RecordBinding.uniquePacket,
      ``Admission.RequestBinding.validRequest, ``Admission.RequestBinding.requestOK,
      ``Admission.RequestBinding.acceptsAll, ``Admission.RequestBinding.requestExact,
      ``Admission.RequestBinding.allExact, ``Admission.RequestBinding.uniqueRecords,
      ``Admission.RequestBinding.namedCoverage,
      ``Admission.precedence, ``Admission.acceptance, ``Admission.aligned,
      ``Admission.referenceBinding, ``Admission.requiredGoal, ``Admission.checkedCandidate,
      ``Admission.rowFacts, ``Admission.coverage, ``Admission.evidenceBound, ``Admission.premise,
      ``Admission.allEligible, ``Admission.noConflict, ``Admission.transitive, ``Admission.acyclic] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then
        -- Report a bounded dependency path to help locate the first offending lemma.
        -- Only collectAxioms above decides whether the audit fails.
        let mut path := #[name]
        let mut current := name
        for _ in [:12] do
          let some info := (← getEnv).find? current | break
          let deps := match info with
            | .thmInfo t => t.value.getUsedConstants
            | .defnInfo d => d.value.getUsedConstants
            | _ => #[]
          let mut next := none
          for dep in deps do
            if !path.contains dep && (← Lean.collectAxioms dep).contains ax then
              next := some dep
              break
          let some dep := next | break
          path := path.push dep
          current := dep
        logError m!"unexpected axiom {ax} in {name} via {path}"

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

private structure RecordCase where
  caseId : Nat
  batchId : Nat
  context : Admission.RecordBinding.Context
  wire : Admission.Reference.WireLinks
  packet : Admission.RecordBinding.Packet
  deriving FromJson

private structure RequestCase where
  caseId : Nat
  recordId : Nat
  intent : Admission.RequestBinding.Request
  raw : Array Nat
  deriving FromJson

private structure Suite where
  batches : Array Batch
  checks : Array RecordCase
  requests : Array RequestCase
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
  let records ← IO.FS.readFile "records.json"
  let suite ← IO.ofExcept (Json.parse records >>= (fromJson? (α := Suite)))
  for item in suite.checks do
    let some b := suite.batches[item.batchId]? | throw (IO.userError "unknown batch")
    let accepted := Admission.RecordBinding.accepts b item.context item.wire item.packet
    let result := Json.mkObj [("caseId", toJson item.caseId), ("accepted", toJson accepted)]
    IO.println result.compress
  for trial in suite.requests do
    let some item := suite.checks[trial.recordId]? | throw (IO.userError "unknown record")
    let some b := suite.batches[item.batchId]? | throw (IO.userError "unknown batch")
    let accepted := Admission.RequestBinding.acceptsAll b item.context trial.intent trial.raw
      item.wire item.packet
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("recordId", toJson item.caseId),
      ("valid", toJson (Admission.RequestBinding.validRequest trial.intent)),
      ("matched", toJson (Admission.RequestBinding.requestOK b item.context trial.intent trial.raw)),
      ("accepted", toJson accepted)]
    IO.println result.compress
