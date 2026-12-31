import DispositionTable
import ProofReplay

open Lean DispositionTable

namespace DispositionReplay

structure Certificate where
  scope : String
  table : Nat
  term : Array ProofData.Node
  deriving FromJson, ToJson

run_cmd do
  let text ← IO.FS.readFile "proofs.json"
  if text.isEmpty then throwError "missing disposition proof"
  unless text.utf8ByteSize ≤ 4096 do throwError "oversized disposition proof"
  let cert ← IO.ofExcept (Json.parse text >>= (fromJson? (α := Certificate)))
  unless (toJson cert).compress == text && cert.table < 5^16 do throwError "invalid disposition encoding"
  let scope ← IO.FS.readFile "scope"
  unless cert.scope == scope do throwError "stale disposition proof"
  let term ← IO.ofExcept (ProofReplay.decode cert.term)
  let table := toExpr cert.table
  let proof := mkApp2 (mkConst ``replacePriority) table term
  let goal := mkApp (mkConst ``Replacement) table
  let used ← match ← ProofReplay.checkOne `Replay.disposition goal proof with
    | .error reason => throwError "disposition: {reason}"
    | .ok axs => pure axs
  for root in [``preserves, ``outputs, ``specification] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
  let report := Json.mkObj [("scope", toJson scope), ("table", toJson cert.table),
    ("outputs", toJson (outputs cert.table)), ("axioms", toJson (used.map Name.toString))]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" text

end DispositionReplay
