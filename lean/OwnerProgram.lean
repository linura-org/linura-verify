import OwnerKernel

open Lean

def main : IO Unit := do
  let data ← IO.FS.readFile "owner-programs.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List OwnerProgram.Program)))
  IO.println (toJson (trials.map OwnerProgram.accepts)).compress
