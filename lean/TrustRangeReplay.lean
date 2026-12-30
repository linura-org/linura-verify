import ProofReplay

namespace TrustRange
open Lean ProofReplay Elab Command

/-- A downstream client can discharge its byte-bound premise from the actual
    checked result. This projection does not eliminate trust in the model. -/
def Fits (spec : Nat → Nat → Nat) : Prop :=
  ∀ x y : M0.Byte, spec x.val y.val < 256

theorem derive (p : M0.Program) (spec : Nat → Nat → Nat) (cases : M0.BranchCases)
    (proof : M0.Claims p spec cases) : Fits spec := by
  intro x y
  obtain ⟨v, _, exactValue⟩ := proof.functional x y
  rw [← exactValue]
  exact v.isLt

run_cmd do
  let text ← IO.FS.readFile "proofs.json"
  let packet ← IO.ofExcept (parsePacket text)
  let request ← IO.ofExcept (Json.parse (← IO.FS.readFile "selection.json"))
  let selected ← IO.ofExcept (request.getObjVal? "selected" >>= (fromJson? (α := Array String)))
  let deriveFor ← IO.ofExcept (request.getObjVal? "derive" >>= (fromJson? (α := Array String)))
  let mut report := #[]
  let mut discharged := #[]
  for (entry, spec, other) in [("credit", ``Fixtures.credit, ``Fixtures.remaining),
                                ("remaining", ``Fixtures.remaining, ``Fixtures.credit)], i in [:2] do
    unless selected.contains entry do continue
    let (name, goal) := goals[i]!
    let proof ← IO.ofExcept (decode packet.terms[i]!)
    let .ok axioms ← checkOne name goal proof
      | throwError "unproved arithmetic requirement"
    let mut used := Json.null
    if deriveFor.contains entry then
      let term := mkAppN (mkConst ``derive) (goal.getAppArgs.push proof)
      let fits := fun formula => mkApp (mkConst ``Fits) (mkConst formula)
      let .ok axs ← checkOne `Replay.bound (fits spec) term
        | throwError "range derivation failed"
      let .error "kernel rejected proof" ← checkOne `Replay.bound (fits other) term
        | throwError "range projection crossed entries"
      used := toJson (axs.map Name.toString)
      discharged := discharged.push entry
    report := report.push (Json.mkObj [("entry", toJson entry), ("root", toJson name.toString),
      ("spec", toJson spec.toString), ("axioms", toJson (axioms.map Name.toString)), ("boundAxioms", used)])
  if report.isEmpty || report.size != selected.size || discharged != deriveFor then
    throwError "invalid trust path selection"
  IO.FS.writeFile "checked.json" text
  IO.FS.writeFile "inventory.json" (toJson report).compress

end TrustRange
