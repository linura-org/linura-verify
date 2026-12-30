import Admission

/- S4 compares observations to independent expectations. Digests are opaque
   here. Neither a matching record nor this theorem establishes how a result
   was obtained, the validity of any proof, or a release authorization. -/
namespace ReleaseCoverage

structure Row where
  scope : String
  label : String
  input : String
  procedure : String
  result : String
  deriving DecidableEq, Lean.FromJson

structure Trial where
  scopes : List String
  labels : List String
  expected : List Row
  observed : List Row
  deriving Lean.FromJson

def key (r : Row) := (r.scope, r.label)

def keys (t : Trial) :=
  t.scopes.flatMap fun s => t.labels.map fun l => (s, l)

-- The adapter orders rows independently. Never discard an extra row,
-- truncate at the shorter input or accept just a union of names.
def align : List (String × String) → List Row → List Row → Bool
  | [], [], [] => true
  | k :: ks, x :: xs, y :: ys => decide (key x = k ∧ y = x) && align ks xs ys
  | [], [], _ :: _ => false
  | [], _ :: _, _ => false
  | _ :: _, [], _ => false
  | _ :: _, _ :: _, [] => false

def check (t : Trial) : Bool :=
  decide (t.scopes ≠ [] ∧ t.labels ≠ [] ∧ t.scopes.Nodup ∧ t.labels.Nodup) &&
    align (keys t) t.expected t.observed

theorem aligned (ks : List (String × String)) (xs ys : List Row) :
    align ks xs ys = true ↔ xs.map key = ks ∧ ys = xs := by
  induction ks generalizing xs ys with
  | nil => cases xs <;> cases ys <;> simp [align]
  | cons k ks ih =>
    cases xs with
    | nil => cases ys <;> simp [align]
    | cons x xs =>
      cases ys with
      | nil => simp [align]
      | cons y ys =>
        rw [align, Bool.and_eq_true_iff, decide_eq_true_iff, ih, List.map_cons,
          List.cons.injEq, List.cons.injEq]
        exact ⟨fun h => ⟨⟨h.1.1, h.2.1⟩, h.1.2, h.2.2⟩,
               fun h => ⟨⟨h.1.1, h.2.1⟩, h.1.2, h.2.2⟩⟩

theorem exactCoverage (t : Trial) : check t = true ↔
    (t.scopes ≠ [] ∧ t.labels ≠ [] ∧ t.scopes.Nodup ∧ t.labels.Nodup) ∧
    t.expected.map key = keys t ∧ t.observed = t.expected := by
  unfold check
  rw [Bool.and_eq_true_iff, decide_eq_true_iff, aligned]

private theorem requiredKey (scopes labels : List String) (s l : String)
    (hs : s ∈ scopes) (hl : l ∈ labels) :
    (s, l) ∈ scopes.flatMap (fun a => labels.map fun b => (a, b)) := by
  induction hs with
  | head => exact List.mem_append_left _ (Admission.mapIn (f := fun b => (s, b)) hl)
  | tail _ _ ih => exact List.mem_append_right _ ih

theorem sameScope (t : Trial) (ok : check t = true)
    (s l : String) (hs : s ∈ t.scopes) (hl : l ∈ t.labels) :
    ∃ r ∈ t.observed, r ∈ t.expected ∧ key r = (s, l) := by
  have required : (s, l) ∈ keys t := requiredKey _ _ s l hs hl
  obtain ⟨_, plan, observed⟩ := (exactCoverage t).mp ok
  rw [← plan] at required
  obtain ⟨r, hr, hk⟩ := Admission.mapOut required
  rw [observed]
  exact ⟨r, hr, hr, hk⟩

-- This includes a label present only under other scopes.
theorem withheld (t : Trial) (s l : String) (hs : s ∈ t.scopes) (hl : l ∈ t.labels)
    (gap : ∀ r ∈ t.observed, key r ≠ (s, l)) : check t = false := by
  cases h : check t with
  | false => rfl
  | true =>
    obtain ⟨r, hr, _, hk⟩ := sameScope t h s l hs hl
    exact (gap r hr hk).elim

end ReleaseCoverage
