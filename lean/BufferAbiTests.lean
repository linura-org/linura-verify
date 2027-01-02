import BufferCallback
import Lean

open BufferAbi

theorem swappedArguments : invoke ⟨1, 42, 99⟩ 0 1 ≠ invoke ⟨1, 42, 99⟩ 1 0 := by decide

theorem unknownTag : invoke ⟨1, 42, 99⟩ 255 0 = ⟨5, 0, zero⟩ := rfl

run_cmd do
  for root in [``invoke, ``contract, ``hiddenSpare, ``fullPreserved, ``invalidLength,
      ``encodable, ``swappedArguments, ``unknownTag, ``BufferCallback.correct,
      ``BufferCallback.budget, ``BufferCallback.spare, ``BufferCallback.readBack] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

private def writeGuarded (output data : ByteArray) : IO ByteArray := do
  if data.size % 5 != 0 then throw (IO.userError "incomplete guarded input")
  let mut result := output
  for i in [:data.size / 5] do
    let j := i * 5
    let frame : Frame := ⟨data[j]!.toNat, data[j+1]!.toFin, data[j+2]!.toFin⟩
    let mode := data[j+4]!
    if mode > 1 then throw (IO.userError "unknown callback")
    let g := if mode = 1 then some BufferCallback.inspect else none
    let out := BufferCallback.run frame data[j+3]!.toFin g
    let r := out.reply
    for k in [:5] do result := result.push data[j+k]!
    for n in [r.status, r.value.val, r.frame.len, r.frame.first.val, r.frame.second.val] do
      result := result.push (UInt8.ofNat n)
    match out.calls with
    | [] =>
      for _ in [:11] do result := result.push 0
    | [e] =>
      let v := e.offered
      let inner := invoke v 0 0
      for n in [1, v.len, v.first.val, v.second.val, e.operand.val,
          inner.status, inner.value.val, inner.frame.len, inner.frame.first.val,
          inner.frame.second.val, e.decision.val] do
        result := result.push (UInt8.ofNat n)
    | _ => throw (IO.userError "callback budget exceeded")
  return result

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
  let all ← writeGuarded output (← IO.FS.readBinFile "guarded.bin")
  (← IO.getStdout).write all
