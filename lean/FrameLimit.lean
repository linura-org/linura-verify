import SequenceFrames

/- D6. Locate the first header that would require another suspended
   suffix. A fault in the child cannot be observed before this check. -/
namespace FrameLimit
open FieldSequence SequenceFrames

def need (d : Nat) (f : Field) : Nat :=
  match f.depth with
  | 0 => 0
  | k+1 => d - k

def first (d slots : Nat) : List Field → Option Field
  | [] => none
  | f :: fs => if slots < need d f then some f else first d slots fs

variable {d n base pos : Nat} {s : LengthField.Bytes} {fs : List Field}
  {fault : Option Fault} {f : Field}

theorem step (d : Nat) (f : Field) (fs : List Field) :
    peak d (f :: fs) = max (need d f) (peak d fs) := by
  rw [peak, need]
  cases f.depth with
  | zero => exact (Nat.max_eq_right (Nat.zero_le _)).symm
  | succ k => rfl

theorem fits (d n : Nat) (fs : List Field) :
    first d n fs = none ↔ peak d fs ≤ n := by
  induction fs with
  | nil => exact ⟨fun _ => Nat.zero_le _, fun _ => rfl⟩
  | cons f fs ih =>
    rw [first, step, Nat.max_le]
    split
    · rename_i h
      exact ⟨fun no => (nomatch no), fun p => False.elim (Nat.not_le.mpr h p.1)⟩
    · rename_i h
      exact ⟨fun eq => ⟨Nat.le_of_not_gt h, ih.mp eq⟩, fun p => ih.mpr p.2⟩

theorem earliest (hit : first d n fs = some f) :
    ∃ before after, fs = before ++ f :: after ∧ peak d before ≤ n ∧ n < need d f := by
  induction fs with
  | nil => contradiction
  | cons g gs ih =>
    rw [first] at hit
    split at hit
    · rename_i h
      cases hit
      exact ⟨[], gs, rfl, Nat.zero_le _, h⟩
    · rename_i h
      obtain ⟨xs, ys, eq, ok, denied⟩ := ih hit
      refine ⟨g :: xs, ys, congrArg (List.cons g) eq, ?_, denied⟩
      rw [step]
      exact Nat.max_le.mpr ⟨Nat.le_of_not_gt h, ok⟩

theorem append (d n : Nat) (xs ys : List Field) :
    first d n (xs ++ ys) = (first d n xs).or (first d n ys) := by
  induction xs with
  | nil => rfl
  | cons g xs ih =>
    rw [List.cons_append, first, first, ih]
    split <;> rfl

theorem saved (d n : Nat) (xs : List Field) :
    first (d+1) (n+1) xs = first d n xs := by
  induction xs with
  | nil => rfl
  | cons g xs ih =>
    rw [first, first, ih, need, need]
    cases g.depth with
    | zero => simp
    | succ k =>
      change (if n+1 < d+1-k then _ else _) = (if n < d-k then _ else _)
      simp only [Nat.lt_sub_iff_add_lt, Nat.succ_add, Nat.succ_lt_succ_iff]

private theorem lift (eq : need d f = n+1) : need (d+1) f = (n+1)+1 := by
  unfold need at *
  cases h : f.depth with
  | zero => rw [h] at eq; contradiction
  | succ k =>
    rw [h] at eq
    change d-k = n+1 at eq
    have le : k ≤ d := by
      by_cases ok : k ≤ d
      · exact ok
      · rw [Nat.sub_eq_zero_of_le (Nat.le_of_lt (Nat.lt_of_not_ge ok))] at eq
        contradiction
    exact (Nat.succ_sub le).trans (congrArg Nat.succ eq)

-- New records in a genuine traversal cannot skip a slot count.
theorem nextSlot (p : Parsed d base s fs pos fault) (hit : first d n fs = some f) :
    need d f = n+1 := by
  induction p generalizing n with
  | empty _ | error _ _ => contradiction
  | leaf _ _ tail => exact tail (by simpa [first, need] using hit)
  | @innerError d _ _ _ _ _ _ _ _ _ child =>
    cases n with
    | zero =>
      simp [first, need] at hit
      rw [← hit]
      simp [need]
    | succ n =>
      apply lift
      apply child
      simpa [first, need, saved] using hit
  | @nested d _ _ children siblings _ _ _ _ _ _ _ child tail =>
    cases n with
    | zero =>
      simp [first, need] at hit
      rw [← hit]
      simp [need]
    | succ n =>
      have choice : (first d n children).or (first (d+1) (n+1) siblings) = some f := by
        simpa [first, need, append, saved] using hit
      cases eq : first d n children with
      | none =>
        rw [eq] at choice
        exact tail choice
      | some g =>
        rw [eq] at choice
        change some g = some f at choice
        cases choice
        exact lift (child eq)

theorem allows (d n : Nat) (input : LengthField.Bytes) :
    let r := parse d input
    first d n r.fields = none ↔ Bounded n d 0 input r.fields r.cursor r.fault :=
  (fits _ _ _).trans (exactPeak d input n).symm

theorem location (hit : first d n (parse d s).fields = some f) :
    Genuine s f ∧ need d f = n+1 ∧ n+1 ≤ peak d (parse d s).fields := by
  obtain ⟨xs, ys, eq, _, _⟩ := earliest hit
  refine ⟨original d s f ?_, nextSlot (FieldSequence.total d s).1 hit, ?_⟩
  · rw [eq]
    exact List.mem_append_right _ (List.mem_cons_self ..)
  · apply Nat.lt_of_not_ge
    intro fitsAll
    have no := (fits d n _).mpr fitsAll
    rw [hit] at no
    contradiction

/-- Closed projection of the guard, header location, level and demand in
    the Rust failure branch. Changing the guard admits one extra slot. -/
structure Projection where
  stop : Bool
  header : Bool
  parent : Bool
  childSlot : Bool

def accepts (p : Projection) : Bool := p.stop && p.header && p.parent && p.childSlot

structure Blocked where
  offset : Nat
  depth : Nat
  required : Nat

def block (p : Projection) (d n : Nat) (fs : List Field) : Option Blocked :=
  (first d (if p.stop then n else n+1) fs).map fun g =>
    ⟨if p.header then g.offset else g.offset + 2, if p.parent then g.depth else g.depth - 1,
      if p.childSlot then need d g else need d g - 1⟩

theorem projection (p : Projection) (ok : accepts p = true) (d n : Nat) (fs : List Field) :
    block p d n fs = (first d n fs).map fun g => ⟨g.offset, g.depth, need d g⟩ := by
  cases p with
  | mk stop header parent slot =>
    cases stop <;> cases header <;> cases parent <;> cases slot <;> first | rfl | contradiction

end FrameLimit
