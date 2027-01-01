import FieldSequence
import Lean

namespace ScanAdequacy
open FieldSequence

-- The two clauses concern observable parsing results. The separate work
-- bound is unchanged and is not part of the driver transcript.
def visible (r : Report) := (r.fields, r.cursor, r.fault)

theorem restore (a b : Report) : visible a = visible b ↔
    a.fields = b.fields ∧ (a.cursor, a.fault) = (b.cursor, b.fault) :=
  by simp only [visible, Prod.mk.injEq]

private theorem frontier {d base s fs pos f} (p : Parsed d base s fs pos f) :
    base ≤ pos := by
  have h := position p
  cases f with
  | none => exact Nat.le_trans (Nat.le_add_right _ _) (Nat.le_of_eq h.symm)
  | some _ => exact h.1

private theorem step {d base s fs pos f} (p : Parsed d base s fs pos f) :
    fs = [] ↔ pos = base := by
  cases p with
  | empty | error => exact ⟨fun _ => rfl, fun _ => rfl⟩
  | leaf c tail | nested c _ tail =>
    obtain ⟨size, _, _, stop, _⟩ := c
    have h := frontier tail
    rw [stop] at h
    have left := Nat.lt_add_of_pos_right (n := base) (Nat.add_pos_left (by decide : 0 < 2) (LengthField.declared s size))
    exact ⟨nofun, fun eq => False.elim ((Nat.ne_of_lt (Nat.lt_of_lt_of_le left h)) eq.symm)⟩
  | innerError c child =>
    obtain ⟨_, start, _⟩ := c
    have h := frontier child
    rw [start] at h
    have left := Nat.lt_add_of_pos_right (n := base) (by decide : 0 < 2)
    exact ⟨nofun, fun eq => False.elim ((Nat.ne_of_lt (Nat.lt_of_lt_of_le left h)) eq.symm)⟩

def clear (r : Report) := if r.fault.isSome then {r with fields := []} else r
def reset (r : Report) := if r.fault.isSome then {r with cursor := 0} else r

theorem separate (r : Report) :
    ((clear r).cursor, (clear r).fault) = (r.cursor, r.fault) ∧ (reset r).fields = r.fields := by
  unfold clear reset
  split <;> exact ⟨rfl, rfl⟩

-- Equal failure sets do not mean equal guarantees. A field-list loss and
-- a position reset fail on precisely the same inputs for this grammar.
theorem coincide (depth : Nat) (input : LengthField.Bytes) :
    let r := parse depth input
    (visible (clear r) = visible r ↔ visible (reset r) = visible r) ∧
    (visible (clear r) = visible r ↔ r.fault.isSome = false ∨ r.fields = []) := by
  have h := step (total depth input).1
  dsimp only
  unfold clear reset
  split
  · rename_i err
    simp only [visible, Prod.mk.injEq, and_true, true_and, err, Bool.true_eq_false, false_or]
    exact ⟨⟨fun e => (h.mp e.symm).symm, fun e => (h.mpr e.symm).symm⟩, eq_comm⟩
  · rename_i ok
    simp [Bool.eq_false_iff.mpr ok]

end ScanAdequacy

open Lean FieldSequence ScanAdequacy
run_cmd do
  for root in [``restore, ``separate, ``coincide] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let cases ← IO.FS.readBinFile "sequences.bin"
  let mut out := ByteArray.empty
  let mut pos := 0
  while pos < cases.size do
    if pos + 5 > cases.size then throw (IO.userError "incomplete sequence case")
    let depth := cases[pos]!.toNat
    let mut size := 0
    for i in [:4] do size := size * 256 + cases[pos+1+i]!.toNat
    pos := pos + 5
    if pos + size > cases.size then throw (IO.userError "truncated sequence case")
    let bytes := cases.extract pos (pos + size)
    let r := parse depth ⟨bytes.size, fun i => (bytes.get i.val i.isLt).toFin⟩
    out := out.push (if (clear r).fields.length == r.fields.length then 0 else 1)
    out := out.push (if (reset r).cursor == r.cursor then 0 else 1)
    pos := pos + size
  (← IO.getStdout).write out
