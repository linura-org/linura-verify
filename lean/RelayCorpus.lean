import RelayGraph
import Init.Data.List.FinRange

open A3.Relay F2

def main : IO Unit := do
  let mut bytes := ByteArray.empty
  let domain := List.finRange 256
  let tables : List (String × Source 6 × List (Fin 6)) :=
    [("original", graph 2 0, [3,4,5]), ("alternate", graph 2 1, [5]), ("broken", candidate, [4,5])]
  for (name, g, slots) in tables do
    IO.FS.writeFile (name ++ ".relay") (image g)
    let table := run (compile g)
    for slot in slots do
      let f := table slot
      for x in domain do
        for y in domain do
          let .ok v := f x y | throw (IO.userError "unexpected relay fault")
          bytes := bytes.push (UInt8.ofNat v.val)
  (← IO.getStdout).write bytes
