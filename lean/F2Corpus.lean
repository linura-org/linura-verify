import F2Artifact
import Init.Data.List.FinRange

def main : IO Unit := do
  let mut bytes := ByteArray.empty
  let domain := List.finRange 256
  for f in [Sources.remaining, A2.strictUnit] do
    let code := F2.compile (F2.graph f)
    for rev in [F2.Revision.first, F2.Revision.second] do
      IO.FS.writeFile (f.name ++ "-" ++ rev.label ++ ".f2") (F2.image f rev code)
    let table := F2.run code
    for i in ([1, 2, 4] : List (Fin 5)) do
      let entry := table i
      for x in domain do
        for y in domain do
          let .ok v := entry x y | throw (IO.userError "F2 call fault")
          bytes := bytes.push (UInt8.ofNat v.val)
  (← IO.getStdout).write bytes
