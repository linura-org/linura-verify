/- A single append writer. Each durable data record precedes the atomic
   watermark. Recovery trims any number of uncommitted records from the end. -/
namespace PrefixLog

structure Disk (α : Type) where
  data : List α
  mark : Nat
  fits : mark ≤ data.length

variable {α : Type}

def committed (xs : List α) : Disk α := ⟨xs, xs.length, Nat.le_refl _⟩

def observe (d : Disk α) := d.data.take d.mark

def stage (d : Disk α) (xs : List α) : Disk α :=
  ⟨d.data ++ xs, d.mark, by
    rw [List.length_append]
    exact Nat.le_trans d.fits (Nat.le_add_right _ _)⟩

-- Interruption can leave a shorter durable suffix, never a longer mark.
def trim (d : Disk α) (fuel : Nat) : Disk α :=
  ⟨d.data.take (max d.mark (d.data.length - fuel)), d.mark, by
    rw [List.length_take]
    exact Nat.le_min.mpr ⟨Nat.le_max_left _ _, d.fits⟩⟩

def restart (d : Disk α) : List Nat → Disk α
  | [] => d
  | n :: ns => restart (trim d n) ns

def recover (d : Disk α) := trim d d.data.length

private theorem takeLeft (xs ys : List α) (k : Nat) (h : k ≤ xs.length) :
    (xs ++ ys).take k = xs.take k := by
  induction xs generalizing k with
  | nil => rw [Nat.eq_zero_of_le_zero h]; rfl
  | cons x xs ih =>
    cases k with
    | zero => rfl
    | succ k =>
      change x :: (xs ++ ys).take k = x :: xs.take k
      rw [ih k (Nat.le_of_succ_le_succ h)]

theorem written (d : Disk α) (xs : List α) :
    observe (stage d xs) = observe d := by
  exact takeLeft _ _ _ d.fits

theorem unchanged (d : Disk α) (n : Nat) :
    observe (trim d n) = observe d := by
  simp only [observe, trim, List.take_take, Nat.min_eq_left (Nat.le_max_left _ _)]

theorem remaining (d : Disk α) (n : Nat) :
    (trim d n).data.length - (trim d n).mark = d.data.length - d.mark - n := by
  simp only [trim, List.length_take]
  rw [Nat.min_eq_left (Nat.max_le.mpr ⟨d.fits, Nat.sub_le _ _⟩),
      Nat.sub_right_comm d.data.length d.mark n]
  rcases Nat.le_total d.mark (d.data.length - n) with h | h
  · rw [Nat.max_eq_right h]
  · rw [Nat.max_eq_left h, Nat.sub_self, Nat.sub_eq_zero_of_le h]

theorem interrupted (d : Disk α) (ns : List Nat) :
    observe (restart d ns) = observe d ∧
    (restart d ns).data.length - (restart d ns).mark = d.data.length - d.mark - ns.sum := by
  induction ns generalizing d with
  | nil => simp [restart]
  | cons n ns ih =>
    obtain ⟨a, b⟩ := ih (trim d n)
    rw [restart, a, unchanged, b, remaining, List.sum_cons]
    exact ⟨rfl, Nat.sub_sub _ _ _⟩

theorem finish (d : Disk α) : recover d = committed (observe d) := by
  simp [recover, trim, committed, observe, List.length_take, Nat.min_eq_left d.fits]

theorem idempotent (d : Disk α) : recover (recover d) = recover d := by
  rw [finish (recover d), show observe (recover d) = observe d from unchanged _ _, ← finish]

theorem repeated (d : Disk α) (ns : List Nat) :
    recover (restart d ns) = recover d := by
  rw [finish, (interrupted d ns).1, ← finish]

-- The last action is available only after the whole batch has been made durable.
inductive Cut where
  | during (count : Nat)
  | published

def append (old batch : List α) : Cut → Disk α
  | .during k => stage (committed old) (batch.take k)
  | .published => committed (old ++ batch)

def expected (old batch : List α) : Cut → List α
  | .during _ => old
  | .published => old ++ batch

theorem atomicAppend (old batch : List α) (cut : Cut) (ns : List Nat) :
    recover (restart (append old batch cut) ns) = committed (expected old batch cut) := by
  rw [repeated, finish]
  cases cut <;> simp [append, expected, written, show ∀ xs : List α, observe (committed xs) = xs by
    intro xs; simp [committed, observe]]

end PrefixLog
