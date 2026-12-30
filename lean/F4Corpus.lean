import F4Tests
import A1Entries
import Init.Data.List.FinRange

open F4

private def results (code : Image) : IO ByteArray := do
  let mut out := ByteArray.empty
  let domain := List.finRange 256
  for x in domain do
    for y in domain do
      match execute code x y with
      | none => throw (IO.userError "F4 fell through")
      | some (.ok v) => out := (out.push 0).push (UInt8.ofNat v.val)
      | some (.error .overflow) => out := (out.push 1).push 0
      | some (.error .underflow) => out := (out.push 2).push 0
  return out

def main : IO Unit := do
  let stdout ← IO.getStdout
  for e in A1.entries do
    let some code := lower (F1.compile e.unit) | throw (IO.userError "F4 register limit")
    IO.FS.writeFile (e.unit.name ++ ".f4") (render code)
    stdout.write (← results code)
  for (name, code) in [("hoisted", hoisted), ("ordered", assemble Tests.ordered)] do
    IO.FS.writeFile (name ++ ".control") (render code)
    stdout.write (← results code)
