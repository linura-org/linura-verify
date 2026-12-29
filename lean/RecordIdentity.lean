import RequestBinding

/- J7 constructs the v1 metadata references from the bytes checked at J6.
   The consumer supplies a digest function. No property of SHA-256 is an
   axiom here. An unavailable digest can be represented by an empty list. -/
namespace Admission.RecordIdentity
open Lean Reference RecordBinding RequestBinding

inductive Kind where
  | request | graph | bundle | decision
  deriving FromJson

def Kind.label : Kind → String
  | .request => "request"
  | .graph => "graph"
  | .bundle => "bundle"
  | .decision => "decision"

abbrev Digest := Bytes → Bytes

def usableWithin (bound : Nat) (raw : Array Nat) : Prop :=
  0 < raw.size ∧ raw.size ≤ bound ∧ raw.toList.all (fun n => decide (n < 256)) = true

instance (bound : Nat) (raw : Array Nat) : Decidable (usableWithin bound raw) := by
  unfold usableWithin
  infer_instance

abbrev usable := usableWithin maxRecord

-- The revision is the ASCII digit 1. Count the entire record, including LF.
def headerFor (kind : String) (size : Nat) : Bytes :=
  ascii "linura-verify" ++ [0] ++ ascii kind ++ [0, 49, 0] ++ digitsOf 8 size ++ [0]

def frameFor (kind : String) (raw : Array Nat) : Bytes :=
  headerFor kind raw.size ++ raw.toList

def header (k : Kind) := headerFor k.label
def frame (k : Kind) := frameFor k.label

theorem frameForExact (kind : String) (raw : Array Nat) (small : raw.size < 10 ^ 8) :
    (digitsOf 8 raw.size).foldl accumulate 0 = raw.size ∧
    (frameFor kind raw).take (headerFor kind raw.size).length = headerFor kind raw.size ∧
    (frameFor kind raw).drop (headerFor kind raw.size).length = raw.toList := by
  unfold frameFor
  rw [List.take_left, List.drop_left]
  exact ⟨(digitFacts 8 raw.size small).2.2, rfl, rfl⟩

theorem frameExact (k : Kind) (raw : Array Nat) (ok : usable raw) :
    (digitsOf 8 raw.size).foldl accumulate 0 = raw.size ∧
    (frame k raw).take (header k raw.size).length = header k raw.size ∧
    (frame k raw).drop (header k raw.size).length = raw.toList := by
  exact frameForExact k.label raw (Nat.lt_of_le_of_lt ok.2.1 (by decide))

def identify (hash : Digest) (k : Kind) (raw : Array Nat) : Option ContentRef :=
  if usable raw then
    let d := hash (frame k raw)
    if validDigest d then some ⟨k.label, 1, raw.size, d⟩ else none
  else none

theorem identifyExact (hash : Digest) (k : Kind) (raw : Array Nat) (ref : ContentRef) :
    identify hash k raw = some ref ↔
      usable raw ∧ validDigest (hash (frame k raw)) ∧
      ref = ⟨k.label, 1, raw.size, hash (frame k raw)⟩ := by
  unfold identify
  constructor
  · intro ok
    split at ok
    · rename_i size
      dsimp only at ok
      split at ok
      · rename_i digest
        exact ⟨size, digest, (Option.some.inj ok).symm⟩
      · contradiction
    · contradiction
  · rintro ⟨size, digest, rfl⟩
    rw [ite_eq_left size]
    dsimp only
    rw [ite_eq_left digest]

def consistent (hash : Digest) (raw : Array Nat) (p : Packet) (expected : Records) : Prop :=
  identify hash .request raw = some expected.request ∧
  identify hash .graph p.graph = some expected.graph ∧
  identify hash .bundle p.bundle = some expected.bundle

instance (hash : Digest) (raw : Array Nat) (p : Packet) (expected : Records) :
    Decidable (consistent hash raw p expected) := by
  unfold consistent
  infer_instance

-- A decision has no incoming link. Return its computed reference only
-- after the J6 verdict and all three independent comparisons succeed.
def check (hash : Digest) (b : Batch) (c : RecordBinding.Context) (r : Request)
    (raw : Array Nat) (w : WireLinks) (p : Packet) : Option ContentRef :=
  if acceptsAll b c r raw w p = true ∧ consistent hash raw p b.expected then
    identify hash .decision p.decision
  else none

theorem checkExact (hash : Digest) (b : Batch) (c : RecordBinding.Context) (r : Request)
    (raw : Array Nat) (w : WireLinks) (p : Packet) (d : ContentRef) :
    check hash b c r raw w p = some d ↔
      acceptsAll b c r raw w p = true ∧ consistent hash raw p b.expected ∧
      identify hash .decision p.decision = some d := by
  unfold check
  constructor
  · intro ok
    split at ok
    · rename_i h
      exact ⟨h.1, h.2, ok⟩
    · contradiction
  · rintro ⟨accepted, refs, result⟩
    rw [ite_eq_left (And.intro accepted refs), result]

theorem derivedLinks (hash : Digest) (b : Batch) (c : RecordBinding.Context) (r : Request)
    (raw : Array Nat) (w : WireLinks) (p : Packet) (d : ContentRef)
    (ok : check hash b c r raw w p = some d) :
    identify hash .request raw = some b.observed.graphRequest ∧
    identify hash .request raw = some b.observed.bundleRequest ∧
    identify hash .graph p.graph = some b.observed.bundleGraph ∧
    identify hash .request raw = some b.observed.request ∧
    identify hash .graph p.graph = some b.observed.graph ∧
    identify hash .bundle p.bundle = some b.observed.bundle := by
  obtain ⟨accepted, refs, _⟩ := (checkExact hash b c r raw w p d).mp ok
  obtain ⟨_, _, _, typed, _, _⟩ := (allExact b c r raw w p).mp accepted
  obtain ⟨a, e, f, g, h, i⟩ := referenceBinding b typed
  rw [a, e, f, g, h, i]
  exact ⟨refs.1, refs.1, refs.2.1, refs.1, refs.2.1, refs.2.2⟩

end Admission.RecordIdentity
