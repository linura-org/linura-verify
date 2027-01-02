import MeterTransport
import ProofReplay

namespace Meter.Monitor
open Lean ProofReplay Fixtures

def device := Meter.step creditModel remainingModel

/-- Mutant uses the last observation to test a send's deadline. -/
def stale : Rule := fun g a =>
  match a.action with
  | .restart _ => check g a
  | .send .. => g.tick ≤ a.tick && check g { a with tick := g.tick }

def start : Attempt := ⟨1, 2, true, true, .restart 4⟩
def late : Attempt := ⟨1, 4, true, true, .send 0 ⟨1, 7⟩⟩

theorem staleFails : ¬ Contract stale device := by
  intro valid
  have wrong := valid.1 initial [start, late]
  change Follows initial [start, late] [some ⟨0, 0⟩, some ⟨1, 7⟩] at wrong
  cases wrong with
  | forward _ act _ => contradiction
  | reset _ act tail =>
    have eq : 4 = _ := Action.restart.inj act
    subst_vars
    cases tail with
    | forward permit _ _ => exact Nat.lt_irrefl 4 permit.2.2.2.2.2

-- Invalid frames consume a slot. Revocation is sticky through a stale restart.
example : drive device 0 (schedule check initial [start,
    ⟨1, 2, true, true, .send 0 ⟨1, 7⟩⟩,
    ⟨1, 3, true, true, .send 1 ⟨0, 7⟩⟩,
    ⟨1, 3, false, true, .send 2 ⟨1, 7⟩⟩,
    ⟨1, 3, true, true, .send 2 ⟨1, 7⟩⟩,
    ⟨1, 3, true, true, .restart 8⟩,
    ⟨2, 4, true, true, .restart 8⟩,
    ⟨2, 5, true, true, .send 0 ⟨3, 0⟩⟩]) =
      .ok [some (true, 0), some (true, 7), some (false, 7), none, none, none,
        some (true, 0), some (true, 0)] := rfl

run_cmd do
  let text ← IO.FS.readFile "proofs.json"
  let .ok _ ← ProofReplay.check "M0" text | throwError "expected complete M0 evidence"
  let packet ← IO.ofExcept (parsePacket text)
  let [creditTerm, remainingTerm, _] := packet.terms.toList | throwError "missing meter evidence"
  let a ← IO.ofExcept (decode creditTerm)
  let b ← IO.ofExcept (decode remainingTerm)
  let bridge := mkApp4 (mkConst ``Meter.compose) (mkConst ``creditModel) (mkConst ``remainingModel)
    (mkConst ``creditCases) (mkConst ``remainingCases)
  let proof := mkApp2 (mkConst ``compose) (mkConst ``device) (mkApp2 bridge a b)
  let target := fun name => mkApp2 (mkConst ``Contract) (mkConst name) (mkConst ``device)
  let .ok deps ← checkOne `Replay.monitor (target ``check) proof | throwError "monitor failed"
  let .error "kernel rejected proof" ← checkOne `Replay.changed (target ``stale) proof
    | throwError "accepted stale observation"
  let .ok negative ← checkOne `Replay.stale (mkApp (mkConst ``Not) (target ``stale)) (mkConst ``staleFails)
    | throwError "stale refutation failed"
  let fenced := mkApp2 (mkConst ``Transport.compose) (mkConst ``device) proof
  let gate := fun flag => mkApp2 (mkConst ``Transport.Contract)
    (mkApp (mkConst ``Transport.process) (mkConst flag)) (mkConst ``device)
  let .ok linked ← checkOne `Replay.fenced (gate ``Bool.true) fenced
    | throwError "failed fragment composition"
  let .error "kernel rejected proof" ← checkOne `Replay.unfenced (gate ``Bool.false) fenced
    | throwError "accepted retained fragment"
  let .ok carry ← checkOne `Replay.retained (mkApp (mkConst ``Not) (gate ``Bool.false))
      (mkApp (mkConst ``Transport.retained) (mkConst ``device))
    | throwError "missing fragment refutation"
  let row := fun (root : String) (xs : Array Name) =>
    Json.mkObj [("root", toJson root), ("axioms", toJson (xs.map Name.toString))]
  IO.FS.writeFile "inventory.json" (toJson [row "Replay.monitor" deps, row "Replay.stale" negative,
    row "Replay.fenced" linked, row "Replay.retained" carry]).compress
  IO.FS.writeFile "checked.json" text

end Meter.Monitor
