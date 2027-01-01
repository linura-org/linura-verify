import MeterTarget
import ProofReplay

namespace MeterTargetReplay
open Lean

private def source (name : String) : Elab.Command.CommandElabM Expr := do
  let raw ← IO.FS.readBinFile name
  let some text := String.fromUTF8? raw | throwError "bad E2 encoding"
  unless 0 < raw.size && raw.size ≤ 4096 && text.toUTF8 == raw do throwError "bad E2 source"
  return mkStrLit text

private def image (name : String) : Elab.Command.CommandElabM Expr := do
  let raw ← IO.FS.readBinFile name
  unless 0 < raw.size && raw.size ≤ 32 do throwError "bad E2 image"
  return toExpr (raw.data.toList.map UInt8.toFin)

run_cmd do
  let request ← IO.FS.readFile "proofs.json"
  unless request == "\"E2/meter\"" do throwError "unknown E2 goal"
  let goal := mkAppN (mkConst ``MeterTarget.Guarantee)
    #[← source "device.rs", ← source "credit.rs", ← source "remaining.rs",
      ← image "add.f5", ← image "sub.f5", ← image "add.x64", ← image "sub.x64"]
  let used ← match ← ProofReplay.checkOne `Replay.meterTarget goal (mkConst ``MeterTarget.approved) with
    | .ok axs => pure axs
    | .error reason => throwError "E2 composition: {reason}"
  let report := Json.mkObj [("root", toJson "Replay.meterTarget"), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" request

end MeterTargetReplay
