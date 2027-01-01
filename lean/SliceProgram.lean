import SliceKernel

open Lean

def main : IO Unit := do
  let data ← IO.FS.readFile "slice.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List SliceProgram.Program)))
  IO.println (toJson (trials.map fun p => SliceProgram.agrees p SliceProgram.field)).compress
