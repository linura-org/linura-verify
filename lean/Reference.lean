import Admission

/- J3 and J4 check one embedded v1 reference at a time. The consumer supplies the
   field role and the complete byte slice, without a record terminator. -/
namespace Admission.Reference
open Lean

def maxWidth : Nat := 130

def ascii (s : String) : List Nat := s.toUTF8.data.toList.map UInt8.toNat

def decimal (n : Nat) : Bool := decide (48 ≤ n ∧ n ≤ 57)

private def hexDigit (n : Nat) : Bool :=
  decimal n || decide (97 ≤ n ∧ n ≤ 102)

private def oneOf (role : String) (names : List String) : Bool :=
  names.any fun name => decide (role = name)

def maxRecord : Nat := 1048576
def maxObject : Nat := 16777216

def limit (role : String) : Nat :=
  if oneOf role ["request", "graph", "bundle"] then maxRecord else maxObject

private def fixedKinds : List String :=
  ["request", "graph", "bundle", "model", "source", "mapping", "configuration",
   "contract", "semantics", "policy", "trust", "coverage", "statement", "checker",
   "origin", "audit"]

def validDigest (digest : List Nat) : Prop :=
  digest.length = 64 ∧ digest.all hexDigit = true

instance (digest : List Nat) : Decidable (validDigest digest) := by
  unfold validDigest
  infer_instance

def allowed (role : String) (r : ContentRef) : Prop :=
  ((role = "payload" ∧ oneOf r.kind ["proof", "witness"] = true) ∨
   (oneOf role fixedKinds = true ∧ r.kind = role)) ∧
  r.revision = 1 ∧ 0 < r.bytes ∧ r.bytes ≤ limit role ∧
  validDigest r.sha256

instance (role : String) (r : ContentRef) : Decidable (allowed role r) := by
  unfold allowed
  infer_instance

-- V1 admits at most eight decimal digits. Keep formatting inside the
-- same fixed bound as extraction, including on a rejected candidate.
def digitsOf : Nat → Nat → List Nat
  | 0, _ => []
  | fuel + 1, n =>
    (if n < 10 then [] else digitsOf fuel (n / 10)) ++ [48 + n % 10]

private def kindSeparator := 44 :: ascii "\"kind\":\""

def encode (r : ContentRef) : List Nat :=
  ascii "{\"bytes\":" ++ digitsOf 8 r.bytes ++ kindSeparator ++ ascii r.kind ++
    ascii "\",\"revision\":1,\"sha256\":\"" ++ r.sha256 ++ ascii "\"}"

def accumulate (acc d : Nat) := acc * 10 + (d - 48)

-- Only a payload has two possible kinds. The canonical comparison still
-- checks the entire name, even though extraction only needs the first byte.
def readKind (role : String) (rest : List Nat) : String :=
  if role = "payload" then
    if rest.head? = some 112 then "proof" else "witness"
  else role

def propose (role : String) (raw : Array Nat) : ContentRef :=
  let body := raw.toList.drop (ascii "{\"bytes\":").length
  let digits := (body.take 8).takeWhile decimal
  let size := digits.foldl accumulate 0
  let rest := (body.drop digits.length).drop kindSeparator.length
  let digest := (raw.toList.drop (raw.size - 66)).take 64
  ⟨readKind role rest, 1, size, digest⟩

def canonical (role : String) (raw : Array Nat) (r : ContentRef) : Prop :=
  allowed role r ∧ raw.toList = encode r

instance (role : String) (raw : Array Nat) (r : ContentRef) : Decidable (canonical role raw r) := by
  unfold canonical
  infer_instance

def decode (role : String) (raw : Array Nat) : Option ContentRef :=
  if raw.size ≤ maxWidth then
    let r := propose role raw
    if canonical role raw r then some r else none
  else none

theorem decodeSound (role : String) (raw : Array Nat) (r : ContentRef)
    (h : decode role raw = some r) :
    raw.size ≤ maxWidth ∧ allowed role r ∧ raw.toList = encode r := by
  unfold decode at h
  split at h
  · rename_i small
    change (if canonical role raw (propose role raw) then some (propose role raw) else none) = some r at h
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

-- Use structural induction for the last digit, keeping the proof within
-- the admission model's axiom policy.
private theorem appendDigit (xs : List Nat) (d acc : Nat)
    (valid : xs.all decimal = true) (last : decimal d = true) :
    (xs ++ [d]).all decimal = true ∧
    (xs ++ [d]).foldl accumulate acc = accumulate (xs.foldl accumulate acc) d := by
  induction xs generalizing acc with
  | nil =>
    change (decimal d && true) = true ∧ accumulate acc d = accumulate acc d
    rw [last]
    exact ⟨rfl, rfl⟩
  | cons x xs ih =>
    change (decimal x && xs.all decimal) = true at valid
    obtain ⟨head, tail⟩ := Bool.and_eq_true_iff.mp valid
    obtain ⟨ok, value⟩ := ih (accumulate acc x) tail
    refine ⟨?_, value⟩
    change (decimal x && (xs ++ [d]).all decimal) = true
    rw [head, ok]
    rfl

-- Establish the bound and inverse for every decimal width, including
-- internal zeroes. Fuel zero represents only the empty high part of zero.
theorem digitFacts (fuel n : Nat) (h : n < 10 ^ fuel) :
    (digitsOf fuel n).length ≤ fuel ∧ (digitsOf fuel n).all decimal = true ∧
    (digitsOf fuel n).foldl accumulate 0 = n := by
  induction fuel generalizing n with
  | zero =>
    have hn : n = 0 := Nat.eq_zero_of_le_zero (Nat.le_of_lt_succ h)
    subst n
    exact ⟨Nat.le_refl _, rfl, rfl⟩
  | succ fuel ih =>
    rw [Nat.pow_succ] at h
    have q : n / 10 < 10 ^ fuel := (Nat.div_lt_iff_lt_mul (by decide : 0 < 10)).mpr h
    let high := if n < 10 then [] else digitsOf fuel (n / 10)
    have first : high.length ≤ fuel ∧ high.all decimal = true ∧
        high.foldl accumulate 0 = n / 10 := by
      unfold high
      split
      · rename_i small
        rw [Nat.div_eq_of_lt small]
        exact ⟨Nat.zero_le _, rfl, rfl⟩
      · exact ih _ q
    have last : decimal (48 + n % 10) = true := by
      have m : n % 10 ≤ 9 := Nat.le_of_lt_succ (Nat.mod_lt n (by decide))
      exact decide_eq_true ⟨Nat.le_add_right _ _, Nat.add_le_add (Nat.le_refl 48) m⟩
    change (high ++ [48 + n % 10]).length ≤ fuel + 1 ∧
      (high ++ [48 + n % 10]).all decimal = true ∧
      (high ++ [48 + n % 10]).foldl accumulate 0 = n
    obtain ⟨valid, value⟩ := appendDigit high _ 0 first.2.1 last
    refine ⟨?_, valid, ?_⟩
    · rw [List.length_append]
      exact Nat.succ_le_succ first.1
    · rw [value, first.2.2]
      change n / 10 * 10 + (48 + n % 10 - 48) = n
      rw [Nat.add_comm 48, Nat.add_sub_cancel, Nat.mul_comm, Nat.add_comm, Nat.mod_add_div]

private theorem scanDigits (digits tail : List Nat) (fuel : Nat)
    (fits : digits.length ≤ fuel) (ok : digits.all decimal = true) :
    (((digits ++ 44 :: tail).take fuel).takeWhile decimal) = digits := by
  induction digits generalizing fuel with
  | nil => cases fuel <;> rfl
  | cons d ds ih =>
    cases fuel with
    | zero => exact False.elim (Nat.not_succ_le_zero _ fits)
    | succ fuel =>
      change (decimal d && ds.all decimal) = true at ok
      have both := Bool.and_eq_true_iff.mp ok
      change (d :: ((ds ++ 44 :: tail).take fuel)).takeWhile decimal = d :: ds
      rw [List.takeWhile_cons, ite_eq_left both.1, ih fuel (Nat.le_of_succ_le_succ fits) both.2]

-- Discharge the finite role table once, independently of the length and
-- digest in any particular reference.
private theorem fixedFacts (role : String) (h : oneOf role fixedKinds = true) :
    (ascii role).length ≤ 13 ∧ role ≠ "payload" := by
  have table : fixedKinds.all (fun s => decide ((ascii s).length ≤ 13 ∧ s ≠ "payload")) = true := by
    decide
  generalize fixedKinds = names at h table
  induction names with
  | nil => contradiction
  | cons name names ih =>
    change (decide (role = name) || oneOf role names) = true at h
    rw [List.all_cons] at table
    have both := Bool.and_eq_true_iff.mp table
    cases eq : decide (role = name) with
    | true =>
      rw [of_decide_eq_true eq]
      exact of_decide_eq_true both.1
    | false =>
      rw [eq] at h
      exact ih h both.2

private theorem kindFacts (role : String) (r : ContentRef) (ok : allowed role r) :
    (ascii r.kind).length ≤ 13 ∧
    ∀ tail, readKind role (ascii r.kind ++ tail) = r.kind := by
  rcases ok.1 with ⟨rfl, payload⟩ | ⟨fixed, eq⟩
  · change (decide (r.kind = "proof") || (decide (r.kind = "witness") || false)) = true at payload
    cases hp : decide (r.kind = "proof") with
    | true =>
      rw [of_decide_eq_true hp]
      exact ⟨by decide, fun _ => rfl⟩
    | false =>
      rw [hp, Bool.false_or, Bool.or_false] at payload
      rw [of_decide_eq_true payload]
      exact ⟨by decide, fun _ => rfl⟩
  · obtain ⟨bound, other⟩ := fixedFacts role fixed
    rw [eq]
    exact ⟨bound, fun _ => ite_eq_right other⟩

private theorem sizeBound (role : String) (r : ContentRef) (ok : allowed role r) :
    r.bytes < 10 ^ 8 := by
  apply Nat.lt_of_le_of_lt ok.2.2.2.1
  unfold limit
  split <;> decide

theorem encodedWidth (role : String) (r : ContentRef) (ok : allowed role r) :
    (encode r).length ≤ maxWidth := by
  have size := (digitFacts 8 r.bytes (sizeBound role r ok)).1
  have kind := (kindFacts role r ok).1
  have digest := ok.2.2.2.2.1
  simp only [encode, List.length_append, digest]
  exact Nat.add_le_add (Nat.add_le_add (Nat.add_le_add (Nat.add_le_add
    (Nat.add_le_add (Nat.add_le_add (Nat.le_refl _) size) (Nat.le_refl _)) kind)
    (Nat.le_refl _)) (Nat.le_refl _)) (Nat.le_refl _)

-- J13 reads a fixed-role reference followed by more object bytes.
-- Extract a candidate width only. The full J4 decoder must still check it.
def spanWidth (role : String) (input : List Nat) : Nat :=
  let start := (ascii "{\"bytes\":").length
  let digits := ((input.drop start).take 8).takeWhile decimal
  start + digits.length + kindSeparator.length + (ascii role).length +
    (ascii "\",\"revision\":1,\"sha256\":\"").length + 64 + (ascii "\"}").length

theorem fixedSpan (role : String) (r : ContentRef) (rest : List Nat)
    (kind : r.kind = role) (small : r.bytes < 10 ^ 8) (size : r.sha256.length = 64) :
    spanWidth role (encode r ++ rest) = (encode r).length := by
  obtain ⟨fits, digits, _⟩ := digitFacts 8 r.bytes small
  simp only [spanWidth, encode, List.length_append, size, kind, List.append_assoc, List.drop_left]
  simp only [kindSeparator, List.cons_append]
  rw [scanDigits _ _ _ fits digits]
  simp only [Nat.add_assoc]

theorem spanWidthExact (role : String) (r : ContentRef) (rest : List Nat)
    (fixed : role ≠ "payload") (ok : allowed role r) :
    spanWidth role (encode r ++ rest) = (encode r).length := by
  apply fixedSpan _ _ _ _ (sizeBound role r ok) ok.2.2.2.2.1
  rcases ok.1 with h | h
  · exact (fixed h.1).elim
  · exact h.2

private theorem digestEnd (front digest : List Nat) (len : digest.length = 64) :
    let bytes := front ++ digest ++ ascii "\"}"
    (bytes.drop (bytes.length - 66)).take 64 = digest := by
  dsimp only
  rw [List.append_assoc, List.length_append, List.length_append, len]
  change ((front ++ (digest ++ ascii "\"}")).drop (front.length + 66 - 66)).take 64 = digest
  rw [Nat.add_sub_cancel, List.drop_left, ← len, List.take_left]

-- Extraction alone never validates a role or authorizes a reference.
theorem extractFields (role : String) (raw : Array Nat) (r : ContentRef)
    (small : r.bytes < 10 ^ 8) (len : r.sha256.length = 64) (rev : r.revision = 1)
    (bytes : raw.toList = encode r)
    (kind : ∀ tail, readKind role (ascii r.kind ++ tail) = r.kind) : propose role raw = r := by
  obtain ⟨fits, digits, value⟩ := digitFacts 8 r.bytes small
  have digest : (raw.toList.drop (raw.size - 66)).take 64 = r.sha256 := by
    rw [← Array.length_toList, bytes]
    exact digestEnd _ _ len
  have scan : (((raw.toList.drop (ascii "{\"bytes\":").length).take 8).takeWhile decimal)
      = digitsOf 8 r.bytes := by
    rw [bytes]
    simp only [encode, List.append_assoc, List.drop_left]
    exact scanDigits _ _ _ fits digits
  unfold propose
  dsimp only
  rw [digest, scan, value, bytes]
  simp only [encode, List.append_assoc, List.drop_left]
  rw [kind, ← rev]

private theorem extractCanonical (role : String) (raw : Array Nat) (r : ContentRef)
    (h : canonical role raw r) : propose role raw = r := by
  exact extractFields role raw r (sizeBound role r h.1) h.1.2.2.2.2.1 h.1.2.1 h.2 (kindFacts role r h.1).2

theorem decodeComplete (role : String) (raw : Array Nat) (r : ContentRef)
    (h : canonical role raw r) : decode role raw = some r := by
  have small : raw.size ≤ maxWidth := by
    rw [← Array.length_toList, h.2]
    exact encodedWidth role r h.1
  unfold decode
  rw [ite_eq_left small]
  change (if canonical role raw (propose role raw) then some (propose role raw) else none) = some r
  rw [extractCanonical role raw r h, ite_eq_left h]

theorem decodeExact (role : String) (raw : Array Nat) (r : ContentRef) :
    decode role raw = some r ↔ canonical role raw r :=
  ⟨fun h => (decodeSound role raw r h).2, decodeComplete role raw r⟩

theorem uniqueReference (role : String) (raw : Array Nat) (a b : ContentRef)
    (ha : canonical role raw a) (hb : canonical role raw b) : a = b :=
  Option.some.inj ((decodeComplete role raw a ha).symm.trans (decodeComplete role raw b hb))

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

def canonicalLinks (w : WireLinks) (records : Records) : Prop :=
    canonical "request" w.graphRequest records.request ∧
    canonical "request" w.bundleRequest records.request ∧
    canonical "graph" w.bundleGraph records.graph ∧
    canonical "request" w.request records.request ∧
    canonical "graph" w.graph records.graph ∧
    canonical "bundle" w.bundle records.bundle

theorem wireBinding (b : Batch) (w : WireLinks) (h : evaluateWire b w = .accepted) :
    evaluate b = .accepted ∧ canonicalLinks w b.expected := by
  unfold evaluateWire at h
  split at h
  · rename_i ok
    obtain ⟨_, _, _, _, links, _, _⟩ := aligned b h
    rw [← links] at ok
    obtain ⟨a, c, d, e, f, g⟩ := ok
    exact ⟨h, (decodeSound _ _ _ a).2, (decodeSound _ _ _ c).2, (decodeSound _ _ _ d).2,
      (decodeSound _ _ _ e).2, (decodeSound _ _ _ f).2, (decodeSound _ _ _ g).2⟩
  · contradiction

theorem wireExact (b : Batch) (w : WireLinks) :
    evaluateWire b w = .accepted ↔ evaluate b = .accepted ∧ canonicalLinks w b.expected := by
  refine ⟨wireBinding b w, ?_⟩
  rintro ⟨accepted, a, c, d, e, f, g⟩
  obtain ⟨_, _, _, _, links, _, _⟩ := aligned b accepted
  have ok : matchesLinks w b.observed := by
    rw [← links]
    exact ⟨decodeComplete _ _ _ a, decodeComplete _ _ _ c, decodeComplete _ _ _ d,
      decodeComplete _ _ _ e, decodeComplete _ _ _ f, decodeComplete _ _ _ g⟩
  unfold evaluateWire
  rw [ite_eq_left ok, accepted]

end Admission.Reference
