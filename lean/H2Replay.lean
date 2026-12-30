import H2
import ProofReplay

open Lean H2

/- The scan chooses which proof to construct. Even negative feedback
    requires a kernel proof for the precise provider and hint. -/
run_cmd do
  let (l, name) ← match ← IO.FS.readFile "provider" with
    | "original" => pure (original, ``original)
    | "revised" => pure (revised, ``revised)
    | _ => throwError "unknown H2 provider"
  let data ← IO.FS.readFile "proofs.json"
  let .ok hint := Json.parse data >>= (fromJson? (α := List Nat))
    | throwError "malformed H2 packet"
  unless (toJson hint).compress ++ "\n" == data do throwError "noncanonical H2 packet"
  let [stride, divisor] := hint | throwError "wrong H2 hint count"
  unless hint.all (fun n => 0 < n && n ≤ 255) do throwError "bad H2 hint range"
  let test := A7.testAt l (proposal stride divisor)
  let bad := (List.range 256).find? fun i => !(test i)
  let args := #[mkConst name, toExpr stride, toExpr divisor]
  let refl := fun b : Bool => mkApp2 (mkConst ``Eq.refl [.succ .zero]) (mkConst ``Bool) (toExpr b)
  let (goal, proof) := match bad with
    | none => (mkAppN (mkConst ``certified) args,
               mkApp (mkAppN (mkConst ``repair) args) (refl true))
    | some i =>
      let extended := args.push (toExpr i)
      (mkAppN (mkConst ``rejected) extended,
       mkApp2 (mkAppN (mkConst ``reject) extended) (refl true) (refl false))
  let used ← match ← ProofReplay.checkOne `Replay.loop goal proof with
    | .ok axs => pure axs
    | .error reason => throwError "H2 replay: {reason}"
  let report := Json.mkObj [("failed", toJson bad), ("axioms", toJson (used.map Name.toString)),
    ("provider", toJson name.toString), ("hint", toJson hint)]
  IO.FS.writeFile "inventory.json" report.compress
  IO.FS.writeFile "checked.json" data
