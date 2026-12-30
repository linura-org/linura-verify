import F3Artifact

namespace D1
open A5 F3

/-- Count executed instructions or logical frame allocations. The latter
    charge one slot per local or argument and one activation per call. -/
inductive Metric where
  | work | frames

def tick : Metric → Nat
  | .work => 1
  | .frames => 0

def ceiling (m : Metric) : {ctx : List Nat} → {i j : Shape} → Instr ctx i j → Nat
  | _, _, _, .branch yes no => tick m + max (ceiling m yes) (ceiling m no)
  | _, _, _, .store body => 1 + ceiling m body
  | _, _, _, .invoke _ target => 1 + ceiling m target
  | _, _, _, .pair => 1
  | _, _, _, .seq a b => ceiling m a + ceiling m b
  | _, _, _, .push _ => tick m
  | _, _, _, .load _ => tick m
  | _, _, _, .op _ => tick m
  | _, _, _, .empty => tick m

abbrev Meter (α : Type) := Nat × Eval α

def charge {α} (n : Nat) (r : Meter α) : Meter α := (n + r.1, r.2)

/-- A fault discards the continuation, retaining charges already incurred. -/
def chain {α β} (r : Meter α) (next : α → Meter β) : Meter β :=
  match r.2 with
  | .error fault => (r.1, .error fault)
  | .ok mid => charge r.1 (next mid)

def resume {s t} (st : Stack s) (r : Eval (Stack [.scalar t])) :
    Eval (Stack (.scalar t :: s)) :=
  put st (do
    let frame ← r
    return frame.1)

def meter (m : Metric) : {ctx : List Nat} → {i j : Shape} →
    Instr ctx i j → Frame ctx → Stack i → Meter (Stack j)
  | _, _, _, .push v, _, st => (tick m, .ok (v, st))
  | _, _, _, .load i, env, st => (tick m, .ok (i.read env, st))
  | _, _, _, .op k, _, st => (tick m, put st.2.2 (applyOp k st.2.1 st.1))
  | _, _, _, .branch yes no, env, st =>
    if 1 ≤ st.1.val then charge (tick m) (meter m yes env st.2)
    else charge (tick m) (meter m no env st.2)
  | _, _, _, .store next, env, st => charge 1 (meter m next (st.1, env) st.2)
  | _, _, _, .empty, _, st => (tick m, .ok ((), st))
  | _, _, _, .pair, _, st => (1, .ok ((st.2.1, st.1), st.2.2))
  | _, _, _, .invoke _ target, _, st =>
    let r := meter m target st.1 ()
    (1 + r.1, resume st.2 r.2)
  | _, _, _, .seq a b, env, st => chain (meter m a env st) (meter m b env)

def Within {α} (r : Meter α) (v : Eval α) (bound : Nat) : Prop :=
  r.2 = v ∧ r.1 ≤ bound

theorem chainWithin {α β} {r : Meter α} {v : Eval α} {x y : Nat}
    {next : α → Meter β} {k : α → Eval β}
    (first : Within r v x) (rest : ∀ a, Within (next a) (k a) y) :
    Within (chain r next) (v >>= k) (x + y) := by
  rw [chain, first.1]
  cases v with
  | error _ => exact ⟨rfl, Nat.le_trans first.2 (Nat.le_add_right x y)⟩
  | ok a => exact ⟨(rest a).1, Nat.add_le_add first.2 (rest a).2⟩

/-- All typed stacks and frames, including executions that fail. -/
theorem sound (m : Metric) {ctx i j} (code : Instr ctx i j) :
    ∀ env st, Within (meter m code env st) (exec code env st) (ceiling m code) := by
  induction code with
  | push | load | op | empty | pair => intro env st; exact ⟨rfl, Nat.le_refl _⟩
  | branch yes no left right =>
    intro env st
    rw [meter, exec, ceiling]
    split
    · exact ⟨(left env st.2).1,
        Nat.add_le_add (Nat.le_refl _) (Nat.le_trans (left env st.2).2 (Nat.le_max_left _ _))⟩
    · exact ⟨(right env st.2).1,
        Nat.add_le_add (Nat.le_refl _) (Nat.le_trans (right env st.2).2 (Nat.le_max_right _ _))⟩
  | store body ih =>
    intro env st
    have h := ih (st.1, env) st.2
    exact ⟨h.1, Nat.add_le_add (Nat.le_refl 1) h.2⟩
  | invoke idx target ih =>
    intro env st
    have h := ih st.1 ()
    exact ⟨congrArg (resume st.2) h.1, Nat.add_le_add (Nat.le_refl 1) h.2⟩
  | seq a b first rest =>
    intro env st
    exact chainWithin (first env st) (rest env)

abbrev Limits := List (Nat × Nat)

def entryLimits (f : A5.Function) : Nat × Nat :=
  (ceiling .work f.entry.target, ceiling .frames f.entry.target)

def limits (rows : Program) : Limits :=
  match compile [] rows with
  | none => []
  | some fs => fs.map entryLimits

structure Certified (rows target : Program) (bounds : Limits) : Prop where
  lowering : F3.Certified rows target
  coverage : ∃ fs, compile [] rows = some fs ∧ fs.map exportRow = target ∧
    fs.map entryLimits = bounds ∧ ∀ f ∈ fs, ∀ m env,
      Within (meter m f.entry.target env ()) (exec f.entry.target env ()) (ceiling m f.entry.target)

theorem certify (rows target : Program) (bounds : Limits) (base : F3.Certified rows target)
    (binding : limits rows = bounds) : Certified rows target bounds := by
  obtain ⟨fs, eq, imageEq, _⟩ := base.allEntries
  refine ⟨base, fs, eq, imageEq, ?_, fun f _ m env => sound m f.entry.target env ()⟩
  unfold limits at binding
  rw [eq] at binding
  exact binding

end D1
