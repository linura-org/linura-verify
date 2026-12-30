import F4Artifact
import A1Bridge

namespace F4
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
    let args := #[mkStrLit row.source, stack, image, f, spec]
    let goal := mkAppN (mkConst ``Certified) args
    let refl := mkApp (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String)
    let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
    let partialProof := mkApp3 (mkAppN (mkConst ``certify) args) row.proof (mkApp refl stack) yes
    let root := Name.str `Replay (name ++ "F4")
    let used ← match ← ProofReplay.checkOne root goal (mkApp partialProof (mkApp refl image)) with
      | .ok axs => pure axs
      | .error reason => throwError "F4 chain {name}: {reason}"
    let .error "kernel rejected proof" ← ProofReplay.checkOne root goal partialProof
      | throwError "F4 unbound image passed"
    entries := entries.push (Json.mkObj [("entry", toJson name), ("axioms", toJson (used.map Name.toString))])
  let .ok witness ← ProofReplay.checkOne `Replay.hoisted (mkConst ``Witness) (mkConst ``refuteHoist)
    | throwError "F4 hoisting refutation failed"
  let result := Json.mkObj [("entries", toJson entries), ("hoisted", toJson (witness.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end F4
