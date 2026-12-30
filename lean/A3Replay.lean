import A2Bridge
import A3Integration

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
  -- Carry the actual source terms into a single closed target claim. The
  -- staged module is data. No instruction or proof is read as Lean code.
  let rev := mkConst (if revision == "v1" then ``F2.Revision.first else ``F2.Revision.second)
  let bytes := mkStrLit (← A1.readSource "module.ir")
  let code := mkApp (mkConst ``F2.compiled) calls.unit
  let rendered := mkApp3 (mkConst ``F2.image) calls.unit rev code
  let imageGoal := mkApp3 (mkConst ``Eq [Level.succ Level.zero]) (mkConst ``String) rendered bytes
  let exactBytes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) bytes
  match ← ProofReplay.checkOne `Replay.moduleImage imageGoal exactBytes with
  | .ok _ => pure ()
  | .error reason => throwError "F2 image: {reason}"
  let inputs := args ++ #[rev, bytes]
  let targetGoal := mkApp (mkAppN (mkConst ``F2.Certified) inputs) code
  let partialTarget := mkAppN (mkConst ``F2.certify) (inputs ++ #[root, calls.supplied])
  let term := mkApp3 partialTarget a b exactBytes
  let used ← match ← ProofReplay.checkOne `Replay.compiled targetGoal term with
    | .ok used => pure used
    | .error reason => throwError "F2 target: {reason}"
  for bad in [root, mkApp2 partialTarget a b, mkApp3 partialTarget b a exactBytes] do
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.compiled targetGoal bad
      | throwError "F2 incomplete or miswired proof passed"
  let compiled := Json.mkObj [("root", toJson "Replay.compiled"), ("axioms", toJson (used.map Name.toString))]
  -- Check each candidate component without any assumption about its final import.
  let changed := mkStrLit (← A1.readSource "candidate.ir")
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) changed
  let fields := #[calls.text, left, right, mkStrLit finish, calls.unit, rev, changed]
  let localGoal := mkAppN (mkConst ``Integration.Locals) fields
  let parts := mkAppN (mkConst ``Integration.locals)
    (fields ++ #[binding, calls.supplied, calls.promised, a, b, creditProof])
  let localAxioms ← match ← ProofReplay.checkOne `Replay.locals localGoal parts with
    | .ok names => pure names
    | .error reason => throwError "A3 candidate: {reason}"
  let pair := args ++ #[rev, changed, bytes]
  let comparison := mkAppN (mkConst ``Integration.Comparison) pair
  let complete := mkAppN (mkConst ``Integration.compare) (pair ++ #[parts, term])
  let integrationAxioms ← match ← ProofReplay.checkOne `Replay.integration comparison complete with
    | .ok names => pure names
    | .error reason => throwError "A3 comparison: {reason}"
  let swapped := mkAppN (mkConst ``Integration.Comparison) (args ++ #[rev, bytes, changed])
  let falseEdge := mkApp2 (mkConst ``Refines) (mkApp (mkConst ``totalContract) (mkConst ``A2.v1))
    (mkConst ``exactSum)
  for (wanted, bad) in [(comparison, parts), (comparison, term), (swapped, complete), (falseEdge, edge)] do
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.integration wanted bad
      | throwError "A3 incomplete comparison passed"
  let integration := Json.mkObj [("root", toJson "Replay.integration"), ("localRoot", toJson "Replay.locals"),
    ("provider", toJson provider), ("revision", toJson revision),
    ("witness", toJson Integration.sample.values),
    ("localAxioms", toJson (localAxioms.map Name.toString)),
    ("axioms", toJson (integrationAxioms.map Name.toString))]
  let result := Json.mkObj [("source", report), ("target", compiled), ("integration", integration)]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A3
