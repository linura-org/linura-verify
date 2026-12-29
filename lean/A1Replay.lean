import A1Entries
import SourceBridge

namespace A1
open Lean Elab Command

/-- Construct projections of the approved entry. No theorem, path or index
    supplied by the producer selects any part of the expected statement. -/
private def checkEntry (i : Nat) (name source : String) (proof : Expr) :
    CommandElabM (Except String (Array Name)) := do
  let bound := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let entry := mkApp2 (mkConst ``atIndex) (mkRawNatLit i) bound
  let field := fun key => mkApp (mkConst key) entry
  let expected := mkApp3 (mkConst ``R0.Guarantee) (mkStrLit source) (field ``Entry.unit) (field ``Entry.spec)
  SourceReplay.composeProof (.str `Replay (name ++ "Bridge")) source
    (field ``Entry.unit) (field ``Entry.model) (field ``Entry.spec) (field ``Entry.cases) proof expected

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let terms ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array (Array ProofData.Node))))
  if (toJson terms).compress != data then throwError "noncanonical A1 terms"
  if entries.isEmpty || terms.size != entries.length then throwError "wrong A1 root count"
  let mut report : Array Json := #[]
  for e in entries, term in terms, i in [:terms.size] do
    let name := e.unit.name
    let raw ← IO.FS.readBinFile (name ++ ".rs")
    let some source := String.fromUTF8? raw | throwError "invalid source encoding"
    unless source.toUTF8 == raw do throwError "source changed on decoding"
    let proof ← IO.ofExcept (ProofReplay.decode term)
    match ← checkEntry i name source proof with
    | .error reason => throwError "A1 {name}: {reason}"
    | .ok axs =>
      report := report.push (Json.mkObj [("entry", toJson name), ("index", toJson i),
        ("axioms", toJson (axs.map Name.toString))])
  IO.FS.writeFile "inventory.json" (toJson report).compress
  IO.FS.writeFile "checked.json" data

end A1
