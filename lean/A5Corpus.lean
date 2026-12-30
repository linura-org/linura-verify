import ScalarCorpus

namespace A5

def corpus (data grids : String) : Except String (String × String) := do
  let rows ← readRows data
  let some fs := compile [] rows | throw "bad A5 code"
  let out ← compareGrid fs grids
  return (out, encodeImage (fs.map F3.exportRow))

end A5

def main : IO Unit := do
  let data ← IO.FS.readFile "expected.json"
  let (values, image) ← IO.ofExcept (A5.corpus data (← IO.FS.readFile "grids.json"))
  IO.FS.writeFile "scalar.f3" image
  IO.print values
