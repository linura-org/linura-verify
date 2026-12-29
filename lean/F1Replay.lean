import F1Artifact
import A1Bridge

namespace F1
open Lean Elab Command

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let rows ← A1.checkEntries data
  let mut results : Array Json := #[]
  for e in A1.entries, row in rows do
    let f := mkApp (mkConst ``A1.Entry.unit) row.entry
    let spec := mkApp (mkConst ``A1.Entry.spec) row.entry
    let image := mkStrLit (← A1.readSource (e.unit.name ++ ".f1"))
    let target := mkApp (mkConst ``compile) f
    let args := #[mkStrLit row.source, image, f, spec, target]
    let goal := mkAppN (mkConst ``Certified) args
    let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) image
    let expected := mkApp3 (mkConst ``Eq [Level.succ Level.zero]) (mkConst ``String)
      (mkApp (mkConst ``artifact) target) image
    match ← ProofReplay.checkOne `Replay.image expected binding with
    | .ok _ => pure ()
    | .error reason => throwError "F1 image {e.unit.name}: {reason}"
    let bridge := mkApp (mkConst ``preserves) f
    let partialProof := mkApp2 (mkAppN (mkConst ``certify) args) row.proof binding
    let root := Name.str `Replay (e.unit.name ++ "F1")
    let axs ← match ← ProofReplay.checkOne root goal (mkApp partialProof bridge) with
      | .ok used => pure used
      | .error reason => throwError "F1 target {e.unit.name}: {reason}"
    let .error "kernel rejected proof" ← ProofReplay.checkOne root goal partialProof
      | throwError "F1 incomplete proof passed"
    results := results.push (Json.mkObj [("source", row.report), ("axioms", toJson (axs.map Name.toString))])
  -- Prove the alternative target's own contract. Separately check the
  -- attempted bridge and the two exact refutations against the source.
  let localGoal := mkApp2 (mkConst ``R0.Behavior) (mkApp (mkConst ``Executes) (mkConst ``wrapping))
    (mkConst ``wrapSpec)
  let .ok localAxs ← ProofReplay.checkOne `Replay.wrapLocal localGoal (mkConst ``wrappingCorrect)
    | throwError "F1 local wrapping proof failed"
  let source := mkConst ``Sources.credit
  let mut controls : Array Json := #[]
  for (target, witness, proof) in [(``wrapping, ``WrapWitness, ``wrapMismatch),
                                  (``hoisted, ``HoistWitness, ``hoistMismatch)] do
    let goal := mkApp2 (mkConst ``Preserves) source (mkConst target)
    let .error reason ← ProofReplay.checkOne `Replay.badBridge goal (mkApp (mkConst ``preserves) source)
      | throwError "F1 unrelated bridge passed"
    if reason != "kernel rejected proof" then throwError "unexpected F1 failure"
    let .ok axs ← ProofReplay.checkOne `Replay.witness (mkConst witness) (mkConst proof)
      | throwError "F1 counterexample failed"
    controls := controls.push (Json.mkObj [("target", toJson target.toString), ("rejection", toJson reason),
      ("axioms", toJson (axs.map Name.toString))])
  let report := Json.mkObj [("entries", toJson results), ("controls", toJson controls),
    ("wrappingAxioms", toJson (localAxs.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" data

end F1
