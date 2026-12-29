import A1Bridge

open Lean Elab Command
run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let checked ← A1.checkEntries data
  IO.FS.writeFile "inventory.json" (toJson (checked.map A1.CheckedEntry.report)).compress
  IO.FS.writeFile "checked.json" data
