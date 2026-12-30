import F5
import A1Bridge

namespace F5
open Lean

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let rows ← A1.checkEntries data
  let mut entries : Array Json := #[]
  for e in A1.entries, row in rows do
    let name := e.unit.name
    let f := mkApp (mkConst ``A1.Entry.unit) row.entry
    let spec := mkApp (mkConst ``A1.Entry.spec) row.entry
    let stack := mkStrLit (← A1.readSource (name ++ ".f1"))
    let image := mkStrLit (← A1.readSource (name ++ ".f4"))
    let raw ← IO.FS.readBinFile (name ++ ".f5")
    unless raw.size ≤ 5 + 4 * 65535 do throwError "oversize F5 image {name}"
    let bytes : Bytes := raw.data.toList.map UInt8.toFin
    let some code := decode bytes | throwError "invalid F5 image {name}"
    let args := #[mkStrLit row.source, stack, image, f, spec]
    let refl := mkApp (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String)
    let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
    let prior := mkApp4 (mkAppN (mkConst ``F4.certify) args) row.proof (mkApp refl stack) yes (mkApp refl image)
    let packet := toExpr bytes
    let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (toTypeExpr (Option Bytes)) (toExpr (some bytes))
    let goal := mkApp (mkAppN (mkConst ``Certified) args) packet
    let proof := mkApp3 (mkAppN (mkConst ``certify) args) packet prior binding
    let root := Name.str `Replay (name ++ "F5")
    let used ← match ← ProofReplay.checkOne root goal proof with
      | .ok axs => pure axs
      | .error reason => throwError "F5 chain {name}: {reason}"
    let .error "kernel rejected proof" ← ProofReplay.checkOne root goal prior
      | throwError "F5 unbound bytes passed"
    unless mkStrLit (F4.render code) == image do throwError "F5 decoding changed image {name}"
    entries := entries.push (Json.mkObj [("entry", toJson name), ("index", toJson entries.size),
      ("axioms", toJson (used.map Name.toString))])
  IO.FS.writeFile "inventory.json" (toJson entries).compress
  IO.FS.writeFile "checked.json" data

end F5
