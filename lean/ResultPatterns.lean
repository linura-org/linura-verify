import ResultKernel

open Lean

def main : IO Unit := do
  let text ← IO.FS.readFile "patterns.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := List ResultPatterns.Program)))
  IO.println (toJson (trials.map ResultPatterns.accepts)).compress
