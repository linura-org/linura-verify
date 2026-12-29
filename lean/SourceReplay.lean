import ModelFixtures
import SourceUnits
import SourceBridge

namespace SourceReplay
open Lean Elab Command

/-- S0.1 goals written at the caller boundary, independent of the model
    goal table. A change to a named formula must still meet this reading. -/
def creditGoal (text : String) : Prop :=
  R0.Guarantee text Sources.credit (fun used amount => min 255 (used + amount))

def remainingGoal (text : String) : Prop :=
  R0.Guarantee text Sources.remaining (fun balance debit => balance - debit)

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
  for (name, expected, path, unit, root, alternate) in [
      (`Replay.creditBridge, ``creditGoal, "credit.rs", ``Sources.credit, `Replay.credit, `Replay.remaining),
      (`Replay.remainingBridge, ``remainingGoal, "remaining.rs", ``Sources.remaining, `Replay.remaining, `Replay.credit)] do
    unless selection.contains path do continue
    let raw ← IO.FS.readBinFile path
    let some source := String.fromUTF8? raw | throwError "invalid source encoding"
    unless source.toUTF8 == raw do throwError "source changed on decoding"
    let (model, spec, witnesses, proof) ← IO.ofExcept (resolve packet root)
    let replay := fun (key : Name) (text : String) (target formula cases : Name) (term goal : Expr) =>
      composeProof key text (mkConst unit) (mkConst target) (mkConst formula) (mkConst cases) term goal
    let goal := mkApp (mkConst expected) (mkStrLit source)
    match ← replay name source model spec witnesses proof goal with
    | .error reason => throwError "{name}: {reason}"
    | .ok axs =>
      let .str _ key := spec | throwError "invalid formula name"
      let clauses ← checkCases requirements key spec
      report := report.push (Json.mkObj [
        ("root", toJson name.toString), ("model", toJson model.toString),
        ("spec", toJson spec.toString), ("witnesses", toJson witnesses.toString),
        ("axioms", toJson (axs.map Name.toString)), ("cases", clauses)])
    let (_, otherSpec, otherCases, otherProof) ← IO.ofExcept (resolve packet alternate)
    -- Leave all six obligations intact. Only the caller's formula changes.
    let wrong := mkApp3 (mkConst ``R0.Guarantee) (mkStrLit source) (mkConst unit) (mkConst otherSpec)
    let .error "caller guarantee: kernel rejected proof" ←
        replay name source model spec witnesses proof wrong
      | throwError "caller substitution did not fail at the external goal"
    for (candidate, target, formula, cases, evidence) in [
        (source ++ " ", model, spec, witnesses, proof),
        (source, ``Fixtures.badGuard, spec, witnesses, proof),
        (source, model, otherSpec, witnesses, proof),
        (source, model, spec, otherCases, proof),
        (source, model, spec, witnesses, otherProof)] do
      let .error "kernel rejected proof" ← replay `Replay.wrong candidate target formula cases evidence goal
        | throwError "source substitution did not fail in the kernel"
  if report.isEmpty || report.size != selection.size then throwError "invalid source selection"
  IO.FS.writeFile "inventory.json" (toJson report).compress
  IO.FS.writeFile "checked.json" data

end SourceReplay
