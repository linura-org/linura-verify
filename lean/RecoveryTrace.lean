import Lean
import PrefixLog

open Lean PrefixLog

namespace RecoveryTrace

variable {α : Type}

-- A step returns a new durable image and the reader's view at that crash.
def budget (skip : Bool) (n : Nat) := if skip && n == 1 then 0 else n

def events (leak skip : Bool) (d : Disk α) : List Nat → List (List α × List α)
  | [] => []
  | n :: ns =>
    let next := trim d (budget skip n)
    let view := if leak && n == 0 then next.data else observe next
    (next.data, view) :: events leak skip next ns

-- No later attempt, including one that completes recovery, can erase an event.
theorem atCrash (d : Disk α) (before after : List Nat) (n : Nat) (leak skip : Bool) :
    ((events leak skip d (before ++ n :: after)).drop before.length).head? =
      let next := restart d ((before ++ [n]).map (budget skip))
      some (next.data, if leak && n == 0 then next.data else observe next) := by
  induction before generalizing d with
  | nil => rfl
  | cons m ms ih =>
    exact ih (trim d (budget skip m))

theorem perCrash (d : Disk α) (before after : List Nat) (n : Nat) :
    let next := restart d (before ++ [n])
    ((events false false d (before ++ n :: after)).drop before.length).head? =
      some (next.data, observe d) ∧
    next.data.length - d.mark = d.data.length - d.mark - (before.sum + n) := by
  have mark (e : Disk α) (ns : List Nat) : (restart e ns).mark = e.mark := by
    induction ns generalizing e with
    | nil => rfl
    | cons x xs ih => exact ih (trim e x)
  obtain ⟨stable, remaining⟩ := interrupted d (before ++ [n])
  rw [mark, List.sum_append, List.sum_singleton] at remaining
  have noSkip (ns : List Nat) : ns.map (budget false) = ns := by
    induction ns with
    | nil => rfl
    | cons x xs ih => exact congrArg (x :: ·) ih
  constructor
  · rw [atCrash, noSkip]
    exact congrArg (fun visible => some ((restart d (before ++ [n])).data, visible)) stable
  · exact remaining

-- Any pending suffix makes each isolated mutation visible immediately,
-- regardless of the record values or later recovery schedule.
theorem exposes (d : Disk α) (pending : d.mark < d.data.length) (after : List Nat) :
    (events true false d (0 :: after)).head? ≠ (events false false d (0 :: after)).head? := by
  intro same
  have mismatch : (trim d 0).data = observe (trim d 0) := congrArg Prod.snd (Option.some.inj same)
  rw [unchanged] at mismatch
  have lengths := congrArg List.length mismatch
  simp only [observe, trim, List.length_take, Nat.sub_zero, Nat.max_eq_right d.fits,
             Nat.min_self, Nat.min_eq_left d.fits] at lengths
  exact Nat.ne_of_lt pending lengths.symm

theorem skips (d : Disk α) (pending : d.mark < d.data.length) (after : List Nat) :
    (events false true d (1 :: after)).head? ≠ (events false false d (1 :: after)).head? := by
  intro same
  have mismatch : (trim d 0).data = (trim d 1).data := congrArg Prod.fst (Option.some.inj same)
  have counts := congrArg (fun xs => xs.length - d.mark) mismatch
  have left : (trim d 0).data.length - d.mark = d.data.length - d.mark := remaining d 0
  have right : (trim d 1).data.length - d.mark = d.data.length - d.mark - 1 := remaining d 1
  rw [left, right] at counts
  exact Nat.ne_of_lt (Nat.sub_lt (Nat.sub_pos_of_lt pending) (by decide : 0 < 1)) counts.symm

-- Skipping any number of single trims has no effect after complete recovery.
theorem hiddenAtFinish (d : Disk α) (ns : List Nat) :
    recover (restart d (ns.map (budget true))) = recover (restart d ns) := by
  rw [repeated, repeated]

-- Even the last interrupted state can coincide after earlier disagreement.
def sample := append ([] : List Nat) [0] (.during 1)

theorem hiddenRead :
    let a := events false false sample [0, 1]
    let b := events true false sample [0, 1]
    a ≠ b ∧ a.getLast? = b.getLast? := by decide

theorem hiddenTrim :
    let a := events false false sample [1, 0, 0, 2, 0]
    let b := events false true sample [1, 0, 0, 2, 0]
    a ≠ b ∧ a.getLast? = b.getLast? := by decide

run_cmd do
  for root in [``atCrash, ``perCrash, ``exposes, ``skips, ``hiddenAtFinish, ``hiddenRead, ``hiddenTrim] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

structure Trial where
  old : List Nat
  batch : List Nat
  staged : Nat
  published : Bool
  steps : List Nat
  deriving FromJson

def inspect (t : Trial) (leak skip : Bool) : List (List Nat) :=
  let cut := if t.published then Cut.published else Cut.during t.staged
  let d := append t.old t.batch cut
  let done := recover (restart d (t.steps.map (budget skip)))
  let pairs := events leak skip d t.steps
  [d.data, observe d] ++ pairs.flatMap (fun p => [p.1, p.2]) ++ [done.data, (recover done).data]

end RecoveryTrace

def main : IO Unit := do
  let data ← IO.FS.readFile "cuts.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array RecoveryTrace.Trial)))
  for (leak, skip) in [(false, false), (true, false), (false, true), (true, true)] do
    for t in trials do
      IO.println (toJson (RecoveryTrace.inspect t leak skip)).compress
