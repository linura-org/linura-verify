import SliceBounds

namespace SharedViews
open SliceBounds

structure Loan where
  owner : Nat
  serial : Nat

abbrev Registry (n : Nat) := List (Nat × Span n)

variable {α : Type} {n : Nat}

def lookup (k : Nat) : Registry n → Option (Span n)
  | [] => none
  | (key, r) :: tail => if key = k then some r else lookup k tail

def erase (k : Nat) : Registry n → Registry n
  | [] => []
  | (key, r) :: tail =>
    if key = k then erase k tail else (key, r) :: erase k tail

theorem erased (key k : Nat) (rs : Registry n) :
    lookup k (erase key rs) = if key = k then none else lookup k rs := by
  induction rs with
  | nil => by_cases h : key = k <;> simp only [erase, lookup, h, ↓reduceIte]
  | cons pair tail ih =>
    obtain ⟨i, r⟩ := pair
    by_cases h : i = key
    · subst i
      by_cases eq : key = k
      · subst key
        simp only [erase, ih, ↓reduceIte]
      · simp only [erase, lookup, ih, eq, ↓reduceIte]
    · by_cases eq : key = k
      · subst k
        simp only [erase, lookup, ih, h, ↓reduceIte]
      · simp only [erase, lookup, ih, h, eq, ↓reduceIte]

/-- One owner incarnation. The clock never wraps or restarts during this history. -/
structure Owner (α : Type) (n : Nat) where
  id : Nat
  data : Fin n → α
  alive : Bool
  next : Nat
  loans : Registry n
  bounded : ∀ k, next ≤ k → lookup k loans = none

def initial (id : Nat) (s : Slice α) : Owner α s.size :=
  ⟨id, s.get, true, 0, [], fun _ _ => rfl⟩

def bytes (s : Owner α n) : Slice α := ⟨n, s.data⟩

def resolve (s : Owner α n) (k : Loan) : Option (Span n) :=
  if s.alive = true ∧ k.owner = s.id then lookup k.serial s.loans else none

def read (s : Owner α n) (k : Loan) (i : Nat) : Option α := do
  let r ← resolve s k
  ((bytes s).view r).read i

theorem exactRead (s : Owner α n) (k : Loan) (r : Span n) (i : Nat)
    (live : resolve s k = some r) :
    read s k i = if i < r.count then (bytes s).read (r.start + i) else none := by
  unfold read
  rw [live]
  by_cases h : i < r.count
  · rw [ite_eq_left h]
    exact viewRead (bytes s) r i h
  · rw [ite_eq_right h]
    exact readOutside _ _ (Nat.le_of_not_gt h)

theorem foreignOwner (s : Owner α n) (k : Loan) (i : Nat) (wrong : k.owner ≠ s.id) :
    read s k i = none := by
  unfold read resolve
  rw [ite_eq_right (fun h => wrong h.2)]
  rfl

def issue (s : Owner α n) (r : Span n) : Owner α n :=
  { s with next := s.next + 1, loans := (s.next, r) :: s.loans
           bounded := by
             intro k h
             rw [lookup, ite_eq_right (Nat.ne_of_lt h)]
             exact s.bounded k (Nat.le_of_lt h) }

def acquire (s : Owner α n) (start count : Nat) : Option (Loan × Owner α n) :=
  if fit : s.alive = true ∧ start + count ≤ n then
    some (⟨s.id, s.next⟩, issue s ⟨start, count, fit.2⟩)
  else none

theorem acquired (s : Owner α n) (r : Span n) (alive : s.alive = true) :
    acquire s r.start r.count = some (⟨s.id, s.next⟩, issue s r) ∧
    resolve (issue s r) ⟨s.id, s.next⟩ = some r := by
  constructor
  · rw [acquire, dite_eq_left (And.intro alive r.fits)]
  · unfold resolve
    split
    · exact ite_eq_left rfl
    · rename_i h; exact False.elim (h ⟨alive, rfl⟩)

theorem denied (s : Owner α n) (a b : Nat) (bad : s.alive = false ∨ n < a + b) :
    acquire s a b = none := by
  rw [acquire, dite_eq_right]
  intro valid
  cases bad with
  | inl closed => rw [closed] at valid; cases valid.1
  | inr tooLong => exact Nat.not_le_of_lt tooLong valid.2

theorem keepsShared (s : Owner α n) (k : Loan) (r extra : Span n)
    (live : resolve s k = some r) : resolve (issue s extra) k = some r := by
  unfold resolve at live ⊢
  split at live
  · rename_i valid
    have fresh : s.next ≠ k.serial := by
      intro eq
      rw [s.bounded _ (Nat.le_of_eq eq)] at live
      cases live
    split
    · exact (ite_eq_right fresh).trans live
    · rename_i bad; exact False.elim (bad valid)
  · cases live

def retire (s : Owner α n) (key : Nat) : Owner α n :=
  { s with loans := erase key s.loans
           bounded := by
             intro k h
             rw [erased, s.bounded k h]
             split <;> rfl }

def release (s : Owner α n) (k : Loan) : Option (Owner α n) := do
  let _ ← resolve s k
  return retire s k.serial

theorem keepsOther (s : Owner α n) (k : Loan) (serial : Nat) (other : serial ≠ k.serial) :
    resolve (retire s serial) k = resolve s k := by
  unfold resolve
  dsimp only [retire]
  rw [erased, ite_eq_right other]
  rfl

def expired (s : Owner α n) (k : Loan) : Prop :=
  k.serial < s.next ∧ lookup k.serial s.loans = none

theorem returned (s : Owner α n) (k : Loan) (r : Span n)
    (live : resolve s k = some r) :
    release s k = some (retire s k.serial) ∧ expired (retire s k.serial) k := by
  refine ⟨?_, ?_, ?_⟩
  · unfold release
    rw [live]
    rfl
  · apply Nat.lt_of_not_ge
    intro bound
    unfold resolve at live
    split at live
    · rw [s.bounded _ bound] at live
      cases live
    · cases live
  · dsimp only [retire]
    rw [erased, ite_eq_left rfl]

def exclusive (s : Owner α n) : Bool := s.alive && s.loans.isEmpty

def update (s : Owner α n) (i : Nat) (v : α) : Option (Owner α n) :=
  if exclusive s && decide (i < n) then
    some { s with data := fun j => if j.val = i then v else s.data j }
  else none

def close (s : Owner α n) : Option (Owner α n) :=
  if exclusive s then some { s with alive := false } else none

theorem blocked (s : Owner α n) (k : Loan) (r : Span n) (live : resolve s k = some r)
    (i : Nat) (v : α) : update s i v = none ∧ close s = none := by
  unfold resolve at live
  split at live
  · have occupied : s.loans.isEmpty = false := by
      cases h : s.loans with
      | nil => rw [h] at live; cases live
      | cons => rfl
    simp only [update, close, exclusive, occupied, Bool.and_false, Bool.false_and, Bool.false_eq_true,
      ↓reduceIte, and_self]
  · cases live

theorem outside (s : Owner α n) (i : Nat) (v : α) (h : n ≤ i) :
    update s i v = none := by
  rw [update, decide_eq_false (Nat.not_lt_of_le h), Bool.and_false]
  rfl

theorem writable (s : Owner α n) (alive : s.alive = true) (free : s.loans = [])
    (i : Fin n) (v : α) :
    ∃ t, update s i.val v = some t ∧ t.data i = v ∧
      (∀ j, j ≠ i → t.data j = s.data j) ∧ t.loans = [] ∧ t.alive = true := by
  have allowed : exclusive s = true := by rw [exclusive, alive, free]; rfl
  unfold update
  rw [allowed, decide_eq_true i.isLt]
  refine ⟨_, rfl, ite_eq_left rfl, ?_, free, alive⟩
  intro j ne
  exact ite_eq_right (fun eq => ne (Fin.ext eq))

theorem closed (s : Owner α n) (dead : s.alive = false) (k : Loan) (a b i : Nat) (v : α) :
    acquire s a b = none ∧ read s k i = none ∧ release s k = none ∧
    update s i v = none ∧ close s = none := by
  have noLoan : resolve s k = none := by
    unfold resolve
    rw [ite_eq_right (fun h => by rw [dead] at h; cases h.1)]
  refine ⟨denied s a b (.inl dead), ?_, ?_, ?_, ?_⟩
  · unfold read; rw [noLoan]; rfl
  · unfold release; rw [noLoan]; rfl
  · rw [update, exclusive, dead]; rfl
  · rw [close, exclusive, dead]; rfl

theorem canClose (s : Owner α n) (alive : s.alive = true) (free : s.loans = []) :
    close s = some { s with alive := false } := by
  have allowed : exclusive s = true := by rw [exclusive, alive, free]; rfl
  rw [close, allowed]
  rfl

theorem aliasStable (s : Owner α n) (k : Loan) (r extra : Span n) (i : Nat)
    (live : resolve s k = some r) (other : Nat) (different : other ≠ k.serial) :
    read (issue s extra) k i = read s k i ∧ read (retire s other) k i = read s k i := by
  have still := (keepsOther s k other different).trans live
  rw [exactRead _ _ _ _ live, exactRead _ _ _ _ (keepsShared s k r extra live),
      exactRead _ _ _ _ still]
  exact ⟨rfl, rfl⟩

/-- Only successful public operations advance a history. Reads and refusals
    keep the previous state. One history is for a single owner incarnation. -/
inductive Step : Owner α n → Owner α n → Prop
  | share {s t : Owner α n} {a b k} : acquire s a b = some (k, t) → Step s t
  | finish {s t : Owner α n} {k} : release s k = some t → Step s t
  | write {s t : Owner α n} {i v} : update s i v = some t → Step s t
  | drop {s t : Owner α n} : close s = some t → Step s t

inductive History : Owner α n → Owner α n → Prop
  | start (s) : History s s
  | advance {s m t} : History s m → Step m t → History s t

theorem noReuse {s t : Owner α n} {k : Loan} (past : expired s k) (run : History s t) :
    expired t k := by
  induction run with
  | start => exact past
  | advance previous step ih =>
    cases step with
    | share issued =>
      unfold acquire at issued
      split at issued
      · cases issued
        exact ⟨Nat.lt_succ_of_lt ih.1, (ite_eq_right (Nat.ne_of_gt ih.1)).trans ih.2⟩
      · cases issued
    | @finish key ended =>
      unfold release at ended
      cases h : resolve _ key <;> rw [h] at ended <;> cases ended
      refine ⟨ih.1, ?_⟩
      dsimp only [retire]
      rw [erased, ih.2]
      split <;> rfl
    | write wrote =>
      unfold update at wrote
      split at wrote <;> cases wrote
      exact ih
    | drop done =>
      unfold close at done
      split at done <;> cases done
      exact ih

theorem cannotUseAgain {s t : Owner α n} (k : Loan) (r : Span n) (i : Nat)
    (live : resolve s k = some r) (run : History (retire s k.serial) t) :
    read t k i = none ∧ release t k = none := by
  have h := noReuse (returned s k r live).2 run
  have gone : resolve t k = none := by
    unfold resolve
    rw [h.2]
    split <;> rfl
  unfold read release
  rw [gone]
  exact ⟨rfl, rfl⟩

end SharedViews
