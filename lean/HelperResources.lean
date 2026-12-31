import HelperLifetime
import SharedViews
import FifoHistory

namespace HelperLifetime.Views
open SharedViews SliceBounds
variable {α : Type} {n : Nat}

def change (r : Span n) (k : Loan) (s : Owner α n) : Op → Option (Owner α n)
  | .release => release s k
  | .addOther => (acquire s r.start r.count).map Prod.snd
  | .releaseOther => release s ⟨k.owner, k.serial + 1⟩

def contract (s : Owner α n) (r : Span n) : Contract (Owner α n) :=
  let k : Loan := ⟨s.id, s.next⟩
  ⟨(acquire s r.start r.count).map Prod.snd, change r k, fun t => (read t k 0).isSome⟩

inductive State (k : Loan) (r : Span n) : Owner α n → Bool → Prop where
  | live {s} : resolve s k = some r → State k r s true
  | gone {s} : expired s k → State k r s false

theorem publicStep {s t : Owner α n} {r : Span n} {k op}
    (st : change r k s op = some t) : Step s t := by
  cases op with
  | release | releaseOther => exact .finish st
  | addOther =>
    rw [change] at st
    cases got : acquire s r.start r.count with
    | none => rw [got] at st; cases st
    | some pair =>
      cases pair
      rw [got] at st
      cases st
      exact .share got

theorem move {s t : Owner α n} {r : Span n} {k op valid}
    (inv : State k r s valid) (st : change r k s op = some t) :
    State k r t (valid && keeps op) := by
  cases inv with
  | gone past => exact .gone (noReuse past (.advance (.start s) (publicStep st)))
  | live ok =>
    cases op with
    | release =>
      obtain ⟨done, past⟩ := returned s k r ok
      rw [change, done] at st
      cases st
      exact .gone past
    | releaseOther =>
      unfold change release at st
      cases endOther : resolve s ⟨k.owner, k.serial + 1⟩ <;> rw [endOther] at st <;> cases st
      exact .live ((keepsOther s k _ (Nat.succ_ne_self k.serial)).trans ok)
    | addOther =>
      rw [change, acquire] at st
      split at st <;> cases st
      exact .live (keepsShared s k r r ok)

def laws (s : Owner α n) (r : Span n) (inside : 0 < r.count) : Laws (contract s r) where
  invariant := State ⟨s.id, s.next⟩ r
  init := by
    intro t got
    change (acquire s r.start r.count).map Prod.snd = some t at got
    unfold acquire at got
    split at got
    · rename_i h
      cases got
      exact .live (acquired s r h.1).2
    · cases got
  move := fun _ _ _ _ inv st => move inv st
  probe := by
    intro t valid inv
    let k : Loan := ⟨s.id, s.next⟩
    change (read t k 0).isSome = valid
    cases inv with
    | live ok =>
      rw [exactRead _ _ r _ ok, ite_eq_left inside, readInside _ _ (r.index ⟨0, inside⟩).isLt]
      rfl
    | gone past =>
      have missing : resolve t k = none := by
        unfold resolve
        rw [past.2]
        split <;> rfl
      unfold SharedViews.read
      rw [missing]
      rfl

end HelperLifetime.Views

namespace HelperLifetime.Tickets
open FifoHistory

/-- Claim the head of an empty FIFO. The caller must be able to pop that
    exact ticket at use. Later producers may only submit other tickets. -/
def action (id : Nat) : Op → Action
  | .release => .pop (some id)
  | .addOther => .push (id + 1) true
  | .releaseOther => .pop (some (id + 1))

def contract (cap id : Nat) : Contract (List Nat) :=
  ⟨step cap [] (.push id true), fun q op => step cap q (action id op),
    fun q => (step cap q (.pop (some id))).isSome⟩

inductive State (id : Nat) : List Nat → Bool → Prop where
  | front {tail} : id ∉ tail → State id (id :: tail) true
  | gone {q} : id ∉ q → State id q false

private theorem fresh {id : Nat} {xs : List Nat} (other : id ∉ xs) :
    id ∉ xs ++ [id + 1] := by
  intro mem
  cases List.mem_append.mp mem with
  | inl h => exact other h
  | inr h => exact Nat.ne_of_lt (Nat.lt_succ_self id) (List.mem_singleton.mp h)

theorem move {q t : List Nat} {id valid cap op}
    (inv : State id q valid) (st : Step cap q (action id op) t) :
    State id t (valid && keeps op) := by
  cases op with
  | addOther =>
    cases st
    cases inv with
    | front h => exact .front (fresh h)
    | gone h => exact .gone (fresh h)
  | release =>
    cases st
    cases inv with
    | front h => exact .gone h
    | gone h => exact False.elim (h (.head _))
  | releaseOther =>
    cases st
    cases inv with
    | gone h => exact .gone (fun mem => h (.tail _ mem))

def laws (cap id : Nat) : Laws (contract cap id) where
  invariant := State id
  init := by
    intro q got
    have step' : Step cap [] (.push id true) q := stepExact.mp got
    cases step'
    exact .front (fun h => by cases h)
  move := fun _ _ _ _ inv st => move inv (stepExact.mp st)
  probe := by
    intro q valid inv
    change (step cap q (.pop (some id))).isSome = valid
    cases inv with
    | front => rw [step]; split <;> first | rfl | contradiction
    | gone absent =>
      cases q with
      | nil => rfl
      | cons x xs =>
        have different : (x :: xs).head? ≠ some id := by
          intro h
          cases h
          exact absent (.head _)
        rw [step, ite_eq_right different]
        rfl

end HelperLifetime.Tickets
