import A6Codec
import ScalarCorpus

def main : IO Unit := do
  let rows ← IO.ofExcept (A6.readRows (← IO.FS.readFile "expected.json"))
  let some fs := A6.compile [] rows | throw (IO.userError "bad A6 code")
  let values ← IO.ofExcept (A5.compareGrid (fs.map A6.link) (← IO.FS.readFile "grids.json"))
  IO.print values
