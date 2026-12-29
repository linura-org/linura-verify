import A2Contracts
import A1Bridge

namespace A2
open Lean Elab Command

/-- Each caller carries its original text and the actual checked proof
    expression. Neither report rows nor declaration names are premises. -/
structure CheckedCalls where
  text : Expr
  unit : Expr
  supplied : Expr
  promised : Expr
  callers : Array (Expr × Expr)
  report : Json

def checkCalls (provider revision : String) (selected : Array String) (proof : Expr) :
    CommandElabM CheckedCalls := do
  let entry ← match provider with
    | "remaining" => pure ``A1.remainingEntry
    | "strict" => pure ``replacement
    | "credit" => pure ``A1.creditEntry
    | _ => throwError "unknown A2 provider"
  let (contract, forward, backward) ← match revision with
    | "v1" => pure (``v1, ``unchanged, ``unchanged)
    | "v2" => pure (``v2, ``upgrade, ``restore)
    | _ => throwError "unknown A2 revision"
  let source ← A1.readSource "provider.rs"
  let text := mkStrLit source
  let field := fun key => mkApp (mkConst key) (mkConst entry)
  let unit := field ``A1.Entry.unit
  let spec := field ``A1.Entry.spec
  let goal := fun s => mkApp3 (mkConst ``R0.Guarantee) text unit s
  let .ok (axs, checked) ← A1.projectEntry `Replay.provider (mkConst entry) source proof
    | throwError "A2 provider proof failed"
  let mut callers : Array (Expr × Expr) := #[]
  -- Even a valid local proof needs a checked bridge into the selected contract.
  let shared := mkConst contract
  let convert := fun a b h agreement =>
    mkAppN (mkConst ``A2.adapt) #[text, unit, a, b, h, mkConst agreement]
  let supplied := convert spec shared checked forward
  let .ok imports ← ProofReplay.checkOne `Replay.imported (goal shared) supplied
    | throwError "A2 incompatible provider"
  let promised := convert shared (mkConst ``v1) supplied backward
  let mut report : Array Json := #[]
  for (name, binding, required) in [("available", ``available, ``availableSpec),
      ("shortfall", ``shortfall, ``shortfallSpec)] do
    unless selected.contains name do continue
    let raw := mkStrLit (← A1.readSource (name ++ ".rs"))
    let call := mkConst binding
    let refl := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) raw
    let term := mkAppN (mkConst ``A2.link) #[text, unit, mkConst ``v1, raw, call, promised, refl]
    let expected := mkApp4 (mkConst ``Linked) raw call unit (mkConst required)
    let .ok used ← ProofReplay.checkOne (.str `Replay name) expected term
      | throwError "A2 caller proof failed: {name}"
    callers := callers.push (raw, term)
    report := report.push (Json.mkObj [("entry", toJson name), ("axioms", toJson (used.map Name.toString))])
  if report.isEmpty || report.size != selected.size then throwError "invalid A2 selection"
  let result := Json.mkObj [("provider", toJson provider), ("revision", toJson revision),
    ("localAxioms", toJson (axs.map Name.toString)), ("importAxioms", toJson (imports.map Name.toString)),
    ("callers", toJson report)]
  return ⟨text, unit, supplied, promised, callers, result⟩

end A2
