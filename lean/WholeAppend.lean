import BufferKernel

/- A B2 client that accepts a complete batch or leaves every slot and the
   length untouched. Repeated byte pushes alone do not provide this law. -/
namespace WholeAppend
open BufferProgram FixedBuffer SliceBounds

inductive Guard where
  | remaining | strict | total | unchecked
  deriving DecidableEq, Lean.FromJson

structure Caller where
  guard : Guard
  forward : Bool
  deriving DecidableEq, Lean.FromJson

def required : Caller := ⟨.remaining, true⟩

def accepts (p : Program) (caller : Caller) :=
  BufferProgram.accepts p && decide (caller = required)

variable {cap : Nat}

def room (g : Guard) (capacity used count : Nat) : Bool :=
  match g with
  | .remaining => decide (count ≤ capacity - used)
  | .strict => decide (count < capacity - used)
  | .total => decide (count ≤ capacity)
  | .unchecked => true

-- A genuine push refusal returns the state reached so far. The proof
-- rules out this branch after the accepted remaining-space preflight.
def write (p : Program) (b : State cap) : List Byte → Option (Bool × State cap)
  | [] => some (true, b)
  | x :: xs => (attempt p b x).bind fun step =>
    match step.2 with
    | none => write p step.1 xs
    | some _ => some (false, step.1)

def applyBatch (p : Program) (caller : Caller) (b : State cap) (xs : List Byte) :
    Option (Bool × State cap) := do
  let view ← prefixAt b (position b p.stop)
  if room caller.guard cap view.size xs.length then
    write p b (if caller.forward then xs else xs.reverse)
  else return (false, b)

theorem allWritten (p : Program) (ok : BufferProgram.accepts p = true)
    (b : State cap) (xs : List Byte) (fits : b.size + xs.length ≤ cap) :
    write p b xs = some (true, (extend b xs).1) := by
  induction xs generalizing b with
  | nil => rfl
  | cons x xs ih =>
    rw [List.length_cons, Nat.add_comm xs.length, ← Nat.add_assoc] at fits
    have can : b.size < cap := Nat.le_trans (Nat.le_add_right _ _) fits
    have step := appends b x can
    have rest : (push b x).buffer.size + xs.length ≤ cap := by
      rw [step.length]
      exact fits
    rw [write, transition p ok, Option.bind_some]
    dsimp only
    rw [step.accepted]
    exact ih _ rest

theorem commit (p : Program) (caller : Caller) (ok : accepts p caller = true)
    (b : State cap) (xs : List Byte) (fits : b.size + xs.length ≤ cap) :
    applyBatch p caller b xs = some (true, (extend b xs).1) ∧
    (extend b xs).1.size = b.size + xs.length ∧ (extend b xs).2 ≤ 3 * xs.length := by
  obtain ⟨valid, shape⟩ := Bool.and_eq_true_iff.mp ok
  have eq : caller = required := of_decide_eq_true shape
  refine ⟨?_, (growth b xs).trans (Nat.min_eq_right fits), work b xs⟩
  have test : room required.guard cap (visible b).size xs.length = true :=
    decide_eq_true ((fitsRemaining b.fits).mpr fits)
  rw [applyBatch, eq, (access _ valid b 0).2.1]
  change (if room required.guard cap (visible b).size xs.length then write p b xs
          else some (false, b)) = _
  rw [ite_eq_left test]
  exact allWritten p valid b xs fits

theorem refused (p : Program) (caller : Caller) (ok : accepts p caller = true)
    (b : State cap) (xs : List Byte) (over : cap < b.size + xs.length) :
    applyBatch p caller b xs = some (false, b) := by
  obtain ⟨valid, shape⟩ := Bool.and_eq_true_iff.mp ok
  have eq : caller = required := of_decide_eq_true shape
  have test : ¬ room required.guard cap (visible b).size xs.length = true :=
    fun h => (Nat.not_le_of_lt over) ((fitsRemaining b.fits).mp (of_decide_eq_true h))
  rw [applyBatch, eq, (access _ valid b 0).2.1]
  change (if room required.guard cap (visible b).size xs.length then write p b xs
          else some (false, b)) = _
  rw [ite_eq_right test]

theorem retry (p : Program) (caller : Caller) (ok : accepts p caller = true)
    (b : State cap) (xs ys : List Byte) (over : cap < b.size + xs.length) :
    (applyBatch p caller b xs).bind (fun first => applyBatch p caller first.2 ys) =
      applyBatch p caller b ys := by
  rw [refused p caller ok _ _ over]
  rfl

end WholeAppend

open Lean
run_cmd do
  for root in [``WholeAppend.accepts, ``WholeAppend.allWritten,
      ``WholeAppend.commit, ``WholeAppend.refused, ``WholeAppend.retry] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
