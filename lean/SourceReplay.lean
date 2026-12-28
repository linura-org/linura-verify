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
  -- A model theorem alone cannot supply source progress or preservation.
  let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.noBridge goal proof
    | return .error "model proof was not rejected at source scope"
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

/-- Check additional consumer clauses against the exact specification used
    in Verified. Its returns field supplies the link to source execution. -/
private def clause (spec : Name) (x y z : Nat) : CommandElabM (Except String (Array Name)) := do
  let nat := mkConst ``Nat
  let value := mkApp2 (mkConst spec) (mkRawNatLit x) (mkRawNatLit y)
  let level := [Level.succ Level.zero]
  let goal := mkApp3 (mkConst ``Eq level) nat value (mkRawNatLit z)
  let proof := mkApp2 (mkConst ``Eq.refl level) nat value
  ProofReplay.checkOne `Replay.clause goal proof

private def checkCases (requirements : Json) (key : String) (spec : Name) :
    CommandElabM Json := do
  let rows ← IO.ofExcept (requirements.getObjVal? key >>= Json.getArr?)
  if rows.isEmpty || rows.size > 16 then throwError "wrong clause count"
  let mut checkedRows : Array Json := #[]
  for row in rows do
    let values ← IO.ofExcept (fromJson? (α := Array Nat) row)
    let [x, y, z] := values.toList | throwError "expected an input pair and result"
    if x > 255 || y > 255 || z > 255 then throwError "expected bytes"
    let .ok #[] ← clause spec x y z | throwError "unproved {key} clause at ({x}, {y})"
    let .error "kernel rejected proof" ← clause spec x y ((z + 1) % 256)
      | throwError "incorrect result passed"
    checkedRows := checkedRows.push (toJson values)
  return toJson checkedRows

run_cmd do
  let _ ← IO.ofExcept (ModelFixtures.load (← IO.FS.readFile "arithmetic-v1.json"))
  let data ← IO.FS.readFile "proofs.json"
  let packet ← IO.ofExcept (ProofReplay.parsePacket data)
  let requirements ← IO.ofExcept (Json.parse (← IO.FS.readFile "source-cases.json"))
  -- Only Q14 requests a subset. The public consumer requires both roots.
  let selection ← IO.ofExcept (Json.parse (← IO.FS.readFile "selection.json") >>=
    (fromJson? (α := Array String)))
  let mut report : Array Json := #[]
  for (name, path, unit, root, alternate) in [
      (`Replay.creditBridge, "credit.rs", ``Sources.credit, `Replay.credit, `Replay.remaining),
      (`Replay.remainingBridge, "remaining.rs", ``Sources.remaining, `Replay.remaining, `Replay.credit)] do
    unless selection.contains path do continue
    let raw ← IO.FS.readBinFile path
    let some source := String.fromUTF8? raw | throwError "invalid source encoding"
    unless source.toUTF8 == raw do throwError "source changed on decoding"
    let (model, spec, witnesses, proof) ← IO.ofExcept (resolve packet root)
    match ← replay name source unit model spec witnesses proof with
    | .error reason => throwError "{name}: {reason}"
    | .ok axs =>
      let .str _ key := spec | throwError "invalid formula name"
      let clauses ← checkCases requirements key spec
      report := report.push (Json.mkObj [
        ("root", toJson name.toString), ("model", toJson model.toString),
        ("spec", toJson spec.toString), ("witnesses", toJson witnesses.toString),
        ("axioms", toJson (axs.map Name.toString)), ("cases", clauses)])
    let (_, otherSpec, otherCases, otherProof) ← IO.ofExcept (resolve packet alternate)
    for (candidate, target, formula, cases, evidence) in [
        (source ++ " ", model, spec, witnesses, proof),
        (source, ``Fixtures.badGuard, spec, witnesses, proof),
        (source, model, otherSpec, witnesses, proof),
        (source, model, spec, otherCases, proof),
        (source, model, spec, witnesses, otherProof)] do
      let .error "kernel rejected proof" ← replay `Replay.wrong candidate unit target formula cases evidence
        | throwError "source substitution did not fail in the kernel"
  if report.isEmpty || report.size != selection.size then throwError "invalid source selection"
  IO.FS.writeFile "inventory.json" (toJson report).compress
  IO.FS.writeFile "checked.json" data

end SourceReplay
