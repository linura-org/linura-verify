import Lean

/- C1. Finite, complete call intervals over one initially empty bounded FIFO.
   The trace records one global order of invocation and response events. -/
namespace FifoHistory

inductive Action where
  | push (item : Nat) (ok : Bool)
  | pop (value : Option Nat)
  deriving DecidableEq, Lean.FromJson

structure Call where
  id : Nat
  thread : Nat
  start : Nat
  finish : Nat
  action : Action
  deriving DecidableEq, Lean.FromJson

def separate (a b : Call) : Prop :=
  a.thread ≠ b.thread ∨ a.finish < b.start ∨ b.finish < a.start

instance (a b : Call) : Decidable (separate a b) := by unfold separate; infer_instance

def valid (capacity : Nat) (calls : List Call) : Prop :=
  0 < capacity ∧ (calls.map Call.id).Nodup ∧
  (calls.flatMap (fun x => [x.start, x.finish])).Nodup ∧
  calls.all (fun x => decide (x.start < x.finish)) = true ∧ calls.Pairwise separate

instance (capacity : Nat) (calls : List Call) : Decidable (valid capacity calls) := by
  unfold valid
  infer_instance

-- No later call in the linearization may have returned before an earlier call began.
def RealTime (order : List Call) : Prop :=
  order.Pairwise (fun a b => ¬ b.finish < a.start)

instance (order : List Call) : Decidable (RealTime order) := by unfold RealTime; infer_instance

inductive Step (capacity : Nat) : List Nat → Action → List Nat → Prop where
  | push {q x} : q.length < capacity → Step capacity q (.push x true) (q ++ [x])
  | full {q x} : q.length = capacity → Step capacity q (.push x false) q
  | pop {x q} : Step capacity (x :: q) (.pop (some x)) q
  | empty : Step capacity [] (.pop none) []

inductive Run (capacity : Nat) : List Nat → List Call → List Nat → Prop where
  | nil {q} : Run capacity q [] q
  | cons {c cs q r s} : Step capacity q c.action r → Run capacity r cs s →
      Run capacity q (c :: cs) s

def Linearizable (capacity : Nat) (calls : List Call) : Prop :=
  valid capacity calls ∧ ∃ order final,
    order.Perm calls ∧ RealTime order ∧ Run capacity [] order final

def step (capacity : Nat) (q : List Nat) : Action → Option (List Nat)
  | .push x true => if q.length < capacity then some (q ++ [x]) else none
  | .push _ false => if q.length = capacity then some q else none
  | .pop value => if q.head? = value then some q.tail else none

def replay (capacity : Nat) (q : List Nat) : List Call → Option (List Nat)
  | [] => some q
  | x :: xs => (step capacity q x.action).bind fun r => replay capacity r xs

variable {capacity : Nat} {q r s : List Nat} {a : Action} {cs : List Call}

theorem stepExact : step capacity q a = some r ↔ Step capacity q a r := by
  constructor
  · intro h
    cases a with
    | push x ok =>
      cases ok <;> rw [step] at h <;> split at h
      · cases Option.some.inj h
        exact .full (by assumption)
      · contradiction
      · cases Option.some.inj h
        exact .push (by assumption)
      · contradiction
    | pop value =>
      rw [step] at h
      split at h
      · rename_i eq
        cases Option.some.inj h
        subst value
        cases q
        · exact .empty
        · exact .pop
      · contradiction
  · intro h
    cases h with
    | push lt => exact ite_eq_left lt
    | full eq => exact ite_eq_left eq
    | pop => exact ite_eq_left rfl
    | empty => exact ite_eq_left rfl

theorem replayExact : replay capacity q cs = some s ↔ Run capacity q cs s := by
  constructor
  · induction cs generalizing q with
    | nil =>
      intro h
      cases Option.some.inj h
      exact .nil
    | cons c cs ih =>
      unfold replay
      cases h : step capacity q c.action with
      | none => intro h'; contradiction
      | some r => exact fun ok => .cons (stepExact.mp h) (ih ok)
  · intro run
    induction run with
    | nil => rfl
    | cons st _ ih =>
      rw [replay, stepExact.mpr st]
      exact ih

theorem bounded (run : Run capacity q cs s) (initial : q.length ≤ capacity) :
    s.length ≤ capacity := by
  induction run with
  | nil => exact initial
  | cons st _ ih =>
    apply ih
    generalize Call.action _ = act at st
    cases st with
    | push lt => rw [List.length_append]; exact lt
    | full => exact initial
    | empty => exact initial
    | pop => exact Nat.le_of_succ_le initial

def inserted : Action → Option Nat
  | .push x true => some x
  | .push _ false => none
  | .pop _ => none

def removed : Action → Option Nat
  | .pop value => value
  | .push _ _ => none

-- FIFO conservation preserves multiplicity and order, including equal-valued tokens.
theorem fifo (run : Run capacity q cs s) :
    q ++ cs.filterMap (inserted ∘ Call.action) = cs.filterMap (removed ∘ Call.action) ++ s := by
  induction run with
  | nil => exact List.append_nil _
  | @cons c cs q r s st _ ih =>
    rw [List.filterMap_cons, List.filterMap_cons, Function.comp_apply, Function.comp_apply]
    generalize c.action = act at *
    cases st with
    | push =>
      rw [List.append_assoc] at ih
      exact ih
    | full => exact ih
    | empty => exact ih
    | pop => exact congrArg (List.cons _) ih

private theorem countPerm {xs ys : List Nat} (p : xs.Perm ys) (x : Nat) :
    xs.count x = ys.count x := by
  induction p with
  | nil => rfl
  | cons _ _ ih => rw [List.count_cons, List.count_cons, ih]
  | swap =>
    simp only [List.count_cons]
    rw [Nat.add_assoc, Nat.add_assoc]
    exact congrArg (_ + ·) (Nat.add_comm _ _)
  | trans _ _ h g => exact h.trans g

theorem noExtraRemoval (ok : Linearizable capacity cs) (x : Nat) :
    (cs.filterMap (removed ∘ Call.action)).count x ≤
    (cs.filterMap (inserted ∘ Call.action)).count x := by
  obtain ⟨_, order, final, perm, _, run⟩ := ok
  have eq := fifo run
  rw [List.nil_append] at eq
  rw [← countPerm (perm.filterMap _) x, ← countPerm (perm.filterMap (inserted ∘ Call.action)) x,
      eq, List.count_append]
  exact Nat.le_add_right _ _

-- Enumerate complete orders without assigning linearization points in advance.
private def interleave (x : Call) : List Call → List (List Call)
  | [] => [[x]]
  | y :: ys => (x :: y :: ys) :: (interleave x ys).map (List.cons y)

private def orders : List Call → List (List Call)
  | [] => [[]]
  | x :: xs => (orders xs).flatMap (interleave x)

-- Keep the enumeration proof within the development axiom allowance.
private theorem inMap {α β} (f : α → β) (xs : List α) (y : β) :
    y ∈ xs.map f ↔ ∃ x ∈ xs, f x = y := by
  induction xs with
  | nil =>
    constructor
    · intro h; cases h
    · rintro ⟨_, h, _⟩; cases h
  | cons z zs ih =>
    rw [List.map_cons, List.mem_cons, ih]
    constructor
    · rintro (rfl | ⟨x, h, rfl⟩)
      · exact ⟨z, .head _, rfl⟩
      · exact ⟨x, .tail _ h, rfl⟩
    · rintro ⟨x, h, rfl⟩
      cases h with
      | head => exact .inl rfl
      | tail _ h => exact .inr ⟨_, h, rfl⟩

private theorem inFlatMap {α β} (f : α → List β) (xs : List α) (y : β) :
    y ∈ xs.flatMap f ↔ ∃ x ∈ xs, y ∈ f x := by
  induction xs with
  | nil =>
    constructor
    · intro h; cases h
    · rintro ⟨_, h, _⟩; cases h
  | cons z zs ih =>
    rw [List.flatMap_cons, List.mem_append, ih]
    constructor
    · rintro (h | ⟨x, h, g⟩)
      · exact ⟨z, .head _, h⟩
      · exact ⟨x, .tail _ h, g⟩
    · rintro ⟨x, h, g⟩
      cases h with
      | head => exact .inl g
      | tail _ h => exact .inr ⟨_, h, g⟩

private theorem interleavePerm (x : Call) (xs ys : List Call) (h : ys ∈ interleave x xs) :
    ys.Perm (x :: xs) := by
  induction xs generalizing ys with
  | nil =>
    cases h with
    | head => exact .refl _
    | tail _ h => cases h
  | cons z zs ih =>
    rw [interleave, List.mem_cons, inMap] at h
    rcases h with rfl | ⟨us, hu, rfl⟩
    · exact .refl _
    · exact ((ih us hu).cons z).trans (.swap x z zs)

private theorem allPositions (x : Call) (before after : List Call) :
    before ++ x :: after ∈ interleave x (before ++ after) := by
  induction before with
  | nil =>
    cases after <;> exact .head _
  | cons y ys ih =>
    rw [List.cons_append, List.cons_append, interleave]
    exact .tail _ ((inMap ..).mpr ⟨_, ih, rfl⟩)

theorem ordersExact (xs ys : List Call) : ys ∈ orders xs ↔ ys.Perm xs := by
  induction xs generalizing ys with
  | nil =>
    constructor
    · intro h
      cases h with
      | head => exact .refl _
      | tail _ h => cases h
    · intro h
      cases h.eq_nil
      exact .head _
  | cons x xs ih =>
    rw [orders, inFlatMap]
    constructor
    · rintro ⟨zs, hz, hy⟩
      exact (interleavePerm _ _ _ hy).trans (((ih _).mp hz).cons x)
    · intro perm
      obtain ⟨before, after, rfl⟩ := List.append_of_mem (perm.symm.subset List.mem_cons_self)
      have reduced := (List.perm_middle.symm.trans perm).cons_inv
      exact ⟨_, (ih _).mpr reduced, allPositions x before after⟩

private def legal (cap : Nat) (order : List Call) : Bool :=
  decide (RealTime order) && (replay cap [] order).isSome

private theorem legalExact (order : List Call) :
    legal capacity order = true ↔ RealTime order ∧ ∃ final, Run capacity [] order final := by
  rw [legal, Bool.and_eq_true_iff, decide_eq_true_iff]
  constructor
  · intro h
    cases eq : replay capacity [] order with
    | none => rw [eq] at h; exact (Bool.false_ne_true h.2).elim
    | some q => exact ⟨h.1, q, replayExact.mp eq⟩
  · rintro ⟨real, final, run⟩
    exact ⟨real, by rw [replayExact.mpr run]; rfl⟩

private theorem found (p : List Call → Bool) (xs : List (List Call)) :
    (xs.find? p).isSome = true ↔ ∃ x ∈ xs, p x = true := by
  constructor
  · intro h
    cases eq : xs.find? p with
    | none => rw [eq] at h; contradiction
    | some x => exact ⟨x, List.mem_of_find?_eq_some eq, List.find?_some eq⟩
  · induction xs with
    | nil => rintro ⟨_, h, _⟩; cases h
    | cons x xs ih =>
      rw [List.find?_cons]
      split
      · intro _; rfl
      · rename_i miss
        rintro ⟨y, hy, hit⟩
        cases hy with
        | head => exact (Bool.false_ne_true (miss.symm.trans hit)).elim
        | tail _ h => exact ih ⟨y, h, hit⟩

-- The search has factorial cost. The driver enforces a separate length bound.
def search (cap : Nat) (calls : List Call) : Option (List Call) :=
  if valid cap calls then (orders calls).find? (legal cap) else none

theorem witness {order : List Call} (h : search capacity cs = some order) :
    valid capacity cs ∧ order.Perm cs ∧ RealTime order ∧
      ∃ final, Run capacity [] order final ∧ final.length ≤ capacity := by
  unfold search at h
  split at h
  · rename_i ok
    obtain ⟨real, final, run⟩ := (legalExact _).mp (List.find?_some h)
    exact ⟨ok, (ordersExact ..).mp (List.mem_of_find?_eq_some h),
      real, final, run, bounded run (Nat.zero_le _)⟩
  · contradiction

theorem searchExact : (search capacity cs).isSome = true ↔ Linearizable capacity cs := by
  unfold search
  split
  · rename_i ok
    rw [found]
    constructor
    · rintro ⟨order, h, hit⟩
      obtain ⟨real, final, run⟩ := (legalExact _).mp hit
      exact ⟨ok, order, final, (ordersExact ..).mp h, real, run⟩
    · rintro ⟨_, order, final, perm, real, run⟩
      exact ⟨order, (ordersExact ..).mpr perm, (legalExact _).mpr ⟨real, final, run⟩⟩
  · rename_i invalid
    exact ⟨fun h => by contradiction, fun h => (invalid h.1).elim⟩

theorem precedence (before : List Call) (later earlier : Call) (rest : List Call)
    (endsFirst : earlier.finish < later.start) (inRest : earlier ∈ rest) :
    ¬ RealTime (before ++ later :: rest) := by
  induction before with
  | nil => exact fun ordered => (List.pairwise_cons.mp ordered).1 earlier inRest endsFirst
  | cons _ _ ih => exact fun ordered => ih (List.pairwise_cons.mp ordered).2

inductive Result where
  | unsupported
  | invalid
  | feasible (order : List Call)
  | impossible

def limit := 6

def diagnose (cap : Nat) (calls : List Call) : Result :=
  if calls.length ≤ limit then
    match search cap calls with
    | some order => .feasible order
    | none => if valid cap calls then .impossible else .invalid
  else .unsupported

theorem feasibleOrder {order : List Call} :
    diagnose capacity cs = .feasible order ↔ cs.length ≤ limit ∧ search capacity cs = some order := by
  unfold diagnose
  split
  · rename_i fit
    cases search capacity cs with
    | none =>
      change ((if valid capacity cs then Result.impossible else .invalid) = Result.feasible order) ↔ _
      split <;> exact ⟨fun h => (nomatch h), fun h => (nomatch h.2)⟩
    | some w =>
      constructor
      · intro h; cases h; exact ⟨fit, rfl⟩
      · intro h; cases h.2; rfl
  · rename_i large
    exact ⟨fun h => (nomatch h), fun h => (large h.1).elim⟩

theorem feasibleExact :
    (∃ order, diagnose capacity cs = .feasible order) ↔ cs.length ≤ limit ∧ Linearizable capacity cs := by
  constructor
  · rintro ⟨order, h⟩
    obtain ⟨fit, eq⟩ := feasibleOrder.mp h
    exact ⟨fit, searchExact.mp (by rw [eq]; rfl)⟩
  · rintro ⟨fit, ok⟩
    have h := searchExact.mpr ok
    cases eq : search capacity cs with
    | none => rw [eq] at h; contradiction
    | some order => exact ⟨order, feasibleOrder.mpr ⟨fit, eq⟩⟩

theorem impossibleExact :
    diagnose capacity cs = .impossible ↔
      cs.length ≤ limit ∧ valid capacity cs ∧ ¬ Linearizable capacity cs := by
  rw [← searchExact]
  unfold diagnose
  split
  · rename_i fit
    cases search capacity cs with
    | none =>
      change ((if valid capacity cs then Result.impossible else .invalid) = .impossible) ↔ _
      split
      · rename_i well
        exact ⟨fun _ => ⟨fit, well, Bool.false_ne_true⟩, fun _ => rfl⟩
      · rename_i bad
        exact ⟨fun h => (nomatch h), fun h => (bad h.2.1).elim⟩
    | some _ => exact ⟨fun h => (nomatch h), fun h => (h.2.2 rfl).elim⟩
  · rename_i large
    exact ⟨fun h => (nomatch h), fun h => (large h.1).elim⟩

end FifoHistory
