/- A read-only view over any initialized element type. A span indexes
   the current view, never spare capacity outside it. -/
namespace SliceBounds

structure Slice (α : Type) where
  size : Nat
  get : Fin size → α

structure Span (size : Nat) where
  start : Nat
  count : Nat
  fits : start + count ≤ size

variable {α : Type} {size : Nat}

def Slice.read (s : Slice α) (i : Nat) : Option α :=
  if h : i < s.size then some (s.get ⟨i, h⟩) else none

theorem readInside (s : Slice α) (i : Nat) (h : i < s.size) :
    s.read i = some (s.get ⟨i, h⟩) := by
  rw [Slice.read, dite_eq_left h]

theorem readOutside (s : Slice α) (i : Nat) (h : s.size ≤ i) :
    s.read i = none := by
  rw [Slice.read, dite_eq_right (Nat.not_lt_of_le h)]

theorem fitsRemaining {start count : Nat} (h : start ≤ size) :
    count ≤ size - start ↔ start + count ≤ size := by
  rw [Nat.le_sub_iff_add_le h, Nat.add_comm]

def Span.index (r : Span size) (i : Fin r.count) : Fin size :=
  ⟨r.start + i.val, Nat.lt_of_lt_of_le (Nat.add_lt_add_left i.isLt _) r.fits⟩

def Slice.view (s : Slice α) (r : Span s.size) : Slice α :=
  ⟨r.count, fun i => s.get (r.index i)⟩

theorem viewRead (s : Slice α) (r : Span s.size) (i : Nat) (h : i < r.count) :
    (s.view r).read i = s.read (r.start + i) := by
  rw [readInside _ _ h, readInside s (r.start + i) (r.index ⟨i, h⟩).isLt]
  rfl

def Span.rest (r : Span size) : Span size :=
  ⟨r.start + r.count, size - (r.start + r.count), Nat.le_of_eq (Nat.add_sub_of_le r.fits)⟩

theorem partition (r : Span size) : r.start + r.count + r.rest.count = size :=
  Nat.add_sub_of_le r.fits

end SliceBounds
