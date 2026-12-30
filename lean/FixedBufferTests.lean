import FixedBuffer
import Lean

open FixedBuffer

abbrev Byte := Fin 256

private def partialField : Buffer Byte 4 :=
  ⟨3, by decide, fun i => if i.val = 0 then 2 else 0⟩

-- A physically initialized spare byte cannot complete a truncated payload.
example : (LengthField.parse (visible partialField)).result = .shortPayload := rfl
example : (LengthField.parse (visible (push partialField 99).buffer)).result =
    .field ⟨2, 2, by decide⟩ (by decide) := rfl

theorem rejectSpare : (get partialField 3).value ≠ some (partialField.slots ⟨3, by decide⟩) := by
  intro impossible
  cases impossible

-- Updating the size alone publishes an old spare byte instead of the new value.
theorem rejectEarlyPublication :
    ¬ Appended partialField 99 ⟨⟨4, Nat.le_refl _, partialField.slots⟩, none, [.check, .publish]⟩ := by
  intro valid
  exact (by decide : (0 : Byte) ≠ 99) (Option.some.inj valid.value)

private def filled (x : Byte) : Buffer Byte 1 := ⟨1, Nat.le_refl _, fun _ => x⟩

-- Preserving length and returning the rejected value alone would miss this change.
theorem rejectOverwrite :
    push (filled 42) 99 ≠ ⟨filled 99, some 99, [.check]⟩ := by
  intro same
  have wrong := congrArg (fun r : Push Byte 1 => (get r.buffer 0).value) same
  exact (by decide : (42 : Byte) ≠ 99) (Option.some.inj wrong)

example : extend (empty 0 (0 : Byte)) [42, 99] = (empty 0 0, 2) := rfl

run_cmd do
  for root in [``indexed, ``hidden, ``appends, ``full, ``checkedPush, ``work, ``growth, ``fullSequence,
      ``parseVisible, ``rejectSpare, ``rejectEarlyPublication, ``rejectOverwrite] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

private def store (out : ByteArray) (value : Option Byte) : ByteArray :=
  match value with
  | none => (out.push 0).push 0
  | some v => (out.push 1).push (UInt8.ofNat v.val)

private def record {cap} (b : Buffer Byte cap) (out : ByteArray) : ByteArray := Id.run do
  let mut output := (out.push (UInt8.ofNat b.size)).push (UInt8.ofNat (b.size / 256))
  for h : i in [:b.size] do
    output := output.push (UInt8.ofNat ((visible b).get ⟨i, h.upper⟩).val)
  for i in [b.size - 1, b.size, cap, 65535] do
    output := store output (get b i).value
  return output

private def trial (cap : Nat) (data out : ByteArray) : ByteArray := Id.run do
  let mut b := empty cap (0 : Byte)
  let mut output := record b out
  for i in [:data.size] do
    let result := push b data[i]!.toFin
    b := result.buffer
    output := match result.rejected with
    | none => (output.push 1).push 0
    | some x => (output.push 0).push (UInt8.ofNat x.val)
    output := record b output
  return output

def main : IO Unit := do
  let data ← IO.FS.readBinFile "pushes.bin"
  let word := fun i => data[i]!.toNat + data[i+1]!.toNat * 256
  let mut pos := 0
  let mut output := ByteArray.empty
  while pos < data.size do
    if pos + 4 > data.size then throw (IO.userError "incomplete buffer header")
    let cap := word pos
    let count := word (pos + 2)
    pos := pos + 4
    if pos + count > data.size then throw (IO.userError "incomplete buffer input")
    output := trial cap (data.extract pos (pos + count)) output
    pos := pos + count
  (← IO.getStdout).write output
