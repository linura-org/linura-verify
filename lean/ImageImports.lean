import ObjectDecoder

/- J14. A separate consumer profile for image-bearing I5 descriptions.
   The image is the first import. Source uses keep their exact multiplicity. -/
namespace Admission.ImageImports
open Reference RecordBinding RecordIdentity ObjectResolution ObjectDecoder ObjectClosure

def imagePrefix := ascii "{\"format\":\"linura-verify.implementation/v1\",\"image\":"

def suffix (model : Bytes) :=
  ascii ",\"model\":\"" ++ model ++ ascii "\",\"profile\":\"F3/v1\",\"sources\":{"

def renderImage (model : Bytes) (image : ContentRef) (xs : List Field) :=
  imagePrefix ++ (encode image ++ (suffix model ++ fields true xs))

def fits (r : ContentRef) : Prop := r.kind = "artifact" ∧ r.revision = 1 ∧ 0 < r.bytes ∧
  r.bytes ≤ 1048576 ∧ validDigest r.sha256

instance (r : ContentRef) : Decidable (fits r) := by unfold fits; infer_instance

def EncodedImage (model : Bytes) (raw : Array Nat) (deps : List ContentRef) : Prop :=
  raw.size ≤ 16384 ∧ ∃ image xs, fits image ∧ ObjectDecoder.valid model .mapping xs ∧
    raw.toList = renderImage model image xs ∧ image :: xs.map Field.ref = deps

private def parse (model input : Bytes) : Option (ContentRef × List Field) := do
  let body := input.drop imagePrefix.length
  let n := spanWidth "artifact" body
  let image := Reference.propose "artifact" (body.take n).toArray
  let xs := scan .mapping 32 true ((body.drop n).drop (suffix model).length)
  return (image, xs)

private theorem recover (model : Bytes) (image : ContentRef) (xs : List Field)
    (hi : fits image) (hx : ObjectDecoder.valid model .mapping xs) :
    parse model (renderImage model image xs) = some (image, xs) := by
  have small : image.bytes < 10 ^ 8 := Nat.lt_of_le_of_lt hi.2.2.2.1 (by decide)
  have size := hi.2.2.2.2.1
  have ref : Reference.propose "artifact" (encode image).toArray = image := by
    apply extractFields _ _ _ small size hi.2.1 List.toList_toArray
    rw [hi.1]
    exact fun _ => rfl
  simp only [parse, renderImage, List.drop_left]
  rw [fixedSpan _ _ _ hi.1 small size, List.take_left, ref, List.drop_left, List.drop_left,
      readAll .mapping true [] xs 32 hx.2.1 hx.2.2.1]
  rfl

def decodeImage (model : Bytes) (raw : Array Nat) : Option (List ContentRef) :=
  if raw.size ≤ 16384 then
    match parse model raw.toList with
    | none => none
    | some (r, xs) =>
      if fits r ∧ ObjectDecoder.valid model .mapping xs ∧ raw.toList = renderImage model r xs then
        some (r :: xs.map Field.ref)
      else none
  else none

theorem imageExact (model : Bytes) (raw : Array Nat) (deps : List ContentRef) :
    decodeImage model raw = some deps ↔ EncodedImage model raw deps := by
  unfold decodeImage
  constructor
  · intro h
    split at h
    · rename_i bound
      split at h
      · contradiction
      · split at h
        · rename_i ok
          exact ⟨bound, _, _, ok.1, ok.2.1, ok.2.2, Option.some.inj h⟩
        · contradiction
    · contradiction
  · rintro ⟨bound, image, xs, hi, hx, rawEq, rfl⟩
    have parsed := recover model image xs hi hx
    rw [← rawEq] at parsed
    rw [ite_eq_left bound, parsed]
    dsimp only
    rw [ite_eq_left (And.intro hi (And.intro hx rawEq))]

-- J8 resolution is generic over references. The public v1 role table
-- excludes artifact, so this is deliberately separate from J9 admission.
theorem resolvedImage {hash : Digest} {metadata : Nat} {xs : List Binding}
    {model : Bytes} {raw : Array Nat} {deps : List ContentRef}
    (ok : decodeImage model raw = some deps) (loaded : resolves hash deps metadata xs) :
    ∃ image sources, deps = image :: sources ∧ fits image ∧
      ∃ x ∈ xs, x.ref = image ∧ matchesRef hash x := by
  obtain ⟨_, image, files, good, _, _, rfl⟩ := (imageExact ..).mp ok
  have found := List.all_eq_true.mp loaded.2.2.1 image (by simp)
  obtain ⟨x, hx, same⟩ := List.any_eq_true.mp found
  exact ⟨image, _, rfl, good, x, hx, of_decide_eq_true same,
    (of_decide_eq_true (List.all_eq_true.mp loaded.2.2.2 x hx)).2⟩

end Admission.ImageImports
