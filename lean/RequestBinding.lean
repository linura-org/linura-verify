import RecordBinding

/- J6 binds the consumer's request to the J5 records. The consumer still
   computes identities and selects the statements and trust snapshot. -/
namespace Admission.RequestBinding
open Lean Reference RecordBinding

structure Target where
  configuration : ContentRef
  target : String
  deriving FromJson

structure Request where
  entry : String
  profile : String
  contract : ContentRef
  model : ContentRef
  policy : ContentRef
  semantics : ContentRef
  trust : ContentRef
  mapping : Option ContentRef
  source : Option ContentRef
  targets : List Target
  deriving FromJson

private def lower (x : Nat) := decide (97 ≤ x ∧ x ≤ 122)

private def targetOK (t : Target) : Bool :=
  let xs := ascii t.target
  decide (allowed "configuration" t.configuration ∧ xs.length ≤ 64) &&
    lower (xs.headD 0) && xs.all fun x =>
      lower x || decide ((48 ≤ x ∧ x ≤ 57) ∨ x = 45 ∨ x = 95)

-- Use the strict lexicographic order on lists of ASCII bytes. The
-- String comparison goes through an array proof outside our axiom policy.
private def orderedAfter (prev : Bytes) : List Target → Bool
  | [] => true
  | t :: ts =>
    let name := ascii t.target
    targetOK t && decide (prev < name) && orderedAfter name ts

private def scope (r : Request) : Bool :=
  match r.source, r.mapping with
  | none, none => decide (r.profile = "M0")
  | some src, some m =>
    decide (r.profile = "R0" ∧ allowed "source" src ∧ allowed "mapping" m)
  | none, some _ => false
  | some _, none => false

def validRequest (r : Request) : Bool :=
  decide ((r.entry = "credit" ∨ r.entry = "remaining") ∧
    0 < r.targets.length ∧ r.targets.length ≤ 16 ∧
    allowed "contract" r.contract ∧ allowed "model" r.model ∧
    allowed "policy" r.policy ∧ allowed "semantics" r.semantics ∧
    allowed "trust" r.trust) && scope r && orderedAfter [] r.targets

private def binding (t : Target) : Bytes :=
  ascii "{\"configuration\":" ++ encode t.configuration ++
    ascii ",\"target\":" ++ quoteName t.target ++ [125]

private def optionalRef (key : String) : Option ContentRef → Bytes
  | none => []
  | some ref => [44] ++ quoteName key ++ [58] ++ encode ref

def requestBytes (r : Request) : Array Nat :=
  (ascii "{\"action\":\"evaluate\",\"contract\":" ++ encode r.contract ++
    ascii ",\"entry\":" ++ quoteName r.entry ++ ascii ",\"kind\":\"request\"" ++
    optionalRef "mapping" r.mapping ++ ascii ",\"mode\":\"experimental\",\"model\":" ++
    encode r.model ++ ascii ",\"policy\":" ++ encode r.policy ++
    ascii ",\"profile\":" ++ quoteName r.profile ++ ascii ",\"revision\":1,\"semantics\":" ++
    encode r.semantics ++ optionalRef "source" r.source ++
    ascii ",\"targets\":" ++ arrayOf binding r.targets ++ ascii ",\"trust\":" ++
    encode r.trust ++ ascii "}\n").toArray

-- Read back numeric symbols from the same table as the J5 rows.
-- The empty fallback cannot match a valid target or claim.
def nameOf (c : RecordBinding.Context) (i : Nat) : String := c.names[i]?.getD ""

def requiredClaims (r : Request) : List String :=
  let model := ["D", "E", "F", "S", "T"]
  if r.profile = "R0" then "B" :: model else model

def planMatches (b : Batch) (c : RecordBinding.Context) (r : Request) : Prop :=
  b.targets.map (nameOf c) = r.targets.map Target.target ∧
  b.claims.map (nameOf c) = requiredClaims r ∧ nameOf c b.bridge = "B"

instance (b : Batch) (c : RecordBinding.Context) (r : Request) : Decidable (planMatches b c r) := by
  unfold planMatches
  infer_instance

def requestOK (b : Batch) (c : RecordBinding.Context) (r : Request) (raw : Array Nat) : Bool :=
  decide (raw.size ≤ maxRecord ∧ raw.size = b.expected.request.bytes ∧
    validRequest r = true ∧ planMatches b c r ∧ same raw.toList (requestBytes r).toList = true)

theorem requestExact (b : Batch) (c : RecordBinding.Context) (r : Request) (raw : Array Nat) :
    requestOK b c r raw = true ↔ raw.size ≤ maxRecord ∧ raw.size = b.expected.request.bytes ∧
      validRequest r = true ∧ planMatches b c r ∧ raw = requestBytes r := by
  unfold requestOK
  rw [decide_eq_true_eq, arrayExact]

def acceptsAll (b : Batch) (c : RecordBinding.Context) (r : Request) (raw : Array Nat)
    (w : WireLinks) (p : Packet) : Bool :=
  requestOK b c r raw && accepts b c w p

theorem allExact (b : Batch) (c : RecordBinding.Context) (r : Request) (raw : Array Nat)
    (w : WireLinks) (p : Packet) :
    acceptsAll b c r raw w p = true ↔
      (raw.size ≤ maxRecord ∧ raw.size = b.expected.request.bytes ∧
        validRequest r = true ∧ planMatches b c r ∧ raw = requestBytes r) ∧
      (bounded b p ∧ safe b c = true ∧ evaluate b = .accepted ∧ canonicalLinks w b.expected ∧
        p = RecordBinding.render b c (expectedWire b.expected)) := by
  unfold acceptsAll
  rw [Bool.and_eq_true_iff, requestExact, acceptanceExact]

theorem uniqueRecords (b : Batch) (c : RecordBinding.Context) (r : Request)
    (x y : Array Nat) (u v : WireLinks) (p q : Packet)
    (hp : acceptsAll b c r x u p = true) (hq : acceptsAll b c r y v q = true) :
    x = y ∧ p = q := by
  obtain ⟨⟨_, _, _, _, hx⟩, _, _, _, _, left⟩ := (allExact b c r x u p).mp hp
  obtain ⟨⟨_, _, _, _, hy⟩, _, _, _, _, right⟩ := (allExact b c r y v q).mp hq
  exact ⟨hx.trans hy.symm, left.trans right.symm⟩

-- Lift J1 coverage from interned identifiers to the requested names.
theorem namedCoverage (b : Batch) (c : RecordBinding.Context) (r : Request)
    (raw : Array Nat) (w : WireLinks) (p : Packet) (ok : acceptsAll b c r raw w p = true)
    (t k : String) (ht : t ∈ r.targets.map Target.target) (hk : k ∈ requiredClaims r) :
    ∃ row ∈ b.rows, nameOf c row.goal.key.target = t ∧ nameOf c row.goal.key.claim = k ∧
      proved row = true := by
  obtain ⟨⟨_, _, _, plan, _⟩, _, _, typed, _, _⟩ := (allExact b c r raw w p).mp ok
  rw [← plan.1] at ht
  rw [← plan.2.1] at hk
  obtain ⟨i, hi, ti⟩ := mapOut ht
  obtain ⟨j, hj, kj⟩ := mapOut hk
  obtain ⟨row, mem, key⟩ := coverage b typed i j hi hj
  refine ⟨row, mem, ?_, ?_, (rowFacts b typed row mem).2⟩
  · rw [key]
    exact ti
  · rw [key]
    exact kj

end Admission.RequestBinding
