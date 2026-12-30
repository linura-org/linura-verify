import LengthField

namespace FixedBuffer
open SliceBounds

/-- All backing slots are initialized. Only the prefix below size is public. -/
structure Buffer (α : Type) (cap : Nat) where
  size : Nat
  fits : size ≤ cap
  slots : Fin cap → α

variable {α : Type} {cap : Nat}

def empty (cap : Nat) (spare : α) : Buffer α cap :=
  ⟨0, Nat.zero_le _, fun _ => spare⟩

def visible (b : Buffer α cap) : Slice α :=
  ⟨b.size, fun i => b.slots ⟨i.val, Nat.lt_of_lt_of_le i.isLt b.fits⟩⟩

inductive Event (cap : Nat)
  | check
  | fetch (i : Fin cap)
  | store (i : Fin cap)
  | publish

structure Read (α : Type) (cap : Nat) where
  value : Option α
  trace : List (Event cap)

def get (b : Buffer α cap) (i : Nat) : Read α cap :=
  if h : i < b.size then
    let j : Fin cap := ⟨i, Nat.lt_of_lt_of_le h b.fits⟩
    ⟨some (b.slots j), [.check, .fetch j]⟩
  else ⟨none, [.check]⟩

theorem indexed (b : Buffer α cap) (i : Nat) :
    (get b i).value = (visible b).read i ∧ (get b i).trace.length ≤ 2 := by
  unfold get
  by_cases h : i < b.size
  · rw [dite_eq_left h, readInside _ _ h]
    exact ⟨rfl, Nat.le_refl _⟩
  · rw [dite_eq_right h, readOutside _ _ (Nat.le_of_not_gt h)]
    exact ⟨rfl, (by decide : 1 ≤ 2)⟩

theorem hidden (b : Buffer α cap) (i : Nat) (outside : b.size ≤ i) :
    get b i = ⟨none, [.check]⟩ := by
  rw [get, dite_eq_right (Nat.not_lt_of_le outside)]

structure Push (α : Type) (cap : Nat) where
  buffer : Buffer α cap
  rejected : Option α
  trace : List (Event cap)

def push (b : Buffer α cap) (x : α) : Push α cap :=
  if room : b.size < cap then
    let slot : Fin cap := ⟨b.size, room⟩
    let updated := fun i : Fin cap => if i.val = slot.val then x else b.slots i
    ⟨⟨b.size + 1, room, updated⟩, none, [.check, .store slot, .publish]⟩
  else ⟨b, some x, [.check]⟩

/-- Specify success independently of the write. Spare backing slots are framed too. -/
structure Appended (b : Buffer α cap) (x : α) (out : Push α cap) : Prop where
  accepted : out.rejected = none
  length : out.buffer.size = b.size + 1
  value : (get out.buffer b.size).value = some x
  prior : ∀ i, i < b.size → (get out.buffer i).value = (get b i).value
  untouched : ∀ i : Fin cap, i.val ≠ b.size → out.buffer.slots i = b.slots i

theorem appends (b : Buffer α cap) (x : α) (h : b.size < cap) :
    Appended b x (push b x) := by
  rw [push, dite_eq_left h]
  refine ⟨rfl, rfl, ?_, ?_, ?_⟩
  · unfold get
    dsimp only
    rw [dite_eq_left (Nat.lt_succ_self _), ite_eq_left rfl]
  · intro i hi
    unfold get
    dsimp only
    rw [dite_eq_left (Nat.lt_succ_of_lt hi), dite_eq_left hi, ite_eq_right (Nat.ne_of_lt hi)]
  · intro i ne
    exact ite_eq_right ne

theorem full (b : Buffer α cap) (x : α) (h : b.size = cap) :
    push b x = ⟨b, some x, [.check]⟩ := by
  rw [push, dite_eq_right (Nat.not_lt_of_le (Nat.le_of_eq h.symm))]

theorem checkedPush (b : Buffer α cap) (x : α) :
    (push b x).trace.length ≤ 3 ∧
    ((b.size < cap ∧ Appended b x (push b x)) ∨
     (b.size = cap ∧ push b x = ⟨b, some x, [.check]⟩)) := by
  cases Nat.eq_or_lt_of_le b.fits with
  | inl h => exact ⟨by rw [full b x h]; exact (by decide : 1 ≤ 3), .inr ⟨h, full b x h⟩⟩
  | inr h => exact ⟨by rw [push, dite_eq_left h]; exact Nat.le_refl _, .inl ⟨h, appends b x h⟩⟩

/-- Any number of attempts includes the work of every rejected byte. -/
def extend (b : Buffer α cap) : List α → Buffer α cap × Nat
  | [] => (b, 0)
  | x :: xs =>
    let step := push b x
    let rest := extend step.buffer xs
    (rest.1, step.trace.length + rest.2)

theorem work (b : Buffer α cap) (xs : List α) :
    (extend b xs).2 ≤ 3 * xs.length := by
  induction xs generalizing b with
  | nil => exact Nat.le_refl _
  | cons x xs ih =>
    rw [List.length_cons, Nat.mul_succ, Nat.add_comm]
    exact Nat.add_le_add (checkedPush b x).1 (ih (push b x).buffer)

theorem growth (b : Buffer α cap) (xs : List α) :
    (extend b xs).1.size = min cap (b.size + xs.length) := by
  induction xs generalizing b with
  | nil => exact (Nat.min_eq_right b.fits).symm
  | cons x xs ih =>
    change (extend (push b x).buffer xs).1.size = _
    rw [ih, List.length_cons]
    cases Nat.eq_or_lt_of_le b.fits with
    | inl h =>
      rw [full b x h]
      dsimp only
      rw [h, Nat.min_eq_left (Nat.le_add_right _ _), Nat.min_eq_left (Nat.le_add_right _ _)]
    | inr h =>
      rw [(appends b x h).length, Nat.add_assoc, Nat.add_comm 1]

theorem fullSequence (b : Buffer α cap) (xs : List α) (h : b.size = cap) :
    extend b xs = (b, xs.length) := by
  induction xs with
  | nil => rfl
  | cons x xs ih =>
    rw [extend, full b x h]
    dsimp only
    rw [ih, List.length_cons]
    exact congrArg (Prod.mk b) (Nat.add_comm 1 _)

theorem parseVisible (b : Buffer (Fin 256) cap) :
    LengthField.Contract (visible b) (LengthField.parse (visible b)).result ∧
    (LengthField.parse (visible b)).trace.length ≤ 7 :=
  LengthField.total (visible b)

end FixedBuffer
