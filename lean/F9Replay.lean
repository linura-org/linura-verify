import GatherLaunch
import ProofReplay

namespace F9Replay
open Lean F6

private def file (name : String) : Elab.Command.CommandElabM Bytes := do
  let data ← IO.FS.readBinFile name
  unless 0 < data.size && data.size ≤ 32 do throwError "bad F9 size"
  return data.data.toList.map UInt8.toFin

private def refl (a b : Expr) := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) a b

private def certificate (k : Name) (prior image : Bytes) : Expr :=
  mkAppN (mkConst ``certify)
    #[mkConst k, toExpr prior, toExpr image, refl (toTypeExpr (Option Bytes)) (toExpr (some prior)),
      refl (toTypeExpr Bytes) (toExpr image)]

run_cmd do
  let request ← IO.FS.readFile "proofs.json"
  unless request == "\"F9/gather\"" do throwError "unknown F9 goal"
  let raw ← IO.FS.readBinFile "mix.rs"
  let some text := String.fromUTF8? raw | throwError "invalid F9 spelling"
  unless raw.size ≤ 4096 && text.toUTF8 == raw do throwError "bad F9 source"
  let caller ← IO.FS.readBinFile "stencil.rs"
  let some stencil := String.fromUTF8? caller | throwError "invalid F9 caller spelling"
  unless caller.size ≤ 4096 && stencil.toUTF8 == caller do throwError "bad F9 caller"
  let args := #[mkStrLit text, mkStrLit stencil, toExpr (← file "add.f5"), toExpr (← file "wrap.f5"),
                toExpr (← file "add.x64"), toExpr (← file "wrap.x64")]
  let goal := mkAppN (mkConst ``F9.Launch.Guarantee) args
  -- The proof is built from the approved lowering alone. The goal is built
  -- independently from the submitted Rust text, F5 artifacts and F6 images.
  let some add := F5.encode (parent .add) | throwError "missing add parent"
  let some wrap := F5.encode (parent .wrap) | throwError "missing wrap parent"
  let ai := encode (code .add .clearScratch)
  let wi := encode (code .wrap .clearScratch)
  let proof := mkAppN (mkConst ``F9.Launch.compose)
    #[toExpr add, toExpr wrap, toExpr ai, toExpr wi,
      certificate ``F1.Op.add add ai, certificate ``F1.Op.wrap wrap wi]
  let used ← match ← ProofReplay.checkOne `Replay.gather goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "F9 composition: {reason}"
  let report := Json.mkObj [("root", toJson "Replay.gather"),
    ("axioms", toJson (used.map Name.toString)), ("sourceBytes", toJson raw.size),
    ("callerBytes", toJson caller.size)]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" request

end F9Replay
