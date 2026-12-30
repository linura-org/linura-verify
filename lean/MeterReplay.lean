import Meter
import ProofReplay

namespace Meter
open Lean ProofReplay Fixtures

def device := step creditModel remainingModel

def missingReset : Next := fun s f =>
  if f.tag.val == 0 && f.data.val == 0 then .ok (true, s) else device s f

theorem resetRequired : ¬ Contract missingReset := by
  intro valid
  have wrong := (valid [⟨1, 1⟩, ⟨0, 0⟩]).1
  change Except.ok [(true, 1), (true, 1)] = (Except.ok [(true, 1), (true, 0)] :
    Except M0.Fault (List Reply)) at wrong
  exact (by decide : [(true, 1), (true, 1)] ≠ [(true, 1), (true, 0)]) (Except.ok.inj wrong)

example : trace device 0 [⟨1, 254⟩, ⟨1, 2⟩, ⟨1, 2⟩, ⟨3, 5⟩, ⟨2, 255⟩, ⟨9, 0⟩] =
    .ok [(true, 254), (true, 255), (true, 255), (false, 255), (true, 0), (false, 0)] := rfl

run_cmd do
  let text ← IO.FS.readFile "proofs.json"
  let .ok _ ← ProofReplay.check "M0" text | throwError "expected complete M0 evidence"
  let packet ← IO.ofExcept (parsePacket text)
  let [creditTerm, remainingTerm, _] := packet.terms.toList | throwError "missing model evidence"
  let a ← IO.ofExcept (decode creditTerm)
  let b ← IO.ofExcept (decode remainingTerm)
  let bridge := mkApp4 (mkConst ``compose) (mkConst ``creditModel) (mkConst ``remainingModel)
    (mkConst ``creditCases) (mkConst ``remainingCases)
  let goal := mkApp (mkConst ``Contract) (mkConst ``device)
  let proof := mkApp2 bridge a b
  let result ← checkOne `Replay.device goal proof
  let .ok deps := result | throwError "missing device theorem {repr result}"
  let .error "kernel rejected proof" ← checkOne `Replay.swapped goal (mkApp2 bridge b a)
    | throwError "wrong program evidence"
  let bad := mkApp (mkConst ``Contract) (mkConst ``missingReset)
  let .error "kernel rejected proof" ← checkOne `Replay.changed bad proof
    | throwError "lost reset passed"
  let .ok negative ← checkOne `Replay.noReset (mkApp (mkConst ``Not) bad) (mkConst ``resetRequired)
    | throwError "reset refutation failed"
  let rows := [Json.mkObj [("root", toJson "Replay.device"), ("axioms", toJson (deps.map Name.toString))],
    Json.mkObj [("root", toJson "Replay.noReset"), ("axioms", toJson (negative.map Name.toString))]]
  IO.FS.writeFile "inventory.json" (toJson rows).compress
  IO.FS.writeFile "checked.json" text

end Meter
