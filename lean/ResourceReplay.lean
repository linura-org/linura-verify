import A5Check
import D1

namespace ResourceReplay
open Lean Elab Command A5 D1

/-- The caller fixes both declarations before any candidate bytes are read. -/
def check (label : String) (claim introRule : Name) : CommandElabM Unit := do
  let data ← IO.FS.readFile "proofs.json"
  let .ok bounds := Json.parse data >>= (fromJson? (α := Limits)) | throwError "bad {label} bounds"
  unless (toJson bounds).compress ++ "\n" == data do throwError "noncanonical {label} bounds"
  let (wanted, rows, proof, _) ← checkSource (← IO.FS.readFile "expected.json")
  let .ok image := readImage (← IO.FS.readFile "scalar.f3") | throwError "invalid F3 encoding"
  let target := toExpr image
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Program) target
  let lowered := mkApp4 (mkConst ``F3.certify) (toExpr rows) target proof binding
  let table := toExpr bounds
  let agreement := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Limits) table
  let goal := mkApp3 (mkConst claim) (toExpr wanted) target table
  let complete := mkApp5 (mkConst introRule) (toExpr rows) target table lowered agreement
  let used ← match ← ProofReplay.checkOne `Replay.resources goal complete with
    | .ok axs => pure axs
    | .error reason => throwError "{label} resources: {reason}"
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.resources goal lowered
    | throwError "lowering alone discharged {label}"
  let result := Json.mkObj [("bounds", toJson bounds), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end ResourceReplay
