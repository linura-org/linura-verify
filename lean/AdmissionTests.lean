import ObjectDecoder
import StatementConstruction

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
      ``Admission.RecordIdentity.identify, ``Admission.RecordIdentity.frameExact,
      ``Admission.RecordIdentity.identifyExact, ``Admission.RecordIdentity.check,
      ``Admission.RecordIdentity.checkExact, ``Admission.RecordIdentity.derivedLinks,
      ``Admission.RecordIdentity.frameForExact,
      ``Admission.ObjectResolution.required, ``Admission.ObjectResolution.resolves,
      ``Admission.ObjectResolution.check, ``Admission.ObjectResolution.checkExact,
      ``Admission.ObjectResolution.declared, ``Admission.ObjectResolution.resolved,
      ``Admission.ObjectResolution.uniqueBinding,
      ``Admission.ObjectClosure.valid, ``Admission.ObjectClosure.closed,
      ``Admission.ObjectClosure.check, ``Admission.ObjectClosure.checkExact,
      ``Admission.ObjectClosure.decoded, ``Admission.ObjectClosure.edgeFacts,
      ``Admission.ObjectClosure.closureExact, ``Admission.ObjectClosure.increasing,
      ``Admission.ObjectClosure.acyclic,
      ``Admission.ObjectReader.inventoryFits, ``Admission.ObjectReader.ready, ``Admission.ObjectReader.acquire,
      ``Admission.ObjectReader.refused, ``Admission.ObjectReader.acquired,
      ``Admission.ObjectReader.acquiredBudget,
      ``Admission.ObjectReader.check, ``Admission.ObjectReader.checkExact,
      ``Admission.ObjectReader.reachableBytes,
      ``Admission.Reference.spanWidthExact, ``Admission.ObjectDecoder.read,
      ``Admission.ObjectDecoder.decodeAsExact, ``Admission.ObjectDecoder.readExact,
      ``Admission.ObjectDecoder.exactImports, ``Admission.ObjectDecoder.omission,
      ``Admission.ObjectDecoder.pathExact, ``Admission.ObjectDecoder.snapshotExact,
      ``Admission.ObjectDecoder.checkedSnapshot,
      ``Admission.StatementBinding.agrees, ``Admission.StatementBinding.boundRow,
      ``Admission.StatementBinding.check, ``Admission.StatementBinding.checkExact,
      ``Admission.StatementBinding.namedStatement,
      ``Admission.StatementConstruction.withheld,
      ``Admission.StatementConstruction.check, ``Admission.StatementConstruction.checkExact,
      ``Admission.StatementConstruction.contractSupplied, ``Admission.StatementConstruction.namedProjection,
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
  batchId : Nat
  wireId : Nat
  deriving FromJson

private structure Samples where
  batches : Array Batch
  wires : Array Admission.Reference.WireLinks
  samples : Array Sample
  deriving FromJson

private structure RecordCase where
  caseId : Nat
  batchId : Nat
  context : Admission.RecordBinding.Context
  wire : Admission.Reference.WireLinks
  graphId : Nat
  bundleId : Nat
  decisionId : Nat
  deriving FromJson

private structure RequestCase where
  caseId : Nat
  recordId : Nat
  intent : Admission.RequestBinding.Request
  rawId : Nat
  deriving FromJson

private structure HashInput where
  kind : RecordIdentity.Kind
  rawId : Nat
  header : List Nat
  digest : List Nat
  deriving FromJson

private structure ObjectInput where
  ref : ContentRef
  raw : Array Nat
  header : List Nat
  digest : List Nat
  deriving FromJson

private structure ResolutionCase where
  caseId : Nat
  requestId : Nat
  objectIds : List Nat
  deriving FromJson

private structure ImportInput where
  objectId : Nat
  deps : List ContentRef
  deriving FromJson

private structure EntryInput where
  objectId : Nat
  deps : List ContentRef
  level : Nat
  deriving FromJson

private structure ClosureCase where
  caseId : Nat
  requestId : Nat
  entries : List EntryInput
  decoder : List ImportInput
  model : Option (List Nat)
  deriving FromJson

private structure ReadCase where
  caseId : Nat
  closureId : Nat
  sources : List (Option Nat)
  deriving FromJson

private structure PlanInput where
  rawId : Nat
  rows : List Nat
  deriving FromJson

private structure SelectionCase where
  caseId : Nat
  readId : Nat
  planId : Nat
  deriving FromJson

private structure ConstructionCase where
  caseId : Nat
  readId : Nat
  formula : StatementConstruction.Formula
  deriving FromJson

private structure Suite where
  batches : Array Batch
  blobs : Array String
  checks : Array RecordCase
  requests : Array RequestCase
  hashes : Array HashInput
  objects : Array ObjectInput
  resolutions : Array ResolutionCase
  closures : Array ClosureCase
  reads : Array ReadCase
  choices : Array StatementBinding.Choice
  plans : Array PlanInput
  selections : Array SelectionCase
  constructions : Array ConstructionCase
  deriving FromJson

private def blob (suite : Suite) (index : Nat) : IO (Array Nat) := do
  let some raw := suite.blobs[index]? | throw (IO.userError "unknown record bytes")
  -- Python encodes each byte as a character of the same value.
  let bytes := raw.toList.map Char.toNat
  if bytes.any (· > 255) then throw (IO.userError "non-byte in transport")
  return bytes.toArray

private def binding (suite : Suite) (i : Nat) : IO ObjectResolution.Binding := do
  let some x := suite.objects[i]? | throw (IO.userError "unknown external object")
  return ⟨x.ref, x.raw⟩

-- Decoder fixtures are keyed by role and actual bytes. No fallback to
-- an empty dependency list when the consumer has no answer.
private def certificate (suite : Suite) (trial : ClosureCase) :
    IO (ObjectClosure.Decoder × ObjectClosure.Level × List ObjectClosure.Entry) := do
  let answers ← trial.decoder.mapM fun item => do
    let x ← binding suite item.objectId
    return (x, item.deps)
  let entries ← trial.entries.mapM fun item => do
    let x ← binding suite item.objectId
    return (ObjectClosure.Entry.mk x item.deps, item.level)
  let read : ObjectClosure.Decoder := fun kind raw =>
    (answers.find? fun row => decide (row.1.ref.kind = kind) &&
      RecordBinding.same row.1.raw.toList raw.toList).map Prod.snd
  let read := match trial.model with
    | none => read
    | some model => ObjectDecoder.read model read
  let level : ObjectClosure.Level := fun ref =>
    ((entries.find? fun row => decide (row.1.binding.ref = ref)).map Prod.snd).getD 0
  return (read, level, entries.map Prod.fst)

-- A separate consumer fixture supplies the available bytes. The reader
-- sees the full reference and the requested prefix length.
private def snapshot (suite : Suite) (entries : List ObjectClosure.Entry)
    (sources : List (Option Nat)) : IO ObjectReader.Reader := do
  if entries.length != sources.length then throw (IO.userError "wrong source count")
  let rows ← (entries.zip sources).mapM fun (entry, source) => do
    let ref := entry.binding.ref
    match source with
    | none => return (ref, none)
    | some i => return (ref, some (← binding suite i).raw)
  return fun ref limit => do
    let (_, raw) ← rows.find? fun row => decide (row.1 = ref)
    let data ← raw
    return data.extract 0 limit

open ObjectReader in
private def checkReadLimits : IO Unit := do
  let digest := List.replicate 64 48
  let item : Item := ⟨⟨"proof", 1, Reference.maxObject, digest⟩, []⟩
  let over := { item with ref := { item.ref with bytes := Reference.maxObject + 1 } }
  if !(decide (inventoryFits 50331648 [item])) || decide (inventoryFits 50331649 [item]) ||
      decide (inventoryFits 4 [over]) || decide (inventoryFits 4 [item, item]) then
    throw (IO.userError "bad acquisition budget")
  let small := { item with ref := { item.ref with bytes := 1 } }
  let read : Reader := fun _ limit => if limit = 2 then some #[255] else none
  let row : Array Nat := #[10]
  let p : RecordBinding.Packet := ⟨row, row, row⟩
  if (acquire read row p [small]).isNone || (acquire read row p [small, item]).isSome then
    throw (IO.userError "wrong prefix or conflicting lengths")
  -- The aggregate still fits in every case. Check before the J9 verdict.
  for bad in [#[], #[256], Array.replicate (Reference.maxRecord + 1) 0] do
    if (acquire read bad p [small]).isSome ||
        (acquire read row { p with graph := bad } [small]).isSome ||
        (acquire read row { p with bundle := bad } [small]).isSome ||
        (acquire read row { p with decision := bad } [small]).isSome then
      throw (IO.userError "acquired objects for an invalid record")

-- The development adapter supplies SHA-256 answers for exact byte strings.
-- Never select a digest using only a record index, kind or declared size.
private def lookupDigest (answers : Array (List Nat × List Nat)) (input : List Nat) : List Nat :=
  match answers.find? (fun row => RecordBinding.same row.1 input) with
  | some row => row.2
  | none => []

private def checkIdentityLimits : IO Unit := do
  let digits := List.replicate 64 48
  for bad in [[], digits.tail, 48 :: digits, List.replicate 64 65] do
    if (RecordIdentity.identify (fun _ => bad) .decision #[10]).isSome then
      throw (IO.userError "accepted missing or malformed digest")
  for raw in [#[], #[256], Array.replicate (Admission.Reference.maxRecord + 1) 0] do
    if (RecordIdentity.identify (fun _ => digits) .request raw).isSome then
      throw (IO.userError "accepted invalid record bytes")

open ObjectResolution in
private def checkObjectLimits : IO Unit := do
  if !(decide (fits 4092 4194304 62914560)) || decide (fits 4093 0 0) ||
      decide (fits 4 4194304 62914561) then
    throw (IO.userError "wrong direct inventory limits")
  -- Even with an uninformative digest, reject conflicting lengths.
  let digest := List.replicate 64 48
  let a : Binding := ⟨⟨"proof", 1, 1, digest⟩, #[0]⟩
  let b : Binding := ⟨⟨"proof", 1, 2, digest⟩, #[0, 255]⟩
  let hash : RecordIdentity.Digest := fun _ => digest
  if !(decide (resolves hash [a.ref, a.ref] 4 [a])) ||
      !(decide (resolves hash [b.ref] 4 [b])) ||
      decide (resolves hash [a.ref, b.ref] 4 [a, b]) ||
      decide (resolves hash [a.ref] 67108864 [a]) ||
      decide (resolves (fun _ => []) [a.ref] 4 [a]) then
    throw (IO.userError "ambiguous direct inventory")
  let empty : Binding := ⟨⟨"proof", 1, 0, digest⟩, #[]⟩
  let invalid : List Binding := [empty, { a with raw := #[256] }, { a with raw := #[0, 1] },
    { a with ref := { a.ref with revision := 2 } }]
  for x in invalid do
    if decide (matchesRef hash x) then
      throw (IO.userError "accepted invalid object bytes")

private structure Probe where
  caseId : Nat
  role : String
  raw : Array Nat
  deriving FromJson

-- Only generated development inputs enter this process. No proof import.
def main : IO Unit := do
  let data ← IO.FS.readFile "cases.json"
  let cases ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Samples)))
  for sample in cases.samples do
    let some b := cases.batches[sample.batchId]? | throw (IO.userError "unknown sample batch")
    let some wire := cases.wires[sample.wireId]? | throw (IO.userError "unknown sample links")
    let result := Json.mkObj [
      ("caseId", toJson sample.caseId),
      ("wireDisposition", toJson (label (Admission.Reference.evaluateWire b wire))),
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
  checkIdentityLimits
  checkObjectLimits
  checkReadLimits
  let answers ← suite.hashes.mapM fun item => do
    let raw ← blob suite item.rawId
    return (item.header ++ raw.toList, item.digest)
  let hash := lookupDigest answers
  let inputs ← suite.checks.mapM fun item => do
    let some b := suite.batches[item.batchId]? | throw (IO.userError "unknown batch")
    let graph ← blob suite item.graphId
    let bundle ← blob suite item.bundleId
    let decision ← blob suite item.decisionId
    let packet : Admission.RecordBinding.Packet := ⟨graph, bundle, decision⟩
    let accepted := Admission.RecordBinding.accepts b item.context item.wire packet
    let result := Json.mkObj [("caseId", toJson item.caseId), ("accepted", toJson accepted)]
    IO.println result.compress
    return (item, b, packet)
  for trial in suite.requests do
    let some (item, b, packet) := inputs[trial.recordId]? | throw (IO.userError "unknown record")
    let raw ← blob suite trial.rawId
    let accepted := Admission.RequestBinding.acceptsAll b item.context trial.intent raw item.wire packet
    let identity := RecordIdentity.check hash b item.context trial.intent raw item.wire packet
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("recordId", toJson item.caseId),
      ("valid", toJson (Admission.RequestBinding.validRequest trial.intent)),
      ("matched", toJson (Admission.RequestBinding.requestOK b item.context trial.intent raw)),
      ("accepted", toJson accepted), ("identity", toJson identity)]
    IO.println result.compress
  for i in [:suite.hashes.size] do
    let some item := suite.hashes[i]? | throw (IO.userError "unknown hash input")
    let raw ← blob suite item.rawId
    let ref := RecordIdentity.identify hash item.kind raw
    let result := Json.mkObj [("caseId", toJson i), ("reference", toJson ref)]
    IO.println result.compress

  let externalAnswers := suite.objects.map fun x => (x.header ++ x.raw.toList, x.digest)
  let resolveHash := lookupDigest (answers ++ externalAnswers)
  for trial in suite.resolutions do
    let some req := suite.requests[trial.requestId]? | throw (IO.userError "unknown request")
    let some (item, b, packet) := inputs[req.recordId]? | throw (IO.userError "unknown record")
    let raw ← blob suite req.rawId
    let bindings ← trial.objectIds.mapM (binding suite)
    let ref := ObjectResolution.check resolveHash b item.context req.intent raw item.wire packet bindings
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("reference", toJson ref)]
    IO.println result.compress

  let certificates ← suite.closures.mapM fun trial => do
    let some req := suite.requests[trial.requestId]? | throw (IO.userError "unknown request")
    let some (item, b, packet) := inputs[req.recordId]? | throw (IO.userError "unknown record")
    let raw ← blob suite req.rawId
    let (read, level, entries) ← certificate suite trial
    let ref := ObjectClosure.check resolveHash read level b item.context req.intent raw item.wire packet entries
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("reference", toJson ref)]
    IO.println result.compress
    return (b, item, packet, req, raw, read, level, entries)
  let snapshots ← suite.reads.mapM fun trial => do
    let some (b, item, packet, req, raw, read, level, entries) := certificates[trial.closureId]?
      | throw (IO.userError "unknown closure")
    let get ← snapshot suite entries trial.sources
    let plan := entries.map fun e => ObjectReader.Item.mk e.binding.ref e.deps
    -- Check acquisition separately from the final decision. This second
    -- observation uses the same immutable table, with no extra file I/O.
    let verified := match ObjectReader.acquire get raw packet plan with
      | none => false
      | some es => es.all fun e => decide (ObjectResolution.matchesRef resolveHash e.binding)
    let ref := ObjectReader.check get resolveHash read level b item.context req.intent raw item.wire packet plan
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("verified", toJson verified),
      ("reference", toJson ref)]
    IO.println result.compress
    return (get, plan, trial.closureId)
  let plans ← suite.plans.mapM fun item => do
    let rows ← item.rows.mapM fun i => do
      let some v := suite.choices[i]? | throw (IO.userError "unknown statement")
      return v
    return StatementBinding.Selection.mk (← blob suite item.rawId) rows
  for trial in suite.selections do
    let some s := plans[trial.planId]? | throw (IO.userError "unknown selection")
    let some (get, plan, i) := snapshots[trial.readId]? | throw (IO.userError "unknown snapshot")
    let some (b, item, packet, req, raw, read, level, _) := certificates[i]?
      | throw (IO.userError "unknown closure")
    let ref := StatementBinding.check s get resolveHash read level b item.context req.intent raw item.wire packet plan
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("reference", toJson ref)]
    IO.println result.compress
  for trial in suite.constructions do
    let some (get, plan, i) := snapshots[trial.readId]? | throw (IO.userError "unknown snapshot")
    let some (b, item, packet, req, raw, read, level, _) := certificates[i]?
      | throw (IO.userError "unknown closure")
    let ref := StatementConstruction.check trial.formula get resolveHash read level b item.context
      req.intent raw item.wire packet plan
    let result := Json.mkObj [("caseId", toJson trial.caseId), ("reference", toJson ref)]
    IO.println result.compress
