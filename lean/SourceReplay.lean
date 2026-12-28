import SourceUnits
import ProofReplay

/- The consumer reconstructs both bridge terms locally. Definitional equality
   must justify the exact text and tree. No source proof or axiom from a worker. -/
namespace SourceReplay
open Lean Elab Command

def replay (name source unit model : Name) : CommandElabM (Except String (Array Name)) := do
  let text := mkConst source
  let program := mkConst model
  let goal := mkApp3 (mkConst ``R0.Corresponds) text (mkConst unit) program
  let refl := mkConst ``Eq.refl [Level.succ Level.zero]
  let term := mkApp5 (mkConst ``R0.bridge) text (mkConst unit) program
    (mkApp2 refl (mkConst ``String) text) (mkApp2 refl (mkConst ``M0.Program) program)
  ProofReplay.checkOne name goal term

run_cmd do
  for (name, source, unit, model) in [
      (`Replay.creditBridge, ``Sources.creditText, ``Sources.credit, ``Fixtures.creditModel),
      (`Replay.remainingBridge, ``Sources.remainingText, ``Sources.remaining, ``Fixtures.remainingModel)] do
    match ← replay name source unit model with
    | .error reason => throwError "{name}: {reason}"
    | .ok axs => IO.println s!"R0 correspondence: {name} {axs}"
  -- Changing either side independently must invalidate B.
  for (source, model) in [(``Sources.creditText, ``Fixtures.remainingModel),
                          (``Sources.remainingText, ``Fixtures.creditModel)] do
    let .error "kernel rejected proof" ← replay `Replay.wrong source ``Sources.remaining model
      | throwError "source substitution did not fail in the kernel"
  IO.FS.writeFile "bridges.checked" "credit\nremaining\n"

end SourceReplay
