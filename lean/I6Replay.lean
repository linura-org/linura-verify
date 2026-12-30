import I6
import A5Check

namespace I6
open Lean Elab Command A5

structure Query where
  key : String
  entry : String
  index : Nat
  signature : List Nat
  inputs : I4.Domain
  result : I4.Band
  stack : Bool
  deriving FromJson

-- This search only suggests a proof or counterexample. Every suggestion
-- must independently reduce in the kernel under the complete consumer goal.
private def points : I4.Domain → List (List Nat)
  | [] => [[]]
  | (lo, hi) :: rest =>
    (List.range (hi - lo + 1)).flatMap fun k => (points rest).map fun xs => (lo + k) :: xs

private def proofFor (q : Query) (rows typed : Expr) (image : Option Expr) (w : Witness) :
    Expr × Expr := Id.run do
  let fields := #[toExpr q.index, toExpr q.inputs, toExpr q.result, toExpr w]
  let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let src := mkAppN (mkConst ``source) (#[rows] ++ fields ++ #[typed, yes])
  match image with
  | none => return (mkAppN (mkConst ``Source) (#[rows] ++ fields), src)
  | some target =>
    let eq := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Program) target
    let args := #[rows, target] ++ fields
    return (mkAppN (mkConst ``Stack) args, mkAppN (mkConst ``stack) (args ++ #[src, eq]))

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let queries ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List Query)))
  let first :: _ := queries | throwError "empty I6 batch"
  if queries.length > 4 then throwError "oversized I6 batch"
  let (rows, _, proof, _) ← checkSource (← IO.FS.readFile "expected.json")
  let image ← if first.stack then do
      let .ok target := readImage (← IO.FS.readFile "scalar.f3") | throwError "invalid F3 encoding"
      pure (some (toExpr target))
    else pure none
  let mut results := #[]
  for q in queries do
    let some (name, sig, _) := (rows.drop q.index).head? | throwError "missing I6 entry"
    unless name == q.entry && sig == q.signature && q.stack == first.stack &&
        q.inputs.length + 1 == sig.length && q.inputs.all (fun b => b.1 ≤ b.2) &&
        q.result.1 ≤ q.result.2 && q.inputs.foldl (fun n b => n * (b.2 - b.1 + 1)) 1 ≤ 32 do
      throwError "invalid I6 scope"
    let f := run rows q.index false
    let bad := (points q.inputs).find? fun xs => !good q.result (f xs)
    let w := bad.map fun xs => (xs, encode (f xs))
    let (claim, term) := proofFor q (toExpr rows) proof image w
    let goal := mkApp2 (mkConst ``I4.Bound) (mkStrLit q.key) claim
    let complete := mkApp3 (mkConst ``I4.Bound.mk) (mkStrLit q.key) claim term
    let used ← match ← ProofReplay.checkOne `Replay.conformance goal complete with
      | .ok axs => pure axs
      | .error reason => throwError "I6 conformance: {reason}"
    let wrong := mkApp2 (mkConst ``I4.Bound) (mkStrLit (q.key ++ "!")) claim
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.conformance wrong complete
      | throwError "I6 cross-scope proof"
    let opposite : Witness := if w.isSome then none else
      some (q.inputs.map Prod.fst, encode (f (q.inputs.map Prod.fst)))
    let (other, attempt) := proofFor q (toExpr rows) proof image opposite
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.conformance other attempt
      | throwError "I6 opposite result accepted"
    results := results.push (Json.mkObj [("key", toJson q.key), ("witness", toJson w),
      ("axioms", toJson (used.map Name.toString))])
  IO.FS.writeFile "inventory.json" (Json.arr results).compress
  IO.FS.writeFile "checked.json" data

end I6
