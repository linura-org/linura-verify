import A6Codec
import ProofReplay

namespace A6
open Lean Elab Command

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let wanted ← IO.ofExcept (readRows (← IO.FS.readFile "expected.json"))
  let rows ← IO.ofExcept (readRows data)
  let goal := mkApp (mkConst ``Certified) (toExpr wanted)
  let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let proof := mkApp2 (mkConst ``certify) (toExpr rows) yes
  let used ← match ← ProofReplay.checkOne `Replay.guarded goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "A6 table: {reason}"
  let result := Json.mkObj [("entries", toJson rows.length), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A6
