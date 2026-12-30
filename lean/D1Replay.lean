import A5Check
import D1

namespace D1
open Lean Elab Command A5

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let .ok bounds := Json.parse data >>= (fromJson? (α := Limits)) | throwError "bad D1 bounds"
  unless (toJson bounds).compress ++ "\n" == data do throwError "noncanonical D1 bounds"
  let (wanted, rows, proof, _) ← checkSource (← IO.FS.readFile "expected.json")
  let .ok image := readImage (← IO.FS.readFile "scalar.f3") | throwError "invalid F3 encoding"
  let target := toExpr image
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Program) target
  let lowered := mkApp4 (mkConst ``F3.certify) (toExpr rows) target proof binding
  let table := toExpr bounds
  let agreement := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Limits) table
  let goal := mkApp3 (mkConst ``D1.Certified) (toExpr wanted) target table
  let complete := mkApp5 (mkConst ``D1.certify) (toExpr rows) target table lowered agreement
  let used ← match ← ProofReplay.checkOne `Replay.resources goal complete with
    | .ok axs => pure axs
    | .error reason => throwError "D1 resources: {reason}"
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.resources goal lowered
    | throwError "lowering alone discharged D1"
  let result := Json.mkObj [("bounds", toJson bounds), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end D1
