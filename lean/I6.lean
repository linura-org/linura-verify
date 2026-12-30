import I4
import F3Artifact

namespace I6
open A5 I4

/-- All input and output integers use the same zero-based ranks as I4. -/
def frame : (ts : List Nat) → List Nat → Option (Frame ts)
  | [], [] => some ()
  | t :: ts, x :: xs => do
    match checked t (low t + Int.ofNat x) with
    | .error _ => none
    | .ok v => return (v, ← frame ts xs)
  | [], _ :: _ => none
  | _ :: _, [] => none

abbrev Outcome := Except M0.Fault Nat
abbrev Run := List Nat → Option Outcome

def observe {t} (r : Result t) : Outcome :=
  match r with
  | .error fault => .error fault
  | .ok v => .ok (v.val - low t).toNat

def run (rows : Program) (i : Nat) (stack : Bool) (xs : List Nat) : Option Outcome := do
  let fs ← A5.compile [] rows
  let f ← (fs.drop i).head?
  let env ← frame f.args xs
  return observe (if stack then F3.run f.entry.target env else f.run env)

theorem transport (rows : Program) (i : Nat) (xs : List Nat) :
    run rows i true xs = run rows i false xs := by
  unfold run
  cases A5.compile [] rows with
  | none => rfl
  | some fs =>
    dsimp only [Option.bind_eq_bind, Option.bind]
    cases (fs.drop i).head? with
    | none => rfl
    | some f =>
      dsimp only
      cases frame f.args xs with
      | none => rfl
      | some env =>
        change some (observe (F3.run f.entry.target env)) = some (observe (f.entry.source env))
        rw [f.entry.agrees]

def execution (f : Run) : Execution :=
  fun xs r events => f xs = some r ∧ events = []

def upto (lo : Nat) (p : Nat → Bool) : Nat → Bool
  | 0 => p lo
  | n + 1 => p (lo + (n + 1)) && upto lo p n

theorem upto_sound (lo : Nat) (p : Nat → Bool) (n k : Nat) (h : upto lo p n = true)
    (bound : k ≤ n) : p (lo + k) = true := by
  induction n with
  | zero =>
    rw [Nat.eq_zero_of_le_zero bound]
    exact h
  | succ n ih =>
    rw [upto, Bool.and_eq_true] at h
    cases Nat.eq_or_lt_of_le bound with
    | inl eq => rw [eq]; exact h.1
    | inr lt => exact ih h.2 (Nat.le_of_lt_succ lt)

def every : Domain → (List Nat → Bool) → Bool
  | [], p => p []
  | (lo, hi) :: rest, p => upto lo (fun x => every rest (fun xs => p (x :: xs))) (hi - lo)

theorem coversDomain (d : Domain) (p : List Nat → Bool) (xs : List Nat)
    (all : every d p = true) (h : accepts d xs = true) : p xs = true := by
  induction d generalizing xs p with
  | nil =>
    cases xs with
    | nil => exact all
    | cons => cases h
  | cons b rest ih =>
    obtain ⟨lo, hi⟩ := b
    cases xs with
    | nil => cases h
    | cons x tail =>
      rw [accepts, Bool.and_eq_true] at h
      have limits : lo ≤ x ∧ x ≤ hi := of_decide_eq_true h.1
      rw [every] at all
      have found := upto_sound lo _ _ (x - lo) all (Nat.sub_le_sub_right limits.2 lo)
      rw [Nat.add_sub_of_le limits.1] at found
      exact ih (fun xs => p (x :: xs)) tail found h.2

def good (b : Band) : Option Outcome → Bool
  | some (.ok y) => inside b y
  | some (.error _) => false
  | none => false

/-- A checked witness identifies an actual outcome. A failed decoding cannot refute a contract. -/
def encode : Option Outcome → List Nat
  | some (.ok y) => [0, y]
  | some (.error .overflow) => [1]
  | some (.error .underflow) => [2]
  | none => []

abbrev Witness := Option (List Nat × List Nat)

def check (f : Run) (d : Domain) (b : Band) : Witness → Bool
  | none => every d fun xs => good b (f xs)
  | some (xs, result) =>
    accepts d xs && (f xs).isSome && !good b (f xs) && decide (encode (f xs) = result)

def Claim (f : Run) (d : Domain) (b : Band) : Witness → Prop
  | none => Guarantees (execution f) d b
  | some (xs, result) => (¬ Guarantees (execution f) d b) ∧ accepts d xs = true ∧
    (f xs).isSome = true ∧ good b (f xs) = false ∧ encode (f xs) = result

theorem sound (f : Run) (d : Domain) (b : Band) (w : Witness)
    (h : check f d b w = true) : Claim f d b w := by
  cases w with
  | none =>
    intro xs legal
    have passed := coversDomain d (fun xs => good b (f xs)) xs h legal
    change good b (f xs) = true at passed
    cases eq : f xs with
    | none => rw [eq] at passed; cases passed
    | some r =>
      refine ⟨⟨r, [], eq, rfl⟩, ?_⟩
      intro value events ran
      rw [ran.1] at passed
      cases value with
      | error => cases passed
      | ok y => exact ⟨y, passed, rfl, ran.2⟩
  | some pair =>
    obtain ⟨xs, result⟩ := pair
    rw [check, Bool.and_eq_true, Bool.and_eq_true, Bool.and_eq_true, Bool.not_eq_true'] at h
    refine ⟨?_, h.1.1.1, h.1.1.2, h.1.2, of_decide_eq_true h.2⟩
    intro promise
    obtain ⟨⟨r, ev, ran⟩, valid⟩ := promise xs h.1.1.1
    obtain ⟨y, mem, value, _⟩ := valid r ev ran
    have bad := h.1.2
    rw [ran.1, value, good, mem] at bad
    cases bad

structure Source (rows : Program) (i : Nat) (d : Domain) (b : Band) (w : Witness) : Prop where
  typed : A5.Certified rows
  checked : check (run rows i false) d b w = true
  claim : Claim (run rows i false) d b w

theorem source (rows : Program) (i : Nat) (d : Domain) (b : Band) (w : Witness)
    (typed : A5.Certified rows) (verified : check (run rows i false) d b w = true) :
    Source rows i d b w := ⟨typed, verified, sound _ _ _ _ verified⟩

structure Stack (rows image : Program) (i : Nat) (d : Domain) (b : Band) (w : Witness) : Prop where
  source : Source rows i d b w
  exactImage : F3.Certified rows image
  claim : Claim (run rows i true) d b w

theorem stack (rows image : Program) (i : Nat) (d : Domain) (b : Band) (w : Witness)
    (base : Source rows i d b w) (binding : F3.image rows = image) :
    Stack rows image i d b w := by
  refine ⟨base, F3.certify rows image base.typed binding, ?_⟩
  cases w with
  | none =>
    intro xs legal
    have valid := base.claim xs legal
    unfold execution at valid ⊢
    rw [transport]
    exact valid
  | some pair =>
    obtain ⟨xs, result⟩ := pair
    apply sound
    rw [check, transport]
    exact base.checked

end I6
