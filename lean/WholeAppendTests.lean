import WholeAppend

open Lean

structure Programs where
  buffers : List BufferProgram.Program
  callers : List WholeAppend.Caller
  deriving FromJson

def main : IO Unit := do
  let data ← IO.FS.readFile "append.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Programs)))
  let matrix := trials.buffers.map fun b => trials.callers.map (WholeAppend.accepts b)
  IO.println (toJson matrix).compress
