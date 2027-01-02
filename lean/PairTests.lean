import PairProgram
open Lean

def main : IO Unit := do
  let text ← IO.FS.readFile "pair-programs.json"
  let batch ← IO.ofExcept (Json.parse text >>= (fromJson? (α := PairProgram.Trials)))
  unless batch.rust.length == 9 && batch.combinations.length == 128 && batch.cases.length == 2278 do
    throw (IO.userError "incomplete mutable pair inventory")
  let decisions := (batch.rust ++ batch.combinations).map PairProgram.accepts
  let outcomes := batch.cases.map fun i => batch.rust.map (PairProgram.outcome i)
  IO.println (toJson (decisions, outcomes)).compress
