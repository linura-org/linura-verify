import BufferKernel

open Lean

def main : IO Unit := do
  let data ← IO.FS.readFile "buffer-programs.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List BufferProgram.Program)))
  IO.println (toJson (trials.map BufferProgram.accepts)).compress
