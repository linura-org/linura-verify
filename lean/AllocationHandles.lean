import Lean

namespace AllocationHandles

inductive Action where
  | alloc | share | finish | borrow | write | close | grow | drop
  deriving Lean.FromJson

structure Event where
  op : Action
  generation : Nat
  arg : Nat
  deriving Lean.FromJson

structure State where
  generation : Nat := 0
  issued : Nat := 0
  readers : List Nat := []
  writer : Option Nat := none
  closed : Bool := false

def idle (s : State) : Prop := s.readers = [] ∧ s.writer = none
instance (s : State) : Decidable (idle s) := by unfold idle; infer_instance

def step (s : State) (e : Event) : Option State :=
  if s.closed = false ∧ e.generation = s.generation then
    match e.op with
    | .alloc =>
      if s.generation = 0 ∧ 0 < e.arg ∧ e.arg < 2 ^ 64 then
        some {s with generation := 1} else none
    | .grow =>
      if 0 < s.generation ∧ idle s ∧ 0 < e.arg ∧ e.arg < 2 ^ 64 then
        some {s with generation := s.generation + 1} else none
    | .drop =>
      if 0 < s.generation ∧ idle s ∧ e.arg = 0 then some {s with closed := true} else none
    | .share =>
      if 0 < s.generation ∧ s.writer = none ∧ e.arg = s.issued + 1 then
        some {s with issued := e.arg, readers := e.arg :: s.readers} else none
    | .finish =>
      if s.readers.contains e.arg ∧ e.arg ≤ s.issued ∧ s.writer = none then
        some {s with readers := s.readers.filter (· != e.arg)} else none
    | .borrow =>
      if 0 < s.generation ∧ idle s ∧ e.arg = s.issued + 1 then
        some {s with issued := e.arg, writer := some e.arg} else none
    | .write =>
      if s.writer = some e.arg ∧ s.readers = [] then some s else none
    | .close =>
      if s.writer = some e.arg ∧ e.arg ≤ s.issued ∧ s.readers = [] then
        some {s with writer := none} else none
  else none

def run (s : State) : List Event → Option State
  | [] => some s
  | e :: es => (step s e).bind (fun t => run t es)

/-- Once issued and inactive, an alias serial cannot be recycled, including
    through allocation growth with the same physical address. -/
def Retired (s : State) (id : Nat) : Prop :=
  id ≤ s.issued ∧ id ∉ s.readers ∧ s.writer ≠ some id

local instance : LawfulBEq Nat where
  eq_of_beq := Nat.eq_of_beq_eq_true
  rfl := Nat.beq_refl _

variable {s t u : State} {e : Event} {id : Nat}

theorem monotone (h : step s e = some t) : s.generation ≤ t.generation := by
  rcases e with ⟨op,g,a⟩
  cases op <;> simp only [step] at h <;> split at h <;> try contradiction
  all_goals
    split at h <;> try contradiction
    simp only [Option.some.injEq] at h
    subst t
    first
    | exact Nat.le_refl _
    | exact Nat.le_succ _
    | rename_i info; exact Nat.le_trans (Nat.le_of_eq info.1) (Nat.zero_le _)

theorem staysRetired (h : step s e = some t) (old : Retired s id) : Retired t id := by
  obtain ⟨bound, reader, writer⟩ := old
  have next := Nat.lt_succ_of_le bound
  rcases e with ⟨op,g,a⟩
  cases op <;> simp only [step] at h <;> split at h <;> try contradiction
  all_goals
    split at h <;> try contradiction
    simp only [Option.some.injEq] at h
    subst t
    simp [Retired, reader, writer, bound]
    <;> simp_all [Nat.ne_of_lt next, Nat.ne_of_gt next, Nat.le_of_lt next]

theorem retires (released : step s ⟨.finish, g, id⟩ = some t ∨
    step s ⟨.close, g, id⟩ = some t) : Retired t id := by
  rcases released with h | h <;> simp only [step] at h <;> split at h <;> try contradiction
  all_goals
    split at h <;> try contradiction
    simp only [Option.some.injEq] at h
    subst t
    simp_all [Retired]

theorem runMonotone {es : List Event} : ∀ {v : State}, run v es = some u → v.generation ≤ u.generation := by
  induction es with
  | nil => intro v h; simp only [run, Option.some.injEq] at h; subst v; exact Nat.le_refl _
  | cons hd tl ih =>
    intro v h
    cases he : step v hd with
    | none => simp [run, he] at h
    | some w =>
      simp only [run, he, Option.bind_some] at h
      exact Nat.le_trans (monotone he) (ih h)

theorem permanent {es : List Event} (old : Retired s id) (h : run s es = some t) :
    Retired t id := by
  induction es generalizing s with
  | nil => simp [run] at h; subst t; exact old
  | cons event rest ih =>
    cases he : step s event with
    | none => simp [run, he] at h
    | some v =>
      simp only [run, he, Option.bind_some] at h
      exact ih (staysRetired he old) h

theorem cannotUse (old : Retired s id) (g : Nat) :
    step s ⟨.finish, g, id⟩ = none ∧ step s ⟨.write, g, id⟩ = none ∧
    step s ⟨.close, g, id⟩ = none := by
  simp [step, old.2.1, old.2.2]

theorem distinct {es : List Event} {v : State}
    (first : step s ⟨.finish, g, id⟩ = some t)
    (between : run t es = some u) (second : step u ⟨.finish, g', other⟩ = some v) :
    id ≠ other := by
  intro same
  subst other
  rw [(cannotUse (permanent (retires (Or.inl first)) between) g').1] at second
  contradiction

theorem exclusive (h : step s ⟨.write, g, id⟩ = some t) :
    s.generation = g ∧ s.writer = some id ∧ s.readers = [] ∧ t = s := by
  simp only [step] at h
  split at h <;> try contradiction
  split at h <;> simp_all

theorem stale (growth : step s ⟨.grow, g, n⟩ = some t)
    {es : List Event} (later : run t es = some u) (original : e.generation ≤ g) :
    step u e = none := by
  have last := runMonotone later
  simp only [step] at growth
  split at growth <;> try contradiction
  split at growth <;> try contradiction
  simp only [Option.some.injEq] at growth
  subst t
  rename_i current _
  have ne : e.generation ≠ u.generation :=
    Nat.ne_of_lt (Nat.lt_of_le_of_lt (current.2 ▸ original) (Nat.lt_of_succ_le last))
  simp [step, ne]

end AllocationHandles

open Lean AllocationHandles
run_cmd do
  for root in [``step, ``run, ``monotone, ``retires, ``permanent, ``cannotUse, ``distinct,
      ``exclusive, ``stale] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readFile "handles.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List (List Event))))
  IO.println (toJson (trials.map fun es => (run {} es).isSome)).compress
