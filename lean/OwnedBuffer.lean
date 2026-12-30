import FixedBuffer

namespace OwnedBuffer

abbrev Store (α : Type) (cap : Nat) := FixedBuffer.Buffer (Option α) cap
variable {α : Type} {cap : Nat}

/-- Newest owner first. Physical slots start with the oldest owner. -/
def slot : List α → Nat → Option α
  | [], _ => none
  | x :: xs, i => if i = xs.length then some x else slot xs i

structure Represents (b : Store α cap) (xs : List α) : Prop where
  size : b.size = xs.length
  layout : ∀ i : Fin cap, b.slots i = slot xs i.val

theorem initial (cap : Nat) : Represents (α := α) (FixedBuffer.empty cap none) [] :=
  ⟨rfl, fun _ => rfl⟩

theorem boundary (xs : List α) (i : Nat) :
    (slot xs i).isSome = decide (i < xs.length) := by
  induction xs with
  | nil => exact (decide_eq_false (Nat.not_lt_zero i)).symm
  | cons x xs ih =>
    rw [slot, List.length_cons]
    by_cases h : i = xs.length
    · rw [ite_eq_left h, h, decide_eq_true (Nat.lt_succ_self _)]
      rfl
    · rw [ite_eq_right h, ih]
      by_cases lt : i < xs.length
      · rw [decide_eq_true lt, decide_eq_true (Nat.lt_succ_of_lt lt)]
      · have ge := Nat.lt_of_le_of_ne (Nat.le_of_not_gt lt) (Ne.symm h)
        rw [decide_eq_false lt, decide_eq_false (Nat.not_lt_of_ge ge)]

theorem initialized {b : Store α cap} {xs : List α} (h : Represents b xs) (i : Fin cap) :
    (b.slots i).isSome = decide (i.val < b.size) := by
  rw [h.layout, h.size, boundary]

structure Transfer (α : Type) (cap : Nat) where
  buffer : Store α cap
  returned : Option α

def push (b : Store α cap) (x : α) : Transfer α cap :=
  let step := FixedBuffer.push b (some x)
  ⟨step.buffer, step.rejected.join⟩

theorem accepts {b : Store α cap} {xs : List α} (h : Represents b xs) (x : α)
    (room : b.size < cap) :
    (push b x).returned = none ∧ Represents (push b x).buffer (x :: xs) := by
  unfold push
  rw [FixedBuffer.push, dite_eq_left room]
  refine ⟨rfl, ⟨congrArg Nat.succ h.size, ?_⟩⟩
  intro i
  change (if i.val = b.size then some x else b.slots i) = _
  rw [h.size, h.layout, slot]

theorem rejects (b : Store α cap) (x : α) (full : b.size = cap) :
    push b x = ⟨b, some x⟩ := by
  unfold push
  rw [FixedBuffer.full _ _ full]
  rfl

def pop (b : Store α cap) : Transfer α cap :=
  if h : 0 < b.size then
    let j : Fin cap := ⟨b.size - 1, Nat.lt_of_lt_of_le (Nat.sub_lt h Nat.zero_lt_one) b.fits⟩
    let cleared := fun i : Fin cap => if i.val = j.val then none else b.slots i
    ⟨⟨j.val, Nat.le_of_lt j.isLt, cleared⟩, b.slots j⟩
  else ⟨b, none⟩

theorem popEmpty (b : Store α cap) (empty : b.size = 0) : pop b = ⟨b, none⟩ := by
  rw [pop, dite_eq_right (Nat.not_lt_of_ge (Nat.le_of_eq empty))]

theorem takes {b : Store α cap} {xs : List α} {x : α} (h : Represents b (x :: xs)) :
    (pop b).returned = some x ∧ Represents (pop b).buffer xs := by
  have pos : 0 < b.size := by rw [h.size]; exact Nat.zero_lt_succ _
  have last : b.size - 1 = xs.length := by rw [h.size]; rfl
  rw [pop, dite_eq_left pos]
  refine ⟨?_, ⟨last, ?_⟩⟩
  · dsimp only
    rw [h.layout, slot, ite_eq_left last]
  · intro i
    change (if i.val = b.size - 1 then none else b.slots i) = _
    rw [last, h.layout, slot]
    by_cases eq : i.val = xs.length
    · rw [ite_eq_left eq, eq]
      have absent := boundary xs xs.length
      rw [decide_eq_false (Nat.lt_irrefl _)] at absent
      cases v : slot xs xs.length with
      | none => rfl
      | some x => rw [v] at absent; cases absent
    · rw [ite_eq_right eq, ite_eq_right eq]

/-- At scope exit the buffer drops the remaining elements newest first. -/
def release (b : Store α cap) : Nat → List α
  | 0 => []
  | n + 1 => (pop b).returned.toList ++ release (pop b).buffer n

theorem cleanup {b : Store α cap} {xs : List α} (h : Represents b xs) :
    release b b.size = xs := by
  induction xs generalizing b with
  | nil => rw [h.size]; rfl
  | cons x xs ih =>
    obtain ⟨value, rest⟩ := takes h
    rw [h.size, List.length_cons, release, value, ← rest.size, ih rest]
    rfl

inductive Command (α : Type)
  | give (x : α)
  | take
  | stop

def issued : List (Command α) → List α
  | [] | .stop :: _ => []
  | .give x :: rest => x :: issued rest
  | .take :: rest => issued rest

/-- This client drops each returned owner before its next operation.
    A stop exits normally without constructing values in the suffix. -/
def drops (b : Store α cap) : List (Command α) → List α
  | [] | .stop :: _ => release b b.size
  | .give x :: rest => (push b x).returned.toList ++ drops (push b x).buffer rest
  | .take :: rest => (pop b).returned.toList ++ drops (pop b).buffer rest

theorem conservation {b : Store α cap} {xs : List α} (h : Represents b xs)
    (ops : List (Command α)) :
    (drops b ops).Perm (issued ops ++ xs) := by
  induction ops generalizing xs b with
  | nil => rw [drops, issued, cleanup h]; exact .refl _
  | cons op rest ih =>
    cases op with
    | stop => rw [drops, issued, cleanup h]; exact .refl _
    | give x =>
      rw [drops, issued]
      cases Nat.eq_or_lt_of_le b.fits with
      | inl full =>
        rw [rejects b x full]
        exact .cons x (ih h)
      | inr room =>
        obtain ⟨value, after⟩ := accepts h x room
        rw [value]
        exact (ih after).trans List.perm_middle
    | take =>
      rw [drops, issued]
      cases xs with
      | nil =>
        rw [popEmpty b h.size]
        exact ih h
      | cons x xs =>
        obtain ⟨value, after⟩ := takes h
        rw [value]
        exact (List.Perm.cons x (ih after)).trans List.perm_middle.symm

-- Keep the audit independent of quotient-based multiset reasoning.
private theorem distinct {xs ys : List α} (p : xs.Perm ys) : xs.Nodup → ys.Nodup := by
  induction p with
  | nil => exact id
  | cons x p ih =>
    rw [List.nodup_cons, List.nodup_cons]
    exact fun h => ⟨fun a => h.1 (p.mem_iff.mpr a), ih h.2⟩
  | swap x y xs =>
    rw [List.nodup_cons, List.nodup_cons, List.nodup_cons, List.nodup_cons,
        List.mem_cons, List.mem_cons]
    exact fun h => ⟨fun a => a.elim (fun eq => h.1 (.inl eq.symm)) h.2.1,
      fun a => h.1 (.inr a), h.2.2⟩
  | trans _ _ left right => exact fun h => right (left h)

theorem exactlyOnce {b : Store α cap} {xs : List α} (h : Represents b xs)
    (ops : List (Command α)) (fresh : (issued ops ++ xs).Nodup) :
    (drops b ops).Nodup ∧ ∀ x, x ∈ drops b ops ↔ x ∈ issued ops ++ xs :=
  ⟨distinct (conservation h ops).symm fresh, fun _ => (conservation h ops).mem_iff⟩

end OwnedBuffer
