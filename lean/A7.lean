import A6

namespace A7
open A5

/-- A fault is explicit. A normal tick either exits or updates. -/
inductive Tick (α : Type) where
  | fault (reason : M0.Fault)
  | stop
  | next (value : α)

structure Rule (α : Type) where
  pre : α → Bool
  invariant : α → Bool
  post : α → Bool
  rank : α → Nat

variable {α : Type}

/-- Zero remaining updates still permits a final guard evaluation. -/
def execute (tick : α → Tick α) : Nat → α → Option (Except M0.Fault α)
  | fuel, x => match tick x with
    | .fault e => some (.error e)
    | .stop => some (.ok x)
    | .next y => match fuel with
      | 0 => none
      | n+1 => execute tick n y

def obligations (r : Rule α) (tick : α → Tick α) (x : α) : Bool :=
  (!r.pre x || r.invariant x) &&
  (!r.invariant x || match tick x with
    | .fault _ => false
    | .stop => r.post x
    | .next y => r.invariant y && decide (r.rank y < r.rank x))

def Total (r : Rule α) (tick : α → Tick α) : Prop :=
  ∀ x, r.pre x = true → ∀ fuel, r.rank x ≤ fuel →
    ∃ y, execute tick fuel x = some (.ok y) ∧ r.invariant y = true ∧ r.post y = true

theorem terminate (r : Rule α) (tick : α → Tick α)
    (checked : ∀ x, obligations r tick x = true) : Total r tick := by
  intro x initial fuel
  have invariant : r.invariant x = true := by
    have h := (Bool.and_eq_true _ _).mp (checked x) |>.1
    rw [initial] at h
    exact h
  clear initial
  induction fuel generalizing x with
  | zero =>
    intro bound
    have h := (Bool.and_eq_true _ _).mp (checked x) |>.2
    rw [invariant] at h
    rw [execute]
    cases eq : tick x <;> rw [eq] at h
    · contradiction
    · exact ⟨x, rfl, invariant, h⟩
    · rename_i y
      have drop := of_decide_eq_true ((Bool.and_eq_true _ _).mp h).2
      exact False.elim (Nat.not_lt_zero _ (Nat.lt_of_lt_of_le drop bound))
  | succ n ih =>
    intro bound
    have h := (Bool.and_eq_true _ _).mp (checked x) |>.2
    rw [invariant] at h
    rw [execute]
    cases eq : tick x <;> rw [eq] at h
    · contradiction
    · exact ⟨x, rfl, invariant, h⟩
    · rename_i y
      have pair : r.invariant y = true ∧ decide (r.rank y < r.rank x) = true :=
        (Bool.and_eq_true _ _).mp h
      exact ih y pair.1 (Nat.le_of_lt_succ (Nat.lt_of_lt_of_le (of_decide_eq_true pair.2) bound))

abbrev State := Value 2

structure Loop where
  test : A6.Flow [2] 1
  body : A6.Flow [2] 2

def transition (guard : Result 1) (update : Unit → Result 2) : Tick State :=
  match guard with
  | .error fault => .fault fault
  | .ok flag => if 1 ≤ flag.val then
      match update () with
      | .error fault => .fault fault
      | .ok y => .next y
    else .stop

def env (x : State) : Frame [2] := (x, ())

def source (l : Loop) (x : State) :=
  transition (A6.eval l.test (env x)) (fun _ => A6.eval l.body (env x))

def lowered (l : Loop) (x : State) :=
  transition (F3.run ((A6.lower l.test).emit []) (env x))
    (fun _ => F3.run ((A6.lower l.body).emit []) (env x))

theorem sameStep (l : Loop) (x : State) : lowered l x = source l x := by
  unfold lowered source
  rw [F3.preserves (A6.lower l.test), A6.preserves]
  unfold transition
  cases A6.eval l.test (env x) with
  | error => rfl
  | ok flag =>
    by_cases h : 1 ≤ flag.val
    · simp only [h, ↓reduceIte, F3.preserves (A6.lower l.body), A6.preserves]
    · simp only [h, ↓reduceIte]

theorem sameRun (l : Loop) (fuel : Nat) (x : State) :
    execute (lowered l) fuel x = execute (source l) fuel x := by
  induction fuel generalizing x with
  | zero => rw [execute, execute, sameStep]
  | succ n ih =>
    rw [execute, execute, sameStep]
    cases source l x with
    | next y => exact ih y
    | _ => rfl

end A7

namespace A7
open A5

def testAt (l : Loop) (r : Rule State) (i : Nat) : Bool :=
  match checked 2 i with
  | .error _ => false
  | .ok x => obligations r (source l) x

def scan (p : Nat → Bool) : Nat → Bool
  | 0 => true
  | n+1 => p n && scan p n

theorem includes (p : Nat → Bool) (n i : Nat) (h : scan p n = true) (lt : i < n) :
    p i = true := by
  induction n with
  | zero => exact False.elim (Nat.not_lt_zero i lt)
  | succ n ih =>
    rw [scan, Bool.and_eq_true] at h
    cases Nat.eq_or_lt_of_le (Nat.le_of_lt_succ lt) with
    | inl eq => rw [eq]; exact h.1
    | inr less => exact ih h.2 less

def verify (l : Loop) (r : Rule State) := scan (testAt l r) 256

theorem covered (l : Loop) (r : Rule State) (h : verify l r = true) (x : State) :
    obligations r (source l) x = true := by
  obtain ⟨v, lo, hi⟩ := x
  change 0 ≤ v at lo
  change v ≤ 255 at hi
  have inside : v.toNat < 256 := Int.toNat_lt lo |>.mpr (Int.lt_add_one_iff.mpr hi)
  have atV := includes _ _ _ h inside
  rw [testAt, Int.toNat_of_nonneg lo, checked, dite_eq_left (show low 2 ≤ v from lo), dite_eq_left (show v ≤ high 2 from hi)] at atV
  exact atV

structure Certificate (l : Loop) (r : Rule State) : Prop where
  terminates : Total r (source l)
  preserves : ∀ fuel x, execute (lowered l) fuel x = execute (source l) fuel x

theorem certify (l : Loop) (r : Rule State) (h : verify l r = true) : Certificate l r :=
  ⟨terminate r _ (covered l r h), sameRun l⟩

end A7
