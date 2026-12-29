import A4
import Init.Data.List.FinRange

def main : IO Unit := do
  let (names, ⟨m, table⟩) ← IO.ofExcept (A4.decode (← IO.FS.readFile "proofs.json"))
  IO.FS.writeFile "extracted.ir" (A4.image table names)
  let lookup := F2.run (F2.compile table)
  let domain := List.finRange 256
  let mut bytes := ByteArray.empty
  for i in List.finRange m do
    let entry := lookup i
    for x in domain do
      for y in domain do
        let .ok v := entry x y | throw (IO.userError "fault in reviewed A4 corpus")
        bytes := bytes.push (UInt8.ofNat v.val)
  (← IO.getStdout).write bytes
