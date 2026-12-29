import A2Bridge
import A3Distance

namespace A3
open Lean Elab Command

run_cmd do
  let request ← IO.ofExcept (Json.parse (← IO.FS.readFile "selection.json"))
  let provider ← IO.ofExcept (request.getObjVal? "provider" >>= Json.getStr?)
  let revision ← IO.ofExcept (request.getObjVal? "revision" >>= Json.getStr?)
  let data ← IO.FS.readFile "proofs.json"
  let nodes ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array (Array ProofData.Node))))
  unless (toJson nodes).compress == data do throwError "noncanonical A3 packet"
  let [providerNodes, creditNodes] := nodes.toList | throwError "wrong A3 proof count"
  let calls ← A2.checkCalls provider revision #["available", "shortfall"]
    (← IO.ofExcept (ProofReplay.decode providerNodes))
  let [(left, a), (right, b)] := calls.callers.toList | throwError "incomplete A3 callers"
  let finish ← A1.readSource "credit.rs"
  let .ok (creditAxioms, creditProof) ← A1.projectEntry `Replay.finish (mkConst ``A1.creditEntry) finish
      (← IO.ofExcept (ProofReplay.decode creditNodes))
    | throwError "A3 credit proof failed"
  let top := mkStrLit (← A1.readSource "distance.rs")
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) top
  let args := #[top, calls.text, left, right, mkStrLit finish, calls.unit]
  let goal := mkAppN (mkConst ``A3.System) args
  let applyRoot := fun x y =>
    mkAppN (mkConst ``A3.assemble) (args ++ #[binding, calls.promised, x, y, creditProof])
  let partialRoot := applyRoot a b
  let routesProof := mkConst ``routes
  let edge := mkConst ``creditRefines
  let root := mkApp2 partialRoot edge routesProof
  let .ok axs ← ProofReplay.checkOne `Replay.distance goal root
    | throwError "A3 system proof failed"
  -- Keep every local result intact. No incomplete or miswired assembly
  -- may inhabit the very same external theorem.
  for bad in [partialRoot, mkApp partialRoot edge, mkApp2 partialRoot routesProof edge,
              mkApp2 (applyRoot a a) edge routesProof, mkApp2 (applyRoot b a) edge routesProof] do
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.distance goal bad
      | throwError "A3 broken composition passed"
  let report := Json.mkObj [("calls", calls.report), ("root", toJson "Replay.distance"),
    ("creditAxioms", toJson (creditAxioms.map Name.toString)), ("axioms", toJson (axs.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" data

end A3
