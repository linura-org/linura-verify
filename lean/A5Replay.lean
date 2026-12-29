import A5Check

namespace A5
open Lean Elab Command

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let (wanted, rows, proof, used) ← checkSource data
  -- Check the actual source term again inside the target theorem. No
  -- declaration from the first environment survives into this check.
  let imageData ← IO.FS.readFile "scalar.f3"
  let .ok image := readImage imageData | throwError "invalid F3 encoding"
  let target := toExpr image
  let expected := mkApp2 (mkConst ``F3.Certified) (toExpr wanted) target
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Program) target
  let complete := mkApp4 (mkConst ``F3.certify) (toExpr rows) target proof binding
  let lowered ← match ← ProofReplay.checkOne `Replay.lowered expected complete with
    | .ok axs => pure axs
    | .error reason => throwError "F3 target: {reason}"
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.lowered expected proof
    | throwError "source alone discharged F3"
  let result := Json.mkObj [("entries", toJson rows.length), ("axioms", toJson (used.map Name.toString)),
    ("target", toJson (lowered.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A5
