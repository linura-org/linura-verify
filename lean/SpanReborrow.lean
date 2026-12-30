import SharedViews

/- One nested path over the existing shared registry. The newest loan
   is the only one that can be returned or used to create another child. -/
namespace SpanReborrow

open SharedViews SliceBounds

deriving instance DecidableEq for Loan

variable {α : Type} {n : Nat}

def translate (parent : Span n) (child : Span parent.count) : Span n :=
  ⟨parent.start + child.start, child.count, by
    rw [Nat.add_assoc]
    exact Nat.le_trans (Nat.add_le_add_left child.fits _) parent.fits⟩

theorem contained (p : Span n) (c : Span p.count) :
    p.start ≤ (translate p c).start ∧
    (translate p c).start + (translate p c).count ≤ p.start + p.count := by
  refine ⟨Nat.le_add_right _ _, ?_⟩
  rw [translate, Nat.add_assoc]
  exact Nat.add_le_add_left c.fits _

structure Scope (α : Type) (n : Nat) where
  owner : Owner α n
  path : List Loan

def window (s : Scope α n) : Option (Span n) :=
  match s.path with
  | [] => if s.owner.alive then some ⟨0,n,Nat.le_of_eq (Nat.zero_add _)⟩ else none
  | k :: _ => resolve s.owner k

def key (s : Scope α n) : Loan := ⟨s.owner.id,s.owner.next⟩

def push (s : Scope α n) (r : Span n) : Scope α n :=
  ⟨issue s.owner r, key s :: s.path⟩

def enter (s : Scope α n) (a b : Nat) : Option (Scope α n) :=
  match window s with
  | none => none
  | some p =>
    if h : a+b ≤ p.count then some (push s (translate p ⟨a,b,h⟩)) else none

def finish (s : Scope α n) (k : Loan) : Option (Scope α n) :=
  match s.path with
  | [] => none
  | top :: tail =>
    if k = top then (release s.owner k).map (fun owner => ⟨owner, tail⟩) else none

variable {s t : Scope α n} {p : Span n} {k : Loan} {a b : Nat}

theorem alive (h : window s = some p) : s.owner.alive = true := by
  unfold window at h
  split at h
  · split at h
    · assumption
    · cases h
  · unfold resolve at h
    split at h
    · rename_i valid
      exact valid.1
    · cases h

theorem entered (h : window s = some p) (c : Span p.count) :
    enter s c.start c.count = some (push s (translate p c)) ∧
    Step s.owner (push s (translate p c)).owner ∧
    resolve (push s (translate p c)).owner (key s) = some (translate p c) := by
  obtain ⟨issued, live⟩ := acquired s.owner (translate p c) (alive h)
  refine ⟨?_, .share issued, live⟩
  rw [enter, h]
  exact dite_eq_left c.fits

theorem denied (h : window s = some p) (outside : p.count < a+b) :
    enter s a b = none := by
  rw [enter, h]
  exact dite_eq_right (Nat.not_le_of_lt outside)

theorem parentRead (parent : Loan) (path : s.path = parent :: tail)
    (live : resolve s.owner parent = some p) (c : Span p.count) (i : Nat) :
    read (push s (translate p c)).owner (key s) i =
      if i < c.count then read s.owner parent (c.start + i) else none := by
  have h : window s = some p := by rw [window, path]; exact live
  rw [exactRead _ _ _ _ (entered h c).2.2, exactRead _ _ _ _ live]
  by_cases inside : i < c.count
  · have fit := (c.index ⟨i,inside⟩).isLt
    change c.start + i < p.count at fit
    simp only [translate, inside, fit, ↓reduceIte, Nat.add_assoc]
    rfl
  · simp only [translate, inside, ↓reduceIte]

end SpanReborrow
