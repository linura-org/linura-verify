import A1Entries
import SourceBridge

namespace A1
open Lean Elab Command

def readSource (path : String) : IO String := do
  let raw ← IO.FS.readBinFile path
  let some text := String.fromUTF8? raw | throw (IO.userError "invalid source encoding")
  unless text.toUTF8 == raw do throw (IO.userError "source changed on decoding")
  return text

def projectEntry (name : Name) (entry : Expr) (source : String) (proof : Expr) :
    CommandElabM (Except String (Array Name × Expr)) := do
  let field := fun key => mkApp (mkConst key) entry
  let unit := field ``Entry.unit
  let spec := field ``Entry.spec
  let goal := mkApp3 (mkConst ``R0.Guarantee) (mkStrLit source) unit spec
  SourceReplay.checkAndProject name source unit (field ``Entry.model)
    spec (field ``Entry.cases) proof goal

structure CheckedEntry where
  entry : Expr
  source : String
  proof : Expr
  report : Json

/-- Construct projections from the approved inventory. Retain the actual
    checked term for downstream proofs, never a declaration or prior verdict. -/
def checkEntries (data : String) : CommandElabM (Array CheckedEntry) := do
  let terms ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array (Array ProofData.Node))))
  if (toJson terms).compress != data then throwError "noncanonical A1 terms"
  if entries.isEmpty || terms.size != entries.length then throwError "wrong A1 root count"
  let mut results : Array CheckedEntry := #[]
  for e in entries, term in terms, i in [:terms.size] do
    let name := e.unit.name
    let source ← readSource (name ++ ".rs")
    let proof ← IO.ofExcept (ProofReplay.decode term)
    let bound := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
    let entry := mkApp2 (mkConst ``atIndex) (mkRawNatLit i) bound
    match ← projectEntry (.str `Replay (name ++ "Bridge")) entry source proof with
    | .error reason => throwError "A1 {name}: {reason}"
    | .ok (axs, checked) =>
      let row := Json.mkObj [("entry", toJson name), ("index", toJson i),
        ("axioms", toJson (axs.map Name.toString))]
      results := results.push ⟨entry, source, checked, row⟩
  return results

end A1
