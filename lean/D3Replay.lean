import A6Codec
import A5Codec
import D3
import ProofReplay

namespace D3
open Lean

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let value ← IO.ofExcept (Json.parse data)
  let program ← IO.ofExcept (value.getObjVal? "program")
  let table ← IO.ofExcept (value.getObjValAs? Table "bounds")
  let packet := Json.mkObj [("bounds", toJson table), ("program", program)]
  unless packet.compress ++ "\n" == data do throwError "noncanonical D3 packet"
  let rows ← IO.ofExcept (A6.readRows program.compress)
  let wanted ← IO.ofExcept (A6.readRows (← IO.FS.readFile "expected.json"))
  let image ← IO.ofExcept (A5.readImage (← IO.FS.readFile "guarded.f3"))
  let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let source := mkApp2 (mkConst ``A6.certify) (toExpr rows) yes
  let goal := mkApp3 (mkConst ``Certified) (toExpr wanted) (toExpr image) (toExpr table)
  let agreement := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero])
    (toTypeExpr (A5.Program × Table)) (toExpr (image, table))
  let proof := mkApp5 (mkConst ``certify) (toExpr rows) (toExpr image) (toExpr table) source agreement
  let used ← match ← ProofReplay.checkOne `Replay.guardedBounds goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "D3 resources: {reason}"
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.guardedBounds goal source
    | throwError "guarded lowering alone discharged D3"
  let report := Json.mkObj [("bounds", toJson table), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" data

end D3
