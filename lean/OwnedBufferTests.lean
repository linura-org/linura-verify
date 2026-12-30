import OwnedBuffer
import Lean

open OwnedBuffer

private def one := (push (FixedBuffer.empty 1 none) (42 : Nat)).buffer

example : push (FixedBuffer.empty 0 none) (1 : Nat) =
    ⟨FixedBuffer.empty 0 none, some 1⟩ := rfl
example : (pop one).returned = some 42 ∧ (pop one).buffer.slots ⟨0, by decide⟩ = none :=
  ⟨rfl, rfl⟩

-- Swapping on rejection preserves the set of owners but violates the transfer.
theorem wrongReturn : (push one 99).returned ≠ some 42 := by
  intro h
  cases h

theorem noLeak : drops one [.stop, .give 99] ≠ [] := by
  intro h
  cases h

theorem noRepeat : drops one [.take, .stop] ≠ [42, 42] := by
  intro h
  cases h

example : drops one [.give 99, .take, .give 7, .stop, .give 8] = [99, 42, 7] := rfl

run_cmd do
  for root in [``initial, ``initialized, ``accepts, ``rejects, ``popEmpty, ``takes,
      ``cleanup, ``conservation, ``exactlyOnce, ``wrongReturn, ``noLeak, ``noRepeat] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

private def record {cap} (step : Transfer UInt8 cap) (out : ByteArray) : ByteArray := Id.run do
  let b := step.buffer
  let mut result := (out.push (step.returned.getD 0)).push (UInt8.ofNat b.size)
  for h : i in [:b.size] do
    let value := (FixedBuffer.visible b).get ⟨i, h.upper⟩
    result := result.push value.get!
  return result

private def trial (cap : Nat) (ops : List (Command UInt8)) (out : ByteArray) : ByteArray := Id.run do
  let start : Store UInt8 cap := FixedBuffer.empty cap none
  let mut b := start
  let mut result := out
  for op in ops do
    let step ← match op with
      | .give x => pure (push b x)
      | .take => pure (pop b)
      | .stop => break
    result := record step result
    b := step.buffer
  let log := drops start ops
  result := result.push (UInt8.ofNat log.length)
  for id in log do result := result.push id
  return result

def main : IO Unit := do
  let data ← IO.FS.readBinFile "owners.bin"
  let mut pos := 0
  let mut output := ByteArray.empty
  while pos < data.size do
    if pos + 2 > data.size then throw (IO.userError "incomplete owner header")
    let cap := data[pos]!.toNat
    let count := data[pos+1]!.toNat
    pos := pos + 2
    if pos + count > data.size then throw (IO.userError "incomplete owner script")
    let mut ops : Array (Command UInt8) := #[]
    for i in [:count] do
      match data[pos+i]! with
      | 0 => ops := ops.push .take
      | 1 => ops := ops.push (.give (UInt8.ofNat (i + 1)))
      | 2 => ops := ops.push .stop
      | _ => throw (IO.userError "unknown owner command")
    output := trial cap ops.toList output
    pos := pos + count
  (← IO.getStdout).write output
