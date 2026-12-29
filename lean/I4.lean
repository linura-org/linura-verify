import A3Distance
import F1Artifact

/- Refinement goes from the offered (new) contract to the required (old)
   contract. A smaller accepted input set invalidates this direction. -/
namespace I4
open A3

/-- The key binds this particular direction and both complete revisions. -/
structure Bound (key : String) (claim : Prop) : Prop where
  proof : claim

theorem same (c : Contract) : Refines c c :=
  ⟨fun _ _ h => h, fun _ _ _ _ _ h => h⟩

theorem compatible (a b : A2.Spec) (proof : A2.Compatible a b) :
    Refines (totalContract a) (totalContract b) := by
  refine ⟨fun _ _ _ => True.intro, ?_⟩
  intro x y _ r events h
  change Yields (b x.val y.val) r events
  rw [← proof x y]
  exact h

theorem differing (a b : A2.Spec) (x y v : M0.Byte)
    (actual : v.val = a x.val y.val) (bad : v.val ≠ b x.val y.val) :
    ¬ Refines (totalContract a) (totalContract b) := by
  intro edge
  obtain ⟨w, value, sameValue, _⟩ := edge.preserves x y True.intro (.ok v) [] ⟨v, actual, rfl, rfl⟩
  exact bad ((congrArg Fin.val (Except.ok.inj sameValue)).trans value)

theorem wrapped : ¬ Refines (totalContract F1.wrapSpec) (totalContract Fixtures.credit) :=
  differing _ _ 254 2 0 rfl (by decide)

theorem saturated : ¬ Refines (totalContract Fixtures.credit) (totalContract F1.wrapSpec) :=
  differing _ _ 254 2 255 rfl (by decide)

/- Scalar ranges use unsigned ranks measured from each type's minimum.
   The consumer requires identical ordered types before forming a goal. -/
abbrev Band := Nat × Nat
abbrev Domain := List Band

def inside (b : Band) (v : Nat) : Bool := decide (b.1 ≤ v ∧ v ≤ b.2)
def covers (outer inner : Band) : Bool := decide (outer.1 ≤ inner.1 ∧ inner.2 ≤ outer.2)

def accepts : Domain → List Nat → Bool
  | [], [] => true
  | [], _ :: _ => false
  | _ :: _, [] => false
  | b :: bs, x :: xs => inside b x && accepts bs xs

def contains : Domain → Domain → Bool
  | [], [] => true
  | [], _ :: _ => false
  | _ :: _, [] => false
  | b :: bs, a :: as' => covers b a && contains bs as'

theorem includeValue {b a : Band} (h : covers b a = true) (v : Nat)
    (mem : inside a v = true) : inside b v = true := by
  unfold covers at h
  unfold inside at mem ⊢
  have bounds := of_decide_eq_true h
  have value := of_decide_eq_true mem
  exact decide_eq_true ⟨Nat.le_trans bounds.1 value.1, Nat.le_trans value.2 bounds.2⟩

theorem includeInputs {outer inner : Domain} (h : contains outer inner = true)
    (xs : List Nat) (mem : accepts inner xs = true) : accepts outer xs = true := by
  induction outer generalizing inner xs with
  | nil =>
    cases inner with
    | nil => exact mem
    | cons => cases h
  | cons b bs ih =>
    cases inner with
    | nil => cases h
    | cons a rest =>
      cases xs with
      | nil => cases mem
      | cons x tail =>
        rw [contains, Bool.and_eq_true] at h
        rw [accepts, Bool.and_eq_true] at mem ⊢
        exact ⟨includeValue h.1 x mem.1, ih h.2 tail mem.2⟩

/-- For every original input the new contract must apply, and every
    permitted return must meet the original postcondition. Both profiles
    require termination, success and no effects. -/
def Includes (offered required : Domain) (result expected : Band) : Prop :=
  ∀ xs, accepts required xs = true → accepts offered xs = true ∧
    ∀ y, inside result y = true → inside expected y = true

abbrev Execution := List Nat → Except M0.Fault Nat → List String → Prop

def Guarantees (f : Execution) (domain : Domain) (result : Band) : Prop :=
  ∀ xs, accepts domain xs = true →
    (∃ r t, f xs r t) ∧ ∀ r t, f xs r t → ∃ y, inside result y = true ∧ r = .ok y ∧ t = []

def Implies (a b : Domain) (r s : Band) : Prop :=
  Includes a b r s ∧ ∀ f, Guarantees f a r → Guarantees f b s

theorem transfer {a b : Domain} {r s : Band} (edge : Includes a b r s) :
    ∀ f, Guarantees f a r → Guarantees f b s := by
  intro f offered xs legal
  obtain ⟨allowed, outputs⟩ := edge xs legal
  obtain ⟨progress, valid⟩ := offered xs allowed
  refine ⟨progress, ?_⟩
  intro outcome events ran
  obtain ⟨y, mem, value, silent⟩ := valid outcome events ran
  exact ⟨y, outputs y mem, value, silent⟩

def sufficient (a b : Domain) (r s : Band) := contains a b && covers s r

theorem strengthen (a b : Domain) (r s : Band) (h : sufficient a b r s = true) :
    Implies a b r s := by
  rw [sufficient, Bool.and_eq_true] at h
  have edge : Includes a b r s := fun xs mem => ⟨includeInputs h.1 xs mem, includeValue h.2⟩
  exact ⟨edge, transfer edge⟩

def violates (a b : Domain) (r s : Band) (xs : List Nat) (y : Nat) :=
  (accepts b xs && inside r y) && !(accepts a xs && inside s y)

theorem refute (a b : Domain) (r s : Band) (xs : List Nat) (y : Nat)
    (h : violates a b r s xs y = true) : ¬ Implies a b r s := by
  intro edge
  rw [violates, Bool.and_eq_true, Bool.and_eq_true] at h
  have both := edge.1 xs h.1.1
  have impossible := h.2
  rw [both.1, both.2 y h.1.2] at impossible
  cases impossible

end I4
