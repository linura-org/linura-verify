import ModelFixtures
import SourceUnits
import SourceClaims
import ProofReplay

namespace SourceReplay
open Lean Elab Command

/-- Definitional equality must justify both the exact spelling and the
    lowered tree. The checked input term supplies all five M0 obligations. -/
def replay (name : Name) (source : String) (unit model spec witnesses : Name)
    (proof : Expr) : CommandElabM (Except String (Array Name)) := do
  let text := mkStrLit source
  let program := mkConst model
  let refl := mkConst ``Eq.refl [Level.succ Level.zero]
  let mapping := mkApp5 (mkConst ``R0.bridge) text (mkConst unit) program
    (mkApp2 refl (mkConst ``String) text) (mkApp2 refl (mkConst ``M0.Program) program)
  let args := #[text, mkConst unit, program, mkConst spec, mkConst witnesses]
  let goal := mkAppN (mkConst ``R0.Verified) args
  let term := mkApp2 (mkAppN (mkConst ``R0.compose) args) mapping proof
  ProofReplay.checkOne name goal term

run_cmd do
  let _ ← IO.ofExcept (ModelFixtures.load (← IO.FS.readFile "arithmetic-v1.json"))
  let data ← IO.FS.readFile "proofs.json"
  let packet : ProofData.Packet ← IO.ofExcept (Json.parse data >>= fromJson?)
  unless packet.format == ProofData.version && packet.terms.size == ProofReplay.goals.size &&
      (toJson packet).compress == data do throwError "wrong M0 packet"
  let mut report : Array String := #[]
  for (name, path, unit, model, spec, witnesses, index) in [
      (`Replay.creditBridge, "credit.rs", ``Sources.credit, ``Fixtures.creditModel,
        ``Fixtures.credit, ``Fixtures.creditCases, 0),
      (`Replay.remainingBridge, "remaining.rs", ``Sources.remaining, ``Fixtures.remainingModel,
        ``Fixtures.remaining, ``Fixtures.remainingCases, 1)] do
    let raw ← IO.FS.readBinFile path
    let some source := String.fromUTF8? raw | throwError "invalid source encoding"
    unless source.toUTF8 == raw do throwError "source changed on decoding"
    let proof ← IO.ofExcept (ProofReplay.decode packet.terms[index]!)
    match ← replay name source unit model spec witnesses proof with
    | .error reason => throwError "{name}: {reason}"
    | .ok axs => report := report.push s!"{name} {axs}"
    let other ← IO.ofExcept (ProofReplay.decode packet.terms[1 - index]!)
    for (candidate, target, evidence) in [(source ++ " ", model, proof),
        (source, ``Fixtures.badGuard, proof), (source, model, other)] do
      let .error "kernel rejected proof" ← replay `Replay.wrong candidate unit target spec witnesses evidence
        | throwError "source substitution did not fail in the kernel"
  IO.FS.writeFile "inventory.json" (toJson report).compress
  IO.FS.writeFile "checked.json" data

end SourceReplay
