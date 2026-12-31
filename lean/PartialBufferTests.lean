import PartialBuffer
import Lean

open PartialBuffer

private def cut := prepare (FixedBuffer.empty 5 none) [1, 2, 3, 4] 2 true
private def rejected := prepare (FixedBuffer.empty 1 none) [1, 2, 3] 2 false

example : completed cut .normal = some [3, 2, 1] ∧ cut.untouched = [4] := ⟨rfl, rfl⟩
example : completed cut .unwind = some [3, 2, 1] := rfl
example : completed rejected .unwind = some [2, 1] ∧ rejected.untouched = [3] := ⟨rfl, rfl⟩
example : finish cut .abort = some ⟨[], [3, 2, 1]⟩ := rfl
example : completed (prepare (FixedBuffer.empty 0 none) [1, 2] 2 true) .unwind = some [1] := rfl

-- A batch may start with owners carried over from an earlier batch.
private def existing := (OwnedBuffer.push (FixedBuffer.empty 4 none) (9 : Nat)).buffer
example : completed (prepare existing [1, 2, 3] 1 true) .unwind = some [2, 1, 9] := rfl
example : completed (prepare existing [1, 2, 3] 1 false) .normal = some [1, 9] := rfl

theorem skipLocal : completed cut .unwind ≠ some [2, 1] := by intro h; cases h
theorem repeatLast : completed rejected .normal ≠ some [2, 1, 1] := by intro h; cases h
theorem dropFuture : completed cut .unwind ≠ some [4, 3, 2, 1] := by intro h; cases h
theorem noAbortProof : completed cut .abort ≠ some [] := by intro h; cases h

run_cmd do
  for root in [``prefixOwners, ``progress, ``account, ``everyCut, ``conservation, ``withheld,
      ``skipLocal, ``repeatLast, ``dropFuture, ``noAbortProof] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

private def record (cap total fuel : Nat) (stage : Bool) (tag : UInt8) (out : ByteArray) :
    ByteArray := Id.run do
  let planned := (List.range total).map fun i => UInt8.ofNat (i + 1)
  let f := prepare (FixedBuffer.empty cap none) planned fuel stage
  let stop : UInt8 := match f.stop with
    | .complete => 0
    | .before => 1
    | .staged => 2
    | .full => 3
  let exit : Exit := match tag with
    | 0 => .normal
    | 1 => .unwind
    | 2 => .abort
    | _ => .unknown
  let mut output := out.push stop
  output := (output.push (f.pending.getD 0)).push (UInt8.ofNat f.untouched.length)
  output := output.push (UInt8.ofNat f.buffer.size)
  for h : i in [:f.buffer.size] do
    output := output.push ((FixedBuffer.visible f.buffer).get ⟨i, h.upper⟩).get!
  let some r := finish f exit | return output.push 255
  output := (output.push tag).push (UInt8.ofNat r.dropped.length)
  for id in r.dropped do output := output.push id
  output := output.push (UInt8.ofNat r.outstanding.length)
  for id in r.outstanding do output := output.push id
  return output

def main : IO Unit := do
  let data ← IO.FS.readBinFile "cuts.bin"
  let mut out := ByteArray.empty
  for i in [0:data.size:5] do
    if i + 5 > data.size || data[i+3]! > 1 then throw (IO.userError "invalid interruption")
    out := record data[i]!.toNat data[i+1]!.toNat data[i+2]!.toNat (data[i+3]! == 1) data[i+4]! out
  (← IO.getStdout).write out
