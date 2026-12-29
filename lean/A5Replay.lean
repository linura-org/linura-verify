import A5Codec
import ProofReplay

namespace A5
open Lean Elab Command

run_cmd do
  for name in [``certify, ``checked_spec, ``compile, ``build, ``pack, ``checked] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then
        -- Report a bounded dependency path to help locate the first offending lemma.
        -- Only collectAxioms above decides whether the audit fails.
        let mut path := #[name]
        let mut current := name
        for _ in [:12] do
          let some info := (← getEnv).find? current | break
          let deps := match info with
            | .thmInfo t => t.value.getUsedConstants
            | .defnInfo d => d.value.getUsedConstants
            | _ => #[]
          let mut next := none
          for dep in deps do
            if !path.contains dep && (← Lean.collectAxioms dep).contains ax then
              next := some dep
              break
          let some dep := next | break
          path := path.push dep
          current := dep
        logError m!"unexpected axiom {ax} in {name} via {path}"

-- Only data literals enter the kernel. The goal belongs to the consumer.
run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let wanted ← IO.ofExcept (readRows (← IO.FS.readFile "expected.json"))
  let rows ← IO.ofExcept (readRows data)
  let goal := mkApp (mkConst ``Certified) (toExpr wanted)
  let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let proof := mkApp2 (mkConst ``certify) (toExpr rows) yes
  let used ← match ← ProofReplay.checkOne `Replay.scalar goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "A5 table: {reason}"
  let result := Json.mkObj [("entries", toJson rows.length), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A5
