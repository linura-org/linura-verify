import A5Check

namespace A5
open Lean Elab Command

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let (_, rows, _, used) ← checkSource data
  let result := Json.mkObj [("entries", toJson rows.length), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A5
