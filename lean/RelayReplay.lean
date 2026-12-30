import RelayGraph
import A1Bridge

namespace A3.Relay
open Lean Elab Command

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let terms ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List (Array ProofData.Node))))
  unless terms.length == 3 && (toJson terms).compress == data do throwError "invalid relay terms"
  let mut sources := #[]
  let mut proofs := #[]
  let entries := [("remaining", ``A1.remainingEntry), ("strict", ``A2.replacement), ("credit", ``A1.creditEntry)]
  for (name, entry) in entries, nodes in terms do
    let text ← A1.readSource (name ++ ".rs")
    let .ok (_, checked) ← A1.projectEntry (.str `Replay name) (mkConst entry) text
        (← IO.ofExcept (ProofReplay.decode nodes))
      | throwError "relay provider failed: {name}"
    sources := sources.push (mkStrLit text)
    proofs := proofs.push checked
  let parts := mkAppN (mkConst ``Locals.mk) (sources ++ proofs)
  let .ok localAxioms ← ProofReplay.checkOne `Replay.relayProviders (mkAppN (mkConst ``Locals) sources) parts
    | throwError "relay providers failed"
  let original := mkStrLit (← A1.readSource "original.relay")
  let alternate := mkStrLit (← A1.readSource "alternate.relay")
  let broken := mkStrLit (← A1.readSource "broken.relay")
  let args := sources ++ #[original, alternate, broken]
  let wanted := mkAppN (mkConst ``Comparison) args
  let partialRoot := mkApp (mkAppN (mkConst ``compare) args) parts
  let refl := mkApp (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String)
  let applyEdge := fun edge => mkApp4 partialRoot edge (mkApp refl original) (mkApp refl alternate) (mkApp refl broken)
  let complete := applyEdge (mkConst ``creditRefines)
  let used ← match ← ProofReplay.checkOne `Replay.relay wanted complete with
    | .ok axs => pure axs
    | .error reason => throwError "relay system: {reason}"
  let swapped := mkAppN (mkConst ``Comparison) (sources ++ #[alternate, original, broken])
  let reflexive := mkApp (mkConst ``same) (mkConst ``exactSum)
  for (goal, attempt) in [(wanted, parts), (wanted, partialRoot), (wanted, applyEdge reflexive),
                           (swapped, complete)] do
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.relay goal attempt
      | throwError "relay accepted an incomplete or substituted proof"
  let result := Json.mkObj [("root", toJson "Replay.relay"), ("providers", toJson (localAxioms.map Name.toString)),
    ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A3.Relay
