import Admission

/- J3 checks one embedded v1 reference at a time. The consumer supplies the
   field role and the complete byte slice, without a record terminator. -/
namespace Admission.Reference
open Lean

def maxWidth : Nat := 130

private def ascii (s : String) : List Nat := s.toList.map Char.toNat

private def decimal (n : Nat) : Bool := decide (48 ≤ n ∧ n ≤ 57)

private def hexDigit (c : Char) : Bool :=
  decimal c.toNat || decide (97 ≤ c.toNat ∧ c.toNat ≤ 102)

def limit (role : String) : Nat :=
  if role ∈ ["request", "graph", "bundle"] then 1048576 else 16777216

def allowed (role : String) (r : ContentRef) : Prop :=
  ((role = "payload" ∧ r.kind ∈ ["proof", "witness"]) ∨
   (role ∈ ["request", "graph", "bundle", "model", "source", "mapping", "configuration",
            "contract", "semantics", "policy", "trust", "coverage", "statement", "checker",
            "origin", "audit"] ∧ r.kind = role)) ∧
  r.revision = 1 ∧ 0 < r.bytes ∧ r.bytes ≤ limit role ∧
  r.sha256.toList.length = 64 ∧ r.sha256.toList.all hexDigit = true

instance (role : String) (r : ContentRef) : Decidable (allowed role r) := by
  unfold allowed
  infer_instance

def encode (r : ContentRef) : List Nat :=
  ascii ("{\"bytes\":" ++ toString r.bytes ++ ",\"kind\":\"" ++ r.kind ++
         "\",\"revision\":1,\"sha256\":\"" ++ r.sha256 ++ "\"}")

-- Extract only bounded fields. Punctuation, ordering, decimal spelling and
-- the entire suffix are checked by comparison with the canonical encoding.
private def propose (raw : Array Nat) : ContentRef :=
  let body := raw.toList.drop (ascii "{\"bytes\":").length
  let digits := (body.take 8).takeWhile decimal
  let size := digits.foldl (fun acc d => acc * 10 + (d - 48)) 0
  let rest := body.drop (digits.length + (ascii ",\"kind\":\"").length)
  let kind := (rest.take 13).takeWhile (fun n => n != 34)
  let digest := (raw.toList.drop (raw.size - 66)).take 64
  ⟨String.ofList (kind.map Char.ofNat), 1, size, String.ofList (digest.map Char.ofNat)⟩

def canonical (role : String) (raw : Array Nat) (r : ContentRef) : Prop :=
  allowed role r ∧ raw.toList = encode r

instance (role : String) (raw : Array Nat) (r : ContentRef) : Decidable (canonical role raw r) := by
  unfold canonical
  infer_instance

def decode (role : String) (raw : Array Nat) : Option ContentRef :=
  if raw.size ≤ maxWidth then
    let r := propose raw
    if canonical role raw r then some r else none
  else none

theorem decodeSound (role : String) (raw : Array Nat) (r : ContentRef)
    (h : decode role raw = some r) :
    raw.size ≤ maxWidth ∧ allowed role r ∧ raw.toList = encode r := by
  unfold decode at h
  split at h
  · rename_i small
    change (if canonical role raw (propose raw) then some (propose raw) else none) = some r at h
    split at h
    · rename_i exactBytes
      cases h
      exact ⟨small, exactBytes⟩
    · contradiction
  · contradiction

-- The extraction algorithm need only find the right candidate. No other
-- candidate can make a malformed slice pass the comparison.
theorem malformed (role : String) (raw : Array Nat)
    (h : ∀ r, ¬ canonical role raw r) : decode role raw = none := by
  cases outcome : decode role raw with
  | none => rfl
  | some r => exact False.elim (h r (decodeSound role raw r outcome).2)

structure WireLinks where
  graphRequest : Array Nat
  bundleRequest : Array Nat
  bundleGraph : Array Nat
  request : Array Nat
  graph : Array Nat
  bundle : Array Nat
  deriving FromJson

def matchesLinks (w : WireLinks) (l : Links) : Prop :=
  decode "request" w.graphRequest = some l.graphRequest ∧
  decode "request" w.bundleRequest = some l.bundleRequest ∧
  decode "graph" w.bundleGraph = some l.bundleGraph ∧
  decode "request" w.request = some l.request ∧
  decode "graph" w.graph = some l.graph ∧
  decode "bundle" w.bundle = some l.bundle

instance (w : WireLinks) (l : Links) : Decidable (matchesLinks w l) := by
  unfold matchesLinks
  infer_instance

def evaluateWire (b : Batch) (w : WireLinks) : Verdict :=
  if matchesLinks w b.observed then evaluate b else .invalid

theorem wireBinding (b : Batch) (w : WireLinks) (h : evaluateWire b w = .accepted) :
    evaluate b = .accepted ∧
    canonical "request" w.graphRequest b.expected.request ∧
    canonical "request" w.bundleRequest b.expected.request ∧
    canonical "graph" w.bundleGraph b.expected.graph ∧
    canonical "request" w.request b.expected.request ∧
    canonical "graph" w.graph b.expected.graph ∧
    canonical "bundle" w.bundle b.expected.bundle := by
  unfold evaluateWire at h
  split at h
  · rename_i ok
    obtain ⟨_, _, _, _, links, _, _⟩ := aligned b h
    rw [← links] at ok
    obtain ⟨a, c, d, e, f, g⟩ := ok
    exact ⟨h, (decodeSound _ _ _ a).2, (decodeSound _ _ _ c).2, (decodeSound _ _ _ d).2,
      (decodeSound _ _ _ e).2, (decodeSound _ _ _ f).2, (decodeSound _ _ _ g).2⟩
  · contradiction

end Admission.Reference
