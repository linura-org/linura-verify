import FieldSequence

/- Count only live parent continuations. Every descent saves one suffix,
   even when the child or suffix is empty. The active sequence is separate. -/
namespace SequenceFrames

open FieldSequence LengthField SliceBounds

-- A positive remaining depth marks a successful header and an immediate
-- descent. A depth-zero field only advances the current sequence.
def peak (root : Nat) : List Field → Nat
  | [] => 0
  | f :: fs =>
    match f.depth with
    | 0 => peak root fs
    | d+1 => max (root - d) (peak root fs)

theorem depthBound (root : Nat) (fs : List Field) : peak root fs ≤ root := by
  induction fs with
  | nil => exact Nat.zero_le _
  | cons f fs ih =>
    rw [peak]
    cases f.depth with
    | zero => exact ih
    | succ d => exact Nat.max_le.mpr ⟨Nat.sub_le _ _, ih⟩

theorem siblings (root : Nat) (xs ys : List Field) :
    peak root (xs ++ ys) = max (peak root xs) (peak root ys) := by
  induction xs with
  | nil => exact (Nat.max_eq_right (Nat.zero_le _)).symm
  | cons f xs ih =>
    rw [List.cons_append, peak, peak, ih]
    cases f.depth with
    | zero => rfl
    | succ d => exact (Nat.max_assoc _ _ _).symm

-- Raising a child traversal under a saved parent increases its peak
-- by one, including when there are no further descents.
theorem descend (d : Nat) (fs : List Field) :
    max 1 (peak (d+1) fs) = peak d fs + 1 := by
  induction fs with
  | nil => rfl
  | cons f fs ih =>
    rw [peak, peak]
    cases f.depth with
    | zero => exact ih
    | succ k =>
      change max 1 (max (d+1-k) (peak (d+1) fs)) = max (d-k) (peak d fs) + 1
      rw [← Nat.max_assoc, Nat.max_comm 1, Nat.max_assoc, ih]
      by_cases h : k ≤ d
      · rw [Nat.succ_sub h]
        exact Nat.succ_max_succ _ _
      · have ge : d+1 ≤ k := Nat.lt_of_not_ge h
        rw [Nat.sub_eq_zero_of_le ge, Nat.sub_eq_zero_of_le (Nat.le_of_succ_le ge),
            Nat.max_eq_right (Nat.zero_le _), Nat.max_eq_right (Nat.zero_le _)]

theorem nestedPeak (d base size : Nat) (child tail : List Field) :
    peak (d+1) (⟨base, size, d+1⟩ :: (child ++ tail)) =
      max (peak d child + 1) (peak (d+1) tail) := by
  change max (d+1-d) (peak (d+1) (child ++ tail)) = _
  rw [Nat.add_sub_cancel_left, siblings, ← Nat.max_assoc, descend]

theorem failedPeak (d base size : Nat) (child : List Field) :
    peak (d+1) (⟨base, size, d+1⟩ :: child) = peak d child + 1 := by
  change max (d+1-d) (peak (d+1) child) = _
  rw [Nat.add_sub_cancel_left, descend]

-- The first index counts available continuations. A failed child
-- propagates its diagnostic directly. Only normal return resumes a suffix.
inductive Bounded : Nat → Nat → Nat → Bytes → List Field → Nat → Option Fault → Prop where
  | empty {free d base s} : s.size = 0 → Bounded free d base s [] base none
  | error {free d base s e} : 0 < s.size → Failed s e →
      Bounded free d base s [] base (some ⟨d,e⟩)
  | leaf {free base s fs pos fault} {r : Span s.size} {cap} :
      Contract s (.field r cap) →
      Bounded free 0 (base + r.rest.start) (s.view r.rest) fs pos fault →
      Bounded free 0 base s (⟨base,r.count,0⟩ :: fs) pos fault
  | innerError {free d base s fs pos err} {r : Span s.size} {cap} :
      Contract s (.field r cap) →
      Bounded free d (base + r.start) (s.view r) fs pos (some err) →
      Bounded (free+1) (d+1) base s (⟨base,r.count,d+1⟩ :: fs) pos (some err)
  | nested {free d base s children fs pos fault} {r : Span s.size} {cap} :
      Contract s (.field r cap) →
      Bounded free d (base + r.start) (s.view r) children (base + r.rest.start) none →
      Bounded (free+1) (d+1) (base + r.rest.start) (s.view r.rest) fs pos fault →
      Bounded (free+1) (d+1) base s (⟨base,r.count,d+1⟩ :: (children ++ fs)) pos fault

variable {free d base pos : Nat} {s : Bytes} {fs : List Field} {fault : Option Fault}

theorem necessary (h : Bounded free d base s fs pos fault) : peak d fs ≤ free := by
  induction h with
  | empty _ | error _ _ => exact Nat.zero_le _
  | leaf _ _ tail => exact tail
  | innerError _ _ child =>
    rw [failedPeak]
    exact Nat.succ_le_succ child
  | nested _ _ _ child tail =>
    rw [nestedPeak]
    exact Nat.max_le.mpr ⟨Nat.succ_le_succ child, tail⟩

theorem sufficient (p : Parsed d base s fs pos fault) (room : peak d fs ≤ free) :
    Bounded free d base s fs pos fault := by
  induction p generalizing free with
  | empty h => exact .empty h
  | error h e => exact .error h e
  | leaf c _ tail => exact .leaf c (tail room)
  | innerError c _ child =>
    rw [failedPeak] at room
    cases free with
    | zero => exact False.elim (Nat.not_succ_le_zero _ room)
    | succ k => exact .innerError c (child (Nat.le_of_succ_le_succ room))
  | nested c _ _ child tail =>
    rw [nestedPeak, Nat.max_le] at room
    cases free with
    | zero => exact False.elim (Nat.not_succ_le_zero _ room.1)
    | succ k => exact .nested c (child (Nat.le_of_succ_le_succ room.1)) (tail room.2)

theorem exactPeak (depth : Nat) (input : Bytes) (slots : Nat) :
    let r := FieldSequence.parse depth input
    Bounded slots depth 0 input r.fields r.cursor r.fault ↔ peak depth r.fields ≤ slots :=
  ⟨necessary, sufficient (FieldSequence.total depth input).1⟩

theorem erase (h : Bounded free d base s fs pos fault) : Parsed d base s fs pos fault := by
  induction h with
  | empty z => exact .empty z
  | error n e => exact .error n e
  | leaf c _ tail => exact .leaf c tail
  | innerError c _ child => exact .innerError c child
  | nested c _ _ child tail => exact .nested c child tail

private theorem parent {a b n p : Nat} (split : a + b + 2 = n) (inside : 2*p ≤ a) :
    2*(p+1) ≤ n := by
  rw [← split, Nat.mul_succ]
  exact Nat.add_le_add_right (Nat.le_trans inside (Nat.le_add_right _ _)) _

theorem byteBound (h : Parsed d base s fs pos fault) : 2 * peak d fs ≤ s.size := by
  induction h with
  | empty _ | error _ _ => exact Nat.zero_le _
  | leaf c _ tail => exact Nat.le_trans tail (Nat.le_of_lt (progress c).2.2)
  | innerError c _ child =>
    rw [failedPeak]
    exact parent (progress c).1 child
  | nested c _ _ child tail =>
    rw [nestedPeak]
    have left := parent (progress c).1 child
    have right := Nat.le_trans tail (Nat.le_of_lt (progress c).2.2)
    rw [← Nat.mul_max_mul_left]
    exact Nat.max_le.mpr ⟨left, right⟩

-- This is a budget check on an existing report. It does not impose a
-- stack limit on the computation of that report.
def withinBudget (slots depth : Nat) (input : Bytes) : Option Report :=
  let r := FieldSequence.parse depth input
  if peak depth r.fields ≤ slots then some r else none

theorem admits (slots depth : Nat) (input : Bytes) :
    let r := FieldSequence.parse depth input
    withinBudget slots depth input = some r ↔ Bounded slots depth 0 input r.fields r.cursor r.fault := by
  have eq := exactPeak depth input slots
  dsimp only at eq ⊢
  rw [eq, withinBudget]
  dsimp only
  split
  · rename_i h
    exact ⟨fun _ => h, fun _ => rfl⟩
  · rename_i h
    exact ⟨fun no => (nomatch no), fun p => False.elim (h p)⟩

end SequenceFrames
