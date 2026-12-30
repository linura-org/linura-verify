import A4Check

namespace A4
open Lean Elab Command

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let .ok (names, ⟨_, program⟩) := decode data | throwError "A4 invalid table"
  let result ← match ← checkImage program names (← A1.readSource "extracted.ir") with
    | .ok row => pure row
    | .error reason => throwError "A4 target: {reason}"
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A4
