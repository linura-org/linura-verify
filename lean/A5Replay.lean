import A5Codec
import ProofReplay

namespace A5
open Lean Elab Command

-- Only data literals enter the kernel. The goal belongs to the consumer.
run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let wanted ← IO.ofExcept (readRows (← IO.FS.readFile "expected.json"))
  let rows ← IO.ofExcept (readRows data)
  let goal := mkApp (mkConst ``Certified) (toExpr wanted)
  let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let proof := mkApp2 (mkConst ``certify) (toExpr rows) yes
  let used ← match ← ProofReplay.checkOne `Replay.scalar goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "A5 table: {reason}"
  let result := Json.mkObj [("entries", toJson rows.length), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A5
