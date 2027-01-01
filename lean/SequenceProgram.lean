import SequenceKernel

open Lean

def main : IO Unit := do
  let data ← IO.FS.readFile "sequence-programs.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List SequenceProgram.Program)))
  IO.println (toJson (trials.map SequenceProgram.accepts)).compress
