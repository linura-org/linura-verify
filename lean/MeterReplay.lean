import MeterStream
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

def stream := Framing.run device Framing.initial

-- A faulty receiver discards an unmatched tag at the end of each chunk.
def discard : Framing.Status → Framing.Chunks → Framing.Status
  | s, [] => s
  | s, chunk :: chunks =>
    discard ((Framing.feed device s chunk).map fun t => {t with pending := none}) chunks

def lostTag := discard Framing.initial

theorem pendingRequired : ¬ Framing.Accounted lostTag := by
  intro valid
  have wrong := (valid [[0]]).2.1
  change Except.ok ([], none) = (Except.ok ([], some 0) :
    Except M0.Fault (List Reply × Option M0.Byte)) at wrong
  cases wrong

theorem splitRequired : ¬ Framing.Independent lostTag := by
  intro valid
  have wrong := congrArg Framing.report (valid [[1], [], [7]] [[1, 7]] rfl)
  change Except.ok ([], none) = (Except.ok ([(true, 7)], none) :
    Except M0.Fault (List Reply × Option M0.Byte)) at wrong
  cases wrong

example : Framing.report (stream [[1], [200, 1], [], [200, 0], [1, 0], [0, 3], [0, 255]]) =
    .ok ([(true, 200), (true, 255), (false, 255), (true, 0), (true, 0)], some 255) := rfl

run_cmd do
  -- Audit the additional standalone laws outside the composed stream root.
  for name in [``Framing.splitWire, ``Framing.resume, ``Framing.awaitOperand] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"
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
  let framed := mkApp (mkConst ``Framing.Contract) (mkConst ``stream)
  let lifted := mkApp2 (mkConst ``Framing.compose) (mkConst ``device) proof
  let .ok streamDeps ← checkOne `Replay.stream framed lifted
    | throwError "stream composition failed"
  let dropped := mkApp (mkConst ``Framing.Contract) (mkConst ``lostTag)
  let .error "kernel rejected proof" ← checkOne `Replay.changedStream dropped lifted
    | throwError "lost tag passed"
  let refute := fun claim => mkApp (mkConst ``Not) (mkApp (mkConst claim) (mkConst ``lostTag))
  let .ok lostDeps ← checkOne `Replay.lostTag (refute ``Framing.Accounted) (mkConst ``pendingRequired)
    | throwError "pending-tag refutation failed"
  let .ok splitDeps ← checkOne `Replay.splitFrame (refute ``Framing.Independent) (mkConst ``splitRequired)
    | throwError "split-frame refutation failed"
  let roots := [("Replay.device", deps), ("Replay.noReset", negative), ("Replay.stream", streamDeps),
    ("Replay.lostTag", lostDeps), ("Replay.splitFrame", splitDeps)]
  let rows := roots.map fun (name, axs) =>
    Json.mkObj [("root", toJson name), ("axioms", toJson (axs.map Name.toString))]
  IO.FS.writeFile "inventory.json" (toJson rows).compress
  IO.FS.writeFile "checked.json" text

end Meter
