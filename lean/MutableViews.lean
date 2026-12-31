import SharedViews

/- Mutable-only histories. The registry remains authoritative for each
   span. A live loan excludes owner writes even if it has no indices. -/
namespace MutableViews

open SliceBounds SharedViews

variable {α : Type} {n : Nat}

def Apart (r q : Span n) : Prop :=
  r.count = 0 ∨ q.count = 0 ∨ r.start + r.count ≤ q.start ∨ q.start + q.count ≤ r.start

instance (r q : Span n) : Decidable (Apart r q) := by unfold Apart; infer_instance

theorem swap {r q : Span n} (h : Apart r q) : Apart q r := by
  rcases h with a | b | c | d
  · exact .inr (.inl a)
  · exact .inl b
  · exact .inr (.inr (.inr c))
  · exact .inr (.inr (.inl d))

theorem before {r q : Span n} (h : r.start + r.count ≤ q.start)
    (i : Fin r.count) (j : Fin q.count) : (r.index i).val < (q.index j).val :=
  Nat.lt_of_lt_of_le (Nat.add_lt_add_left i.isLt _) (Nat.le_trans h (Nat.le_add_right _ _))

theorem distinct {r q : Span n} (safe : Apart r q) (i : Fin r.count) (j : Fin q.count) :
    (r.index i).val ≠ (q.index j).val := by
  rcases safe with a | b | c | d
  · exact False.elim (Nat.not_lt_zero _ (Nat.lt_of_lt_of_eq i.isLt a))
  · exact False.elim (Nat.not_lt_zero _ (Nat.lt_of_lt_of_eq j.isLt b))
  · exact Nat.ne_of_lt (before c i j)
  · exact Nat.ne_of_gt (before d j i)

def available (r : Span n) : Registry n → Bool
  | [] => true
  | (_, q) :: rest => decide (Apart r q) && available r rest

theorem compatible {r q : Span n} {rs : Registry n} {key : Nat}
    (free : available r rs = true) (live : lookup key rs = some q) : Apart r q := by
  induction rs with
  | nil => cases live
  | cons pair tail ih =>
    obtain ⟨k, current⟩ := pair
    rw [available, Bool.and_eq_true_iff] at free
    rw [lookup] at live
    split at live
    · cases live; exact of_decide_eq_true free.1
    · exact ih free.2 live

def Valid (s : Owner α n) :=
  ∀ i j r q, i ≠ j → lookup i s.loans = some r → lookup j s.loans = some q → Apart r q

def borrow (s : Owner α n) (start count : Nat) : Option (Loan × Owner α n) :=
  if h : start + count ≤ n then
    if available ⟨start,count,h⟩ s.loans then acquire s start count else none
  else none

variable {s t : Owner α n} {r : Span n} {k : Loan} {a b i : Nat} {v : α}

theorem borrowExact (live : s.alive = true) (r : Span n) :
    borrow s r.start r.count =
      if available r s.loans then some (⟨s.id,s.next⟩, issue s r) else none := by
  rw [borrow, dite_eq_left r.fits, (acquired s r live).1]

theorem issueSafe (h : Valid s) (free : available r s.loans = true) : Valid (issue s r) := by
  intro i j p q ne x y
  simp only [issue, lookup] at x y
  split at x <;> split at y
  · rename_i h1 h2
    exact False.elim (ne (h1.symm.trans h2))
  · cases x; exact compatible free y
  · cases y; exact swap (compatible free x)
  · exact h i j p q ne x y

theorem borrowed (h : Valid s) (ok : borrow s a b = some (k,t)) :
    Valid t ∧ Step s t := by
  unfold borrow at ok
  split at ok
  · rename_i fit
    split at ok
    · rename_i free
      refine ⟨?_, .share ok⟩
      unfold acquire at ok
      split at ok
      · cases ok; exact issueSafe h free
      · cases ok
    · cases ok
  · cases ok

theorem releaseSafe (h : Valid s) (key : Nat) : Valid (retire s key) := by
  intro i j p q ne x y
  simp only [retire, erased] at x y
  split at x
  · cases x
  split at y
  · cases y
  exact h i j p q ne x y

def setAt (s : Owner α n) (index : Fin n) (value : α) : Owner α n :=
  {s with data := fun j => if j.val = index.val then value else s.data j}

def write (s : Owner α n) (k : Loan) (i : Nat) (v : α) : Option (Owner α n) :=
  match resolve s k with
  | none => none
  | some p =>
    if h : i < p.count then some (setAt s (p.index ⟨i,h⟩) v) else none

theorem commit (live : resolve s k = some r) (j : Fin r.count) (value : α) :
    write s k j.val value = some (setAt s (r.index j) value) ∧
    (setAt s (r.index j) value).data (r.index j) = value ∧
    ∀ x : Fin n, x ≠ r.index j → (setAt s (r.index j) value).data x = s.data x := by
  refine ⟨?_, ite_eq_left rfl, fun _ ne => ite_eq_right (fun eq => ne (Fin.ext eq))⟩
  rw [write, live]
  exact dite_eq_left j.isLt

theorem otherRead (valid : Valid s) (live : resolve s k = some r) (j : Fin r.count) (value : α)
    {other : Loan} {q : Span n} (held : resolve s other = some q) (ne : k.serial ≠ other.serial)
    (probe : Nat) :
    read (setAt s (r.index j) value) other probe = read s other probe := by
  have safe : Apart r q := by
    unfold resolve at live held
    split at live <;> split at held
    · exact valid _ _ _ _ ne live held
    all_goals contradiction
  have still : resolve (setAt s (r.index j) value) other = some q := held
  rw [exactRead _ _ _ _ still, exactRead _ _ _ _ held]
  by_cases inside : probe < q.count
  · let target := q.index ⟨probe,inside⟩
    rw [ite_eq_left inside, ite_eq_left inside, readInside _ _ target.isLt, readInside _ _ target.isLt]
    exact congrArg some ((commit live j value).2.2 target
      (fun eq => distinct safe j ⟨probe,inside⟩ (congrArg Fin.val eq.symm)))
  · rw [ite_eq_right inside, ite_eq_right inside]

-- Limit public histories to guarded acquisitions. Flat shared acquisition
-- would allow overlapping spans and is outside this mutable profile.
inductive Action : Owner α n → Owner α n → Prop where
  | take {s t : Owner α n} {k : Loan} {a b : Nat} : borrow s a b = some (k,t) → Action s t
  | give {s t : Owner α n} {k : Loan} : release s k = some t → Action s t
  | store {s t : Owner α n} {k : Loan} {i : Nat} {value : α} : write s k i value = some t → Action s t
  | change {s t : Owner α n} {i : Nat} {value : α} : update s i value = some t → Action s t
  | drop {s t : Owner α n} : close s = some t → Action s t

theorem initialSafe (id : Nat) (data : Slice α) : Valid (initial id data) := by
  intro _ _ _ _ _ x
  cases x

theorem preserved (valid : Valid s) (action : Action s t) :
    Valid t ∧ ∀ prior, expired s prior → expired t prior := by
  have inherited (h : Step s t) : ∀ prior, expired s prior → expired t prior :=
    fun _ gone => noReuse gone (.advance (.start s) h)
  cases action with
  | take ok =>
    obtain ⟨safe, step⟩ := borrowed valid ok
    exact ⟨safe, inherited step⟩
  | @give key ok =>
    refine ⟨?_, inherited (.finish ok)⟩
    unfold release at ok
    cases h : resolve s key <;> rw [h] at ok <;> cases ok
    exact releaseSafe valid _
  | @store key j value ok =>
    unfold write at ok
    cases h : resolve s key with
    | none => rw [h] at ok; cases ok
    | some p =>
      rw [h] at ok
      dsimp only at ok
      split at ok
      · cases ok; exact ⟨valid, fun _ gone => gone⟩
      · cases ok
  | change ok =>
    unfold update at ok
    split at ok
    · cases ok; exact ⟨valid, fun _ gone => gone⟩
    · cases ok
  | drop ok =>
    unfold close at ok
    split at ok
    · cases ok; exact ⟨valid, fun _ gone => gone⟩
    · cases ok

inductive Run : Owner α n → Owner α n → Prop where
  | start (s : Owner α n) : Run s s
  | next {s m t : Owner α n} : Run s m → Action m t → Run s t

theorem invariant (valid : Valid s) (run : Run s t) :
    Valid t ∧ ∀ prior, expired s prior → expired t prior := by
  induction run with
  | start => exact ⟨valid, fun _ gone => gone⟩
  | next _ step ih =>
    obtain ⟨safe, keep⟩ := preserved ih.1 step
    exact ⟨safe, fun prior gone => keep prior (ih.2 prior gone)⟩

theorem noRevival (valid : Valid s) (live : resolve s k = some r)
    (run : Run (retire s k.serial) t) (index : Nat) (value : α) :
    read t k index = none ∧ write t k index value = none ∧ release t k = none := by
  have gone := (invariant (releaseSafe valid _) run).2 k (returned _ _ _ live).2
  have dead : resolve t k = none := by
    unfold resolve
    rw [gone.2]
    split <;> rfl
  unfold SharedViews.read write release
  rw [dead]
  exact ⟨rfl,rfl,rfl⟩

end MutableViews
