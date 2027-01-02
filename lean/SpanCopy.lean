import MutableViews

/- A10. Forward, live reads through two disjoint leases. The proof
   covers every initialized element type and both spatial orders. -/
namespace SpanCopy
open SliceBounds SharedViews MutableViews

variable {α : Type} {n : Nat} (src dst : Span n) (width : src.count = dst.count)
  (owner : Owner α n)

def atDest (width : src.count = dst.count) (i : Fin src.count) : Fin n :=
  dst.index (Fin.cast width i)

-- The model reads the current owner on each step. No shadow copy of
-- the source exists. Only the destination lease permits writes.
def walk (width : src.count = dst.count) (owner : Owner α n) : Nat → Owner α n
  | 0 => owner
  | k+1 =>
    let state := walk width owner k
    if h : k < src.count then
      let i : Fin src.count := ⟨k, h⟩
      setAt state (atDest src dst width i) (state.data (src.index i))
    else state

theorem outside (p : Fin n) (away : ∀ i, p ≠ atDest src dst width i) (k : Nat) :
    (walk src dst width owner k).data p = owner.data p := by
  induction k with
  | zero => rfl
  | succ k ih =>
    rw [walk]
    dsimp only
    split
    · rename_i h
      rw [setAt]
      exact (ite_eq_right (fun eq => away ⟨k, h⟩ (Fin.ext eq))).trans ih
    · exact ih

theorem preserved (safe : Apart src dst) (i : Fin src.count) (k : Nat) :
    (walk src dst width owner k).data (src.index i) = owner.data (src.index i) :=
  outside src dst width owner _ (fun j eq =>
    distinct safe i (Fin.cast width j) (congrArg Fin.val eq)) k

theorem written (safe : Apart src dst) (i : Fin src.count) (k : Nat) (done : i.val < k) :
    (walk src dst width owner k).data (atDest src dst width i) = owner.data (src.index i) := by
  induction k with
  | zero => exact False.elim (Nat.not_lt_zero _ done)
  | succ k ih =>
    rw [walk]
    dsimp only
    split
    · rename_i h
      rw [setAt]
      by_cases last : i.val = k
      · have idx : i = ⟨k, h⟩ := Fin.ext last
        rw [idx]
        exact (ite_eq_left rfl).trans (preserved src dst width owner safe _ k)
      · have ne : (atDest src dst width i).val ≠ (atDest src dst width ⟨k, h⟩).val :=
          fun eq => last (Nat.add_left_cancel eq)
        exact (ite_eq_right ne).trans (ih (Nat.lt_of_le_of_ne (Nat.le_of_lt_succ done) last))
    · rename_i limit
      exact ih (Nat.lt_of_lt_of_le i.isLt (Nat.le_of_not_gt limit))

theorem copied (safe : Apart src dst) :
    let after := walk src dst width owner src.count
    (∀ i, after.data (atDest src dst width i) = owner.data (src.index i)) ∧
    (∀ p, (∀ i, p ≠ atDest src dst width i) → after.data p = owner.data p) :=
  ⟨fun i => written src dst width owner safe i _ i.isLt,
    fun p h => outside src dst width owner p h _⟩

end SpanCopy
