import F1Artifact
import A1Entries
import Init.Data.List.FinRange

def main : IO Unit := do
  let mut bytes := ByteArray.empty
  let domain := List.finRange 256
  for e in A1.entries do
    let code := F1.compile e.unit
    IO.FS.writeFile (e.unit.name ++ ".f1") (F1.artifact code)
    for x in domain do
      for y in domain do
        let .ok v := F1.run code x y | throw (IO.userError "F1 target fault")
        bytes := bytes.push (UInt8.ofNat v.val)
  (← IO.getStdout).write bytes
