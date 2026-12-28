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

/-- Resolve the binding through the same consumer-owned goal table as M0.
    A refutation or missing goal cannot be substituted for a Claims record. -/
private def resolve (packet : ProofData.Packet) (root : Name) :
    Except String (Name × Name × Name × Expr) := do
  for (key, type) in ProofReplay.goals, term in packet.terms do
    if key == root then
      unless type.isAppOfArity ``M0.Claims 3 do throw "expected a model claim"
      let args := type.getAppArgs
      let some model := args[0]!.constName? | throw "unknown model"
      let some spec := args[1]!.constName? | throw "unknown specification"
      let some witnesses := args[2]!.constName? | throw "unknown witnesses"
      return (model, spec, witnesses, ← ProofReplay.decode term)
  throw "missing model claim"

run_cmd do
  let _ ← IO.ofExcept (ModelFixtures.load (← IO.FS.readFile "arithmetic-v1.json"))
  let data ← IO.FS.readFile "proofs.json"
  let packet ← IO.ofExcept (ProofReplay.parsePacket data)
  let mut report : Array Json := #[]
  for (name, path, unit, root, alternate) in [
      (`Replay.creditBridge, "credit.rs", ``Sources.credit, `Replay.credit, `Replay.remaining),
      (`Replay.remainingBridge, "remaining.rs", ``Sources.remaining, `Replay.remaining, `Replay.credit)] do
    let raw ← IO.FS.readBinFile path
    let some source := String.fromUTF8? raw | throwError "invalid source encoding"
    unless source.toUTF8 == raw do throwError "source changed on decoding"
    let (model, spec, witnesses, proof) ← IO.ofExcept (resolve packet root)
    match ← replay name source unit model spec witnesses proof with
    | .error reason => throwError "{name}: {reason}"
    | .ok axs =>
      report := report.push (Json.mkObj [
        ("root", toJson name.toString), ("model", toJson model.toString),
        ("spec", toJson spec.toString), ("witnesses", toJson witnesses.toString),
        ("axioms", toJson (axs.map Name.toString))])
    let (_, otherSpec, otherCases, otherProof) ← IO.ofExcept (resolve packet alternate)
    for (candidate, target, formula, cases, evidence) in [
        (source ++ " ", model, spec, witnesses, proof),
        (source, ``Fixtures.badGuard, spec, witnesses, proof),
        (source, model, otherSpec, witnesses, proof),
        (source, model, spec, otherCases, proof),
        (source, model, spec, witnesses, otherProof)] do
      let .error "kernel rejected proof" ← replay `Replay.wrong candidate unit target formula cases evidence
        | throwError "source substitution did not fail in the kernel"
  IO.FS.writeFile "inventory.json" (toJson report).compress
  IO.FS.writeFile "checked.json" data

end SourceReplay
