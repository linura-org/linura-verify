import A5Check
import D4

namespace D4
open Lean

-- Reconstruct the D2 certificate from source, image and claimed peaks.
-- Neither the Python inventory nor a preceding worker is a proof input.
run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let .ok packet := Json.parse data >>= (fromJson? (α := Packet))
    | throwError "bad D4 packet"
  unless (toJson packet).compress ++ "\n" == data do throwError "noncanonical D4 packet"
  let (wanted, rows, proof, _) ← A5.checkSource (← IO.FS.readFile "expected.json")
  let image ← IO.ofExcept (A5.readImage (← IO.FS.readFile "scalar.f3"))
  let refl := fun t x => mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) t x
  let source := toExpr rows
  let target := toExpr image
  let lowered := mkApp4 (mkConst ``F3.certify) source target proof (refl (mkConst ``A5.Program) target)
  let peaks := toExpr packet.2.1
  let live := mkApp5 (mkConst ``D2.certify) source target peaks lowered (refl (mkConst ``D1.Limits) peaks)
  let table := toExpr packet
  let goal := mkApp3 (mkConst ``Certified) (toExpr wanted) target table
  let complete := mkApp6 (mkConst ``certify) source target table live (refl (mkConst ``Packet) table)
    (refl (mkConst ``Bool) (mkConst ``Bool.true))
  let used ← match ← ProofReplay.checkOne `Replay.arena goal complete with
    | .ok axs => pure axs
    | .error reason => throwError "D4 resources: {reason}"
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.arena goal live
    | throwError "D2 alone discharged D4"
  let report := Json.mkObj [("bounds", toJson packet), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" data

end D4
