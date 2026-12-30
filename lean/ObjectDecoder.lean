import ObjectReader

/- J13. In this development profile a configuration names implementation
   mappings. An I5 source-only mapping names the files in an A5 crate. -/
namespace Admission.ObjectDecoder
open Reference RecordBinding RequestBinding RecordIdentity ObjectResolution ObjectClosure ObjectReader

inductive Format where
  | configuration
  | mapping

def role : Format → String
  | .configuration => "mapping"
  | .mapping => "source"

structure Field where
  label : Bytes
  ref : ContentRef

def header (model : Bytes) : Format → Bytes
  | .configuration => ascii "{\"format\":\"linura-verify.inputs/v1\",\"mappings\":{"
  | .mapping => ascii "{\"format\":\"linura-verify.implementation/v1\",\"image\":null,\"model\":\"" ++
      model ++ ascii "\",\"profile\":\"A5/v1\",\"sources\":{"

private def separator (first : Bool) : Bytes := if first then [34] else [44, 34]

def fields : Bool → List Field → Bytes
  | _, [] => [125, 125, 10]
  | first, x :: xs =>
    separator first ++ (x.label ++ 34 :: 58 :: (encode x.ref ++ fields false xs))

def render (model : Bytes) (k : Format) (xs : List Field) := header model k ++ fields true xs

private def lower (x : Nat) := decide (97 ≤ x ∧ x ≤ 122)
private def ident (x : Nat) := lower x || decimal x || decide (x = 95)

-- A bounded subset of the source keys used by the A4/A5 extractor.
-- Keys order the references. No key is ever opened as a path.
private def path : Bytes → Bool
  | [] => false
  | x :: xs =>
    if x = 46 then decide (xs = [114, 115])
    else if x = 47 then lower (xs.headD 0) && path xs
    else ident x && path xs

private def unquoted (x : Nat) := decide (x ≠ 34)

def validField (k : Format) (prev : Bytes) (x : Field) : Prop :=
  allowed (role k) x.ref ∧ x.label.all unquoted = true ∧
  x.label.length ≤ 128 ∧ prev < x.label ∧ lower (x.label.headD 0) = true ∧
  match k with
  | .configuration => x.label.all ident = true ∧ x.ref.bytes ≤ 16384
  | .mapping => path x.label = true ∧ x.ref.bytes ≤ 65536

instance (k : Format) (prev : Bytes) (x : Field) : Decidable (validField k prev x) := by
  cases k <;> unfold validField <;> dsimp only <;> infer_instance

def ordered (k : Format) : Bytes → List Field → Bool
  | _, [] => true
  | prev, x :: xs => decide (validField k prev x) && ordered k x.label xs

def valid (model : Bytes) (k : Format) (xs : List Field) : Prop :=
  0 < xs.length ∧ xs.length ≤ 32 ∧ ordered k [] xs = true ∧
  match k with
  | .configuration => True
  | .mapping => validDigest model ∧ (xs.map (fun x => x.ref.bytes)).sum ≤ 262144 ∧
    xs.any (fun x => decide (x.label = ascii "lib.rs")) = true

instance (model : Bytes) (k : Format) (xs : List Field) : Decidable (valid model k xs) := by
  cases k <;> unfold valid <;> dsimp only <;> infer_instance

-- Candidate extraction never consults an inventory, an edge count or an
-- expected reference. Reconstruct the complete object before using a list.
private def finish (label tail : Bytes) : Option ContentRef → Option (Field × Bytes)
  | none => none
  | some ref => some (⟨label, ref⟩, tail)

private def extract (k : Format) (label rest : Bytes) : Option (Field × Bytes) :=
  let width := spanWidth (role k) rest
  finish label (rest.drop width) (Reference.decode (role k) (rest.take width).toArray)

private def parseField (k : Format) (first : Bool) (input : Bytes) : Option (Field × Bytes) :=
  let names := input.drop (separator first).length
  let label := (names.take 128).takeWhile unquoted
  let rest := (names.drop label.length).drop 2
  extract k label rest

private def scan (k : Format) : Nat → Bool → Bytes → List Field
  | 0, _, _ => []
  | n+1, first, input =>
    if input.head? = some 125 then [] else
    match parseField k first input with
    | none => []
    | some (x, rest) => x :: scan k n false rest

private theorem readLabel (label rest : Bytes) (fuel : Nat)
    (fit : label.length ≤ fuel) (plain : label.all unquoted = true) :
    ((label ++ 34 :: rest).take fuel).takeWhile unquoted = label := by
  induction label generalizing fuel with
  | nil => cases fuel <;> rfl
  | cons x xs ih =>
    cases fuel with
    | zero => exact (Nat.not_succ_le_zero _ fit).elim
    | succ n =>
      obtain ⟨ok, more⟩ := Bool.and_eq_true_iff.mp (show (unquoted x && xs.all unquoted) = true from plain)
      change (x :: ((xs ++ 34 :: rest).take n)).takeWhile unquoted = x :: xs
      rw [List.takeWhile_cons, ite_eq_left ok, ih n (Nat.le_of_succ_le_succ fit) more]

private theorem readField (k : Format) (first : Bool) (prev : Bytes) (x : Field) (xs : List Field)
    (ok : validField k prev x) :
    parseField k first (fields first (x :: xs)) = some (x, fields false xs) := by
  have fixed : role k ≠ "payload" := by cases k <;> decide
  have validRef : Reference.decode (role k) (encode x.ref).toArray = some x.ref :=
    decodeComplete _ _ _ ⟨ok.1, List.toList_toArray⟩
  unfold parseField
  simp only [fields, List.drop_left]
  rw [readLabel _ _ _ ok.2.2.1 ok.2.1, List.drop_left]
  change extract k x.label (encode x.ref ++ fields false xs) = _
  dsimp only [extract]
  rw [spanWidthExact _ _ _ fixed ok.1, List.take_left, List.drop_left, validRef]
  rfl

private theorem readAll (k : Format) (first : Bool) (prev : Bytes) (xs : List Field) (fuel : Nat)
    (fit : xs.length ≤ fuel) (ok : ordered k prev xs = true) :
    scan k fuel first (fields first xs) = xs := by
  induction xs generalizing first prev fuel with
  | nil => cases fuel <;> rfl
  | cons x xs ih =>
    cases fuel with
    | zero => exact (Nat.not_succ_le_zero _ fit).elim
    | succ n =>
      rw [ordered] at ok
      obtain ⟨head, tail⟩ := Bool.and_eq_true_iff.mp ok
      have start : (fields first (x :: xs)).head? ≠ some 125 := by cases first <;> intro h <;> cases h
      rw [scan, ite_eq_right start, readField _ _ _ _ _ (of_decide_eq_true head)]
      exact congrArg (List.cons x) (ih false x.label n (Nat.le_of_succ_le_succ fit) tail)

def decodeAs (model : Bytes) (k : Format) (raw : Array Nat) : Option (List ContentRef) :=
  if raw.size ≤ 16384 then
    let xs := scan k 32 true (raw.toList.drop (header model k).length)
    if valid model k xs ∧ raw.toList = render model k xs then some (xs.map Field.ref) else none
  else none

def Encoded (model : Bytes) (k : Format) (raw : Array Nat) (deps : List ContentRef) : Prop :=
  raw.size ≤ 16384 ∧ ∃ xs, valid model k xs ∧ raw.toList = render model k xs ∧ xs.map Field.ref = deps

theorem decodeAsExact (model : Bytes) (k : Format) (raw : Array Nat) (deps : List ContentRef) :
    decodeAs model k raw = some deps ↔ Encoded model k raw deps := by
  unfold decodeAs
  constructor
  · intro h
    split at h
    · rename_i small
      dsimp only at h
      split at h
      · rename_i good
        exact ⟨small, _, good.1, good.2, Option.some.inj h⟩
      · contradiction
    · contradiction
  · rintro ⟨small, xs, ok, exactBytes, rfl⟩
    rw [ite_eq_left small]
    have recover : scan k 32 true (raw.toList.drop (header model k).length) = xs := by
      rw [exactBytes, render, List.drop_left]
      exact readAll k true [] xs 32 ok.2.1 ok.2.2.1
    dsimp only
    rw [recover, ite_eq_left (And.intro ok exactBytes)]

-- A missing or malformed mapping must never fall back to the opaque
-- object decoder. Unrelated roles retain their own consumer policy.
def read (model : Bytes) (other : Decoder) : Decoder := fun kind raw =>
  if kind = "configuration" then decodeAs model .configuration raw else
  if kind = "mapping" then decodeAs model .mapping raw else
  if kind = "source" then (if usableWithin maxObject raw then some [] else none) else other kind raw

def Imports (model : Bytes) (other : Decoder) (kind : String) (raw : Array Nat)
    (deps : List ContentRef) : Prop :=
  if kind = "configuration" then Encoded model .configuration raw deps else
  if kind = "mapping" then Encoded model .mapping raw deps else
  if kind = "source" then usableWithin maxObject raw ∧ [] = deps else other kind raw = some deps

theorem readExact (model : Bytes) (other : Decoder) (kind : String) (raw : Array Nat)
    (deps : List ContentRef) :
    read model other kind raw = some deps ↔ Imports model other kind raw deps := by
  unfold read Imports
  split
  · exact decodeAsExact _ _ _ _
  · split
    · exact decodeAsExact _ _ _ _
    · split
      · split
        · rename_i ok
          exact ⟨fun h => ⟨ok, Option.some.inj h⟩, fun h => congrArg some h.2⟩
        · rename_i bad
          exact ⟨fun h => (nomatch h), fun h => (bad h.1).elim⟩
      · exact Iff.rfl

variable {model : Bytes} {other : Decoder} {hash : Digest} {level : Level}
  {roots : List ContentRef} {metadata : Nat} {es : List Entry}

theorem exactImports (ok : closed hash (read model other) level roots metadata es)
    (e : Entry) (he : e ∈ es) (deps : List ContentRef) :
    Imports model other e.binding.ref.kind e.binding.raw deps ↔ deps = e.deps := by
  rw [← readExact, (decoded ok e he).1]
  exact ⟨fun h => (Option.some.inj h).symm, fun h => congrArg some h.symm⟩

theorem omission (e : Entry) (he : e ∈ es) (deps : List ContentRef)
    (actual : Imports model other e.binding.ref.kind e.binding.raw deps)
    (different : deps ≠ e.deps) : ¬ closed hash (read model other) level roots metadata es :=
  fun ok => different ((exactImports ok e he deps).mp actual)

-- Define paths from canonical bytes, independent of both the executable
-- scanner and every proposed dependency list and rank.
inductive Path (model : Bytes) (other : Decoder) (xs : List Binding) (roots : List ContentRef) :
    ContentRef → Prop where
  | root {r} : r ∈ roots → Path model other xs roots r
  | step {x deps child} : Path model other xs roots x.ref → x ∈ xs →
      Imports model other x.ref.kind x.raw deps → child ∈ deps → Path model other xs roots child

theorem pathExact (xs : List Binding) (r : ContentRef) :
    Path model other xs roots r ↔ Reached (read model other) xs roots r := by
  constructor
  · intro h
    induction h with
    | root hr => exact .root hr
    | step _ hx parsed child ih =>
      exact .step ih ⟨_, hx, rfl, _, (readExact _ _ _ _ _).mpr parsed, child⟩
  · intro h
    induction h with
    | root hr => exact .root hr
    | step _ edge ih =>
      obtain ⟨x, hx, rfl, deps, answer, child⟩ := edge
      exact .step ih hx ((readExact _ _ _ _ _).mp answer) child

theorem snapshotExact {get : Reader} {raw : Array Nat} {p : Packet} {plan : List Item}
    (loaded : acquire get raw p plan = some es)
    (ok : closed hash (read model other) level roots (recordBytes raw p) es) (r : ContentRef) :
    Path model other (es.map Entry.binding) roots r ↔
      ∃ x ∈ es.map Entry.binding, x.ref = r ∧ supplied get x ∧ matchesRef hash x := by
  rw [pathExact]
  constructor
  · exact reachableBytes loaded ok r
  · rintro ⟨x, hx, hr, _, verified⟩
    exact (closureExact ok r).mpr ⟨x, hx, hr, verified⟩

theorem checkedSnapshot {get : Reader} {b : Batch} {c : Context} {req : Request}
    {raw : Array Nat} {w : WireLinks} {p : Packet} {plan : List Item} {d : ContentRef}
    (passed : ObjectReader.check get hash (read model other) level b c req raw w p plan = some d) :
    ∃ entries, acquire get raw p plan = some entries ∧
      (∀ e ∈ entries, Imports model other e.binding.ref.kind e.binding.raw e.deps) ∧
      ∀ r, Path model other (entries.map Entry.binding) (required b c req) r ↔
        ∃ x ∈ entries.map Entry.binding, x.ref = r ∧ supplied get x ∧ matchesRef hash x := by
  obtain ⟨entries, loaded, checked⟩ := (ObjectReader.checkExact ..).mp passed
  have ok := ((ObjectClosure.checkExact ..).mp checked).2
  exact ⟨entries, loaded, fun e he => (exactImports ok e he _).mpr rfl, snapshotExact loaded ok⟩

end Admission.ObjectDecoder
