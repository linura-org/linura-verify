import I4
import ProofReplay

namespace I4
open Lean Elab Command

structure Query where
  key : String
  offered : String
  required : String
  negative : Bool
  inputs : Domain
  domain : Domain
  result : Band
  expected : Band
  xs : List Nat
  y : Nat
  deriving FromJson

private def named : String → Except String Expr
  | "credit" => pure (mkApp (mkConst ``A3.totalContract) (mkConst ``Fixtures.credit))
  | "exactSum" => pure (mkConst ``A3.exactSum)
  | "wrap" => pure (mkApp (mkConst ``A3.totalContract) (mkConst ``F1.wrapSpec))
  | "remaining.v1" => pure (mkApp (mkConst ``A3.totalContract) (mkConst ``A2.v1))
  | "remaining.v2" => pure (mkApp (mkConst ``A3.totalContract) (mkConst ``A2.v2))
  | "distance" => pure (mkApp (mkConst ``A3.totalContract) (mkConst ``A3.distance))
  | "threshold" => pure (mkApp (mkConst ``A3.totalContract) (mkConst ``A1.threshold))
  | _ => throw "unknown I4 formula"

-- No input selects an arbitrary declaration, tactic or term.
private def candidate (q : Query) : Except String (Expr × Expr) := do
  if q.offered == "ranges" && q.required == "ranges" then
    let args := #[toExpr q.inputs, toExpr q.domain, toExpr q.result, toExpr q.expected]
    let goal := mkAppN (mkConst ``Implies) args
    let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
    if q.negative then
      return (mkApp (mkConst ``Not) goal,
        mkAppN (mkConst ``refute) (args ++ #[toExpr q.xs, toExpr q.y, yes]))
    return (goal, mkApp (mkAppN (mkConst ``strengthen) args) yes)
  let a ← named q.offered
  let b ← named q.required
  let goal := mkApp2 (mkConst ``A3.Refines) a b
  let term ← match q.offered, q.required with
    | "remaining.v1", "remaining.v2" =>
      pure (mkApp3 (mkConst ``compatible) (mkConst ``A2.v1) (mkConst ``A2.v2) (mkConst ``A2.upgrade))
    | "remaining.v2", "remaining.v1" =>
      pure (mkApp3 (mkConst ``compatible) (mkConst ``A2.v2) (mkConst ``A2.v1) (mkConst ``A2.restore))
    | "credit", "exactSum" => pure (mkConst ``A3.creditRefines)
    | "exactSum", "credit" => pure (mkConst ``A3.narrowCreditFails)
    | "wrap", "credit" => pure (mkConst ``wrapped)
    | "credit", "wrap" => pure (mkConst ``saturated)
    | _, _ =>
      if q.offered == q.required then pure (mkApp (mkConst ``same) a)
      else throw "no registered I4 comparison"
  return (if q.negative then mkApp (mkConst ``Not) goal else goal, term)

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let queries ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Query)))
  if queries.isEmpty || queries.size > 64 then throwError "invalid I4 batch"
  let mut results := #[]
  for q in queries do
    let (claim, term) ← IO.ofExcept (candidate q)
    let goal := mkApp2 (mkConst ``Bound) (mkStrLit q.key) claim
    let proof := mkApp3 (mkConst ``Bound.mk) (mkStrLit q.key) claim term
    let used ← match ← ProofReplay.checkOne `Replay.implication goal proof with
      | .ok axs => pure axs
      | .error reason => throwError "I4 comparison: {reason}"
    let wrong := mkApp2 (mkConst ``Bound) (mkStrLit (q.key ++ "!")) claim
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.implication wrong proof
      | throwError "I4 cross-target substitution"
    results := results.push (Json.mkObj [("key", toJson q.key), ("negative", toJson q.negative),
      ("axioms", toJson (used.map Name.toString))])
  IO.FS.writeFile "inventory.json" (Json.arr results).compress
  IO.FS.writeFile "checked.json" data

end I4
