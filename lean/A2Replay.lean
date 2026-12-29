import A2Contracts
import SourceBridge

namespace A2
open Lean Elab Command

private def readSource (path : String) : IO String := do
  let raw ← IO.FS.readBinFile path
  let some text := String.fromUTF8? raw | throw (IO.userError "invalid A2 source")
  unless text.toUTF8 == raw do throw (IO.userError "source changed on decoding")
  return text

/- The proof packet contains one model term. Only the consumer selects
    the implementation, interface revision and ordered caller roots. -/
run_cmd do
  let request ← IO.ofExcept (Json.parse (← IO.FS.readFile "selection.json"))
  let provider ← IO.ofExcept (request.getObjVal? "provider" >>= Json.getStr?)
  let revision ← IO.ofExcept (request.getObjVal? "revision" >>= Json.getStr?)
  let selected ← IO.ofExcept (request.getObjVal? "callers" >>= (fromJson? (α := Array String)))
  let entry ← match provider with
    | "remaining" => pure ``A1.remainingEntry
    | "strict" => pure ``replacement
    | "credit" => pure ``A1.creditEntry
    | _ => throwError "unknown A2 provider"
  let (contract, forward, backward) ← match revision with
    | "v1" => pure (``v1, ``unchanged, ``unchanged)
    | "v2" => pure (``v2, ``upgrade, ``restore)
    | _ => throwError "unknown A2 revision"
  let data ← IO.FS.readFile "proofs.json"
  let nodes ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array ProofData.Node)))
  unless (toJson nodes).compress == data do throwError "noncanonical A2 term"
  let proof ← IO.ofExcept (ProofReplay.decode nodes)
  let source ← readSource "provider.rs"
  let text := mkStrLit source
  let field := fun key => mkApp (mkConst key) (mkConst entry)
  let unit := field ``A1.Entry.unit
  let spec := field ``A1.Entry.spec
  let goal := fun s => mkApp3 (mkConst ``R0.Guarantee) text unit s
  let .ok (axs, checked) ← SourceReplay.checkAndProject `Replay.provider source unit
      (field ``A1.Entry.model) spec (field ``A1.Entry.cases) proof (goal spec)
    | throwError "A2 provider proof failed"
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
    let raw := mkStrLit (← readSource (name ++ ".rs"))
    let call := mkConst binding
    let refl := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``String) raw
    let term := mkAppN (mkConst ``A2.link) #[text, unit, mkConst ``v1, raw, call, promised, refl]
    let expected := mkApp4 (mkConst ``Linked) raw call unit (mkConst required)
    let .ok used ← ProofReplay.checkOne (.str `Replay name) expected term
      | throwError "A2 caller proof failed: {name}"
    report := report.push (Json.mkObj [("entry", toJson name), ("axioms", toJson (used.map Name.toString))])
  if report.isEmpty || report.size != selected.size then throwError "invalid A2 selection"
  let result := Json.mkObj [("provider", toJson provider), ("revision", toJson revision),
    ("localAxioms", toJson (axs.map Name.toString)), ("importAxioms", toJson (imports.map Name.toString)),
    ("callers", toJson report)]
  IO.FS.writeFile "inventory.json" result.compress
  IO.FS.writeFile "checked.json" data

end A2
