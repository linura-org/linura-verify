import BufferKernel
namespace BufferProgram
open FixedBuffer

/-- None denotes the existing unguarded .get(). A direct subscript
requires a guard and may trap if its true branch indexes out of bounds. -/
structure ReadGuard where
  bound : Position
  inclusive : Bool
  deriving DecidableEq, Lean.FromJson

structure Method where
  program : Program
  guard : Option ReadGuard
  deriving Lean.FromJson

def Method.accepted (m : Method) : Bool :=
  match m.guard with
  | none => accepts m.program
  | some g => decide (g = ⟨.length, false⟩ ∧ m.program.throughView = false ∧
        m.program.fixedIndex = none) && accepts { m.program with throughView := true }

def Method.run (m : Method) (b : State cap) (i : Nat) : Option (Option Byte) :=
  match m.guard with
  | none => inspect m.program b i
  | some g =>
    let n := position b g.bound
    let j := m.program.fixedIndex.getD i
    if i < n ∨ (g.inclusive = true ∧ i = n) then
      if h : j < cap then some (some (b.slots ⟨j, h⟩)) else none
    else some none

theorem Method.correct (m : Method) (ok : m.accepted = true)
    (b : State cap) (i : Nat) : m.run b i = some (get b i).value := by
  rcases m with ⟨p, _ | g⟩
  · exact (access p ok b i).2.2
  · obtain ⟨same, _⟩ := Bool.and_eq_true_iff.mp ok
    obtain ⟨rfl, _, index⟩ := of_decide_eq_true same
    change p.fixedIndex = none at index
    simp only [Method.run, position, index, Option.getD_none, Bool.false_eq_true,
      false_and, or_false, FixedBuffer.get]
    by_cases h : i < b.size
    · rw [ite_eq_left h, dite_eq_left h, dite_eq_left (Nat.lt_of_lt_of_le h b.fits)]
    · rw [ite_eq_right h, dite_eq_right h]

end BufferProgram

open Lean
run_cmd do
  for ax in (← collectAxioms ``BufferProgram.Method.correct) do
    if ax != ``propext then throwError "unexpected axiom {ax}"

def main : IO Unit := do
  let data ← IO.FS.readFile "buffer-reads.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List BufferProgram.Method)))
  IO.println (toJson (trials.map BufferProgram.Method.accepted)).compress
