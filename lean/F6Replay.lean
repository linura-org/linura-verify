import F6Use
import ProofReplay

namespace F6
open Lean

private def file (name : String) : Elab.Command.CommandElabM Bytes := do
  let data ← IO.FS.readBinFile name
  unless 0 < data.size && data.size ≤ 32 do throwError "bad F6 size"
  return data.data.toList.map UInt8.toFin

private def refl (a b : Expr) := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) a b

run_cmd do
  let request ← IO.FS.readFile "proofs.json"
  let changed := request == "\"F6/refute\""
  unless changed || request == "\"F6/check\"" do throwError "unknown F6 goal"
  let mut findings := #[]
  for (name, k, symbol) in [("add", F1.Op.add, ``F1.Op.add), ("sub", F1.Op.sub, ``F1.Op.sub),
                            ("wrap", F1.Op.wrap, ``F1.Op.wrap)] do
    let source ← file (name ++ ".f5")
    let image ← file (name ++ ".x64")
    unless (F5.decode source).isSome do throwError "invalid F5 input {name}"
    unless (decode image).isSome do throwError "invalid F6 input {name}"
    -- Construct the proof independently of the files. A previously valid
    -- theorem cannot type-check at a substituted literal source or image.
    let some input := F5.encode (parent k) | throwError "invalid F6 parent"
    let output := encode (code k (if changed then .clearSaved else .clearScratch))
    let proof := mkAppN (mkConst (if changed then ``refute else ``certify))
      #[mkConst symbol, toExpr input, toExpr output,
        refl (toTypeExpr (Option Bytes)) (toExpr (some input)), refl (toTypeExpr Bytes) (toExpr output)]
    let goal := mkApp3 (mkConst (if changed then ``Counterexample else ``Certified))
      (mkConst symbol) (toExpr source) (toExpr image)
    let used ← match ← ProofReplay.checkOne (Name.str `Replay (name ++ "F6")) goal proof with
      | .ok axs => pure axs
      | .error reason => throwError "F6 chain {name}: {reason}"
    let used ← if changed then pure used else do
      let useGoal := mkApp2 (mkConst ``Use.Guarantee) (toExpr source) (toExpr image)
      let useProof := mkApp4 (mkConst ``Use.guarded) (mkConst symbol) (toExpr source) (toExpr image) proof
      match ← ProofReplay.checkOne (Name.str `Replay (name ++ "Use")) useGoal useProof with
      | .ok axs => pure (used ++ axs).toList.eraseDups.toArray
      | .error reason => throwError "F6 use {name}: {reason}"
    let some result := execute image (sample 6 2) | throwError "missing F6 sample"
    findings := findings.push (Json.mkObj [("entry", toJson name),
      ("finding", toJson (if changed then "refuted" else "preserved")),
      ("source", toJson (source.map Fin.val)), ("image", toJson (image.map Fin.val)),
      ("sample", toJson [result.al.val, result.dl.val, result.saved.bl.val]),
      ("axioms", toJson (used.map Name.toString))])
  IO.FS.writeFile "inventory.json" (toJson findings).compress
  IO.FS.writeFile "checked.json" request

end F6
