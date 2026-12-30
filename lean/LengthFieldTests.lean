import LengthField
import Lean

open Lean LengthField SliceBounds

-- A wrapping u16 addition would misclassify this header as an empty field.
private def wrapped : Bytes := ⟨2, fun i => if i.val == 0 then 254 else 255⟩
example : (parse wrapped).result = .overflow := rfl
example : (parse wrapped).trace.length = 5 := rfl
example : (parse ⟨0, fun i => Fin.elim0 i⟩).result = .shortHeader := rfl
example : (parse ⟨2, fun _ => 1⟩).result = .shortPayload := rfl

theorem rejectWrapped :
    ¬ Contract wrapped (.field ⟨2, 0, by decide⟩ (by decide)) := by
  intro valid
  obtain ⟨h, _, eq, _⟩ := valid
  have decoded : declared wrapped (by decide) = 65534 := by decide
  rw [decoded] at eq
  exact (by decide : (0 : Nat) ≠ 65534) eq

run_cmd do
  for name in [``readInside, ``readOutside, ``fitsRemaining, ``viewRead, ``SliceBounds.partition,
      ``headerFits, ``LengthField.total, ``rejectWrapped] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

private def appendView (out : ByteArray) (s : Bytes) : ByteArray := Id.run do
  let mut result := out
  for h : i in [:s.size] do
    result := result.push (UInt8.ofNat (s.get ⟨i, h.upper⟩).val)
  return result

private def record (out : ByteArray) (s : Bytes) : ByteArray :=
  match (parse s).result with
  | .shortHeader => out.push 0
  | .overflow => out.push 1
  | .shortPayload => out.push 2
  | .field r _ =>
    let used := r.rest.start
    let header := ((out.push 3).push (UInt8.ofNat used)).push (UInt8.ofNat (used / 256))
    let sizes := (header.push (UInt8.ofNat r.count)).push (UInt8.ofNat (r.count / 256))
    appendView (appendView sizes (s.view r)) (s.view r.rest)

-- Test transport only. Each case has a separate four-byte size, so a
-- malformed field cannot alter the boundary of the next trial.
def main : IO Unit := do
  let cases ← IO.FS.readBinFile "fields.bin"
  let mut out := ByteArray.empty
  let mut pos := 0
  while pos < cases.size do
    if pos + 4 > cases.size then throw (IO.userError "incomplete case header")
    let mut size := 0
    for i in [:4] do size := size * 256 + cases[pos+i]!.toNat
    pos := pos + 4
    if pos + size > cases.size then throw (IO.userError "incomplete case")
    let data := cases.extract pos (pos + size)
    out := record out ⟨data.size, fun i => (data.get i.val i.isLt).toFin⟩
    pos := pos + size
  (← IO.getStdout).write out
