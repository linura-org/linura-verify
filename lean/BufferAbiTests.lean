import BufferAbi
import Lean

open BufferAbi

theorem swappedArguments : invoke ⟨1, 42, 99⟩ 0 1 ≠ invoke ⟨1, 42, 99⟩ 1 0 := by decide

theorem unknownTag : invoke ⟨1, 42, 99⟩ 255 0 = ⟨5, 0, zero⟩ := rfl

run_cmd do
  for root in [``invoke, ``contract, ``hiddenSpare, ``fullPreserved, ``invalidLength,
      ``encodable, ``swappedArguments, ``unknownTag] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let data ← IO.FS.readBinFile "calls.bin"
  if data.size % 5 != 0 then throw (IO.userError "incomplete ABI input")
  let mut output := ByteArray.empty
  for i in [:data.size / 5] do
    let j := i * 5
    let frame : Frame := ⟨data[j]!.toNat, data[j+1]!.toFin, data[j+2]!.toFin⟩
    let r := invoke frame data[j+3]!.toNat data[j+4]!.toFin
    for k in [:5] do output := output.push data[j+k]!
    for n in [r.status, r.value.val, r.frame.len, r.frame.first.val, r.frame.second.val] do
      output := output.push (UInt8.ofNat n)
  (← IO.getStdout).write output
