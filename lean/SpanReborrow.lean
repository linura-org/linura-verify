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

theorem childExact (path : s.path = parent :: tail) (ok : enter s a b = some t) :
    ∃ (r : Span n) (c : Span r.count),
      resolve s.owner parent = some r ∧ c.start = a ∧ c.count = b ∧
      resolve t.owner (key s) = some (translate r c) ∧
      ∀ i, read t.owner (key s) i =
        if i < b then read s.owner parent (a+i) else none := by
  cases h : resolve s.owner parent with
  | none =>
    rw [enter, window, path] at ok
    simp only [h] at ok
    cases ok
  | some r =>
    have w : window s = some r := by rw [window, path]; exact h
    by_cases fit : a+b ≤ r.count
    · have eq := entered w ⟨a,b,fit⟩
      cases ok.symm.trans eq.1
      exact ⟨r, ⟨a,b,fit⟩, rfl, rfl, rfl, eq.2.2, parentRead parent path h ⟨a,b,fit⟩⟩
    · rw [denied w (Nat.lt_of_not_ge fit)] at ok
      cases ok

inductive Ordered : List Loan → Prop
  | empty : Ordered []
  | next {h tail} : (∀ k ∈ tail, k.serial < h.serial) → Ordered tail → Ordered (h :: tail)

def Valid (s : Scope α n) :=
  Ordered s.path ∧ ∀ k ∈ s.path, ∃ r, resolve s.owner k = some r

theorem start (owner : Owner α n) : Valid ⟨owner, []⟩ :=
  ⟨.empty, fun _ mem => nomatch mem⟩

theorem validPush (good : Valid s) (h : window s = some p) (c : Span p.count) :
    Valid (push s (translate p c)) := by
  constructor
  · refine .next ?_ good.1
    intro k mem
    obtain ⟨r, live⟩ := good.2 k mem
    exact (returned _ _ _ live).2.1
  · intro k mem
    cases mem with
    | head => exact ⟨_, (entered h c).2.2⟩
    | tail _ rest =>
      obtain ⟨r, live⟩ := good.2 k rest
      exact ⟨r, keepsShared _ _ _ _ live⟩

theorem validEnter (good : Valid s) (ok : enter s a b = some t) :
    Valid t ∧ Step s.owner t.owner := by
  unfold enter at ok
  cases h : window s with
  | none => rw [h] at ok; cases ok
  | some p =>
    rw [h] at ok
    by_cases fit : a+b ≤ p.count
    · have eq := entered h ⟨a,b,fit⟩
      rw [← h, ← enter] at ok
      cases ok.symm.trans eq.1
      exact ⟨validPush good h _, eq.2.1⟩
    · simp only [fit, ↓reduceDIte] at ok
      cases ok

theorem locked (good : Valid s) (member : k ∈ s.path) (i : Nat) (v : α) :
    update s.owner i v = none ∧ close s.owner = none := by
  obtain ⟨r, live⟩ := good.2 k member
  exact blocked _ _ _ live i v

theorem early (good : Valid s) (path : s.path = top :: tail) (parent : k ∈ tail) :
    finish s k = none := by
  have order := good.1
  rw [path] at order
  cases order with
  | next newer _ =>
    have diff : k ≠ top := fun eq => Nat.ne_of_lt (newer k parent) (congrArg Loan.serial eq)
    rw [finish, path]
    exact ite_eq_right diff

theorem validFinish (good : Valid s) (ok : finish s k = some t) :
    Valid t ∧ Step s.owner t.owner ∧ expired t.owner k ∧
    ∀ j ∈ t.path, ∀ i, read t.owner j i = read s.owner j i := by
  unfold finish at ok
  cases path : s.path with
  | nil => rw [path] at ok; cases ok
  | cons top tail =>
    rw [path] at ok
    by_cases eq : k = top
    · subst top
      have order := good.1
      rw [path] at order
      obtain ⟨r, live⟩ := good.2 k (by rw [path]; exact .head _)
      obtain ⟨ended, gone⟩ := returned _ _ _ live
      simp only [ended, Option.map_some] at ok
      cases ok
      cases order with
      | next newer older =>
        have kept (j : Loan) (mem : j ∈ tail) : ∃ q, resolve s.owner j = some q :=
          good.2 j (by rw [path]; exact .tail _ mem)
        refine ⟨⟨older, ?_⟩, .finish ended, gone, ?_⟩
        · intro j mem
          obtain ⟨q, original⟩ := kept j mem
          exact ⟨q, (keepsOther _ j k.serial (Nat.ne_of_gt (newer j mem))).trans original⟩
        · intro j mem i
          obtain ⟨q, original⟩ := kept j mem
          exact (aliasStable _ _ q r i original k.serial (Nat.ne_of_gt (newer j mem))).2
    · simp only [eq, ↓reduceIte] at ok
      cases ok

theorem staysExpired (good : Valid s) (ok : finish s k = some t)
    {later : Owner α n} (run : History t.owner later) (i : Nat) :
    resolve later k = none ∧ read later k i = none ∧ release later k = none := by
  have gone := noReuse (validFinish good ok).2.2.1 run
  have stale : resolve later k = none := by
    unfold resolve
    rw [gone.2]
    split <;> rfl
  unfold SharedViews.read release
  rw [stale]
  exact ⟨rfl,rfl,rfl⟩

theorem unresolved (path : s.path = k :: tail) (missing : resolve s.owner k = none) :
    enter s a b = none ∧ finish s k = none := by
  constructor
  · rw [enter, window, path]
    simp only [missing]
  · rw [finish, path]
    simp only [release, missing]
    rfl

end SpanReborrow
