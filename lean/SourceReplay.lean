import SourceUnits
import ProofReplay

/- The consumer reconstructs both bridge terms locally. Definitional equality
   must justify the exact text and tree. No source proof or axiom from a worker. -/
namespace SourceReplay
open Lean Elab Command

def replay (name : Name) (source : String) (unit model : Name) :
    CommandElabM (Except String (Array Name)) := do
  let text := mkStrLit source
  let program := mkConst model
  let goal := mkApp3 (mkConst ``R0.Corresponds) text (mkConst unit) program
  let refl := mkConst ``Eq.refl [Level.succ Level.zero]
  let term := mkApp5 (mkConst ``R0.bridge) text (mkConst unit) program
    (mkApp2 refl (mkConst ``String) text) (mkApp2 refl (mkConst ``M0.Program) program)
  ProofReplay.checkOne name goal term

run_cmd do
  for (name, path, unit, model) in [
      (`Replay.creditBridge, "credit.rs", ``Sources.credit, ``Fixtures.creditModel),
      (`Replay.remainingBridge, "remaining.rs", ``Sources.remaining, ``Fixtures.remainingModel)] do
    let raw ← IO.FS.readBinFile path
    let some source := String.fromUTF8? raw | throwError "invalid source encoding"
    unless source.toUTF8 == raw do throwError "source changed on decoding"
    match ← replay name source unit model with
    | .error reason => throwError "{name}: {reason}"
    | .ok axs => IO.println s!"R0 correspondence: {name} {axs}"
    -- Even a whitespace-only edit changes the statement. A different
    -- model must fail even under the original source bytes.
    for (candidate, target) in [(source ++ " ", model), (source, ``Fixtures.badGuard)] do
      let .error "kernel rejected proof" ← replay `Replay.wrong candidate unit target
        | throwError "source substitution did not fail in the kernel"
  IO.FS.writeFile "bridges.checked" "credit\nremaining\n"

end SourceReplay
