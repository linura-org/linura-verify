import I7
import A5Check

namespace I7
open Lean Elab Command A5 I4 I6

structure Query where
  key : String
  entry : String
  index : Nat
  input : Band
  result : Band
  intervals : List Band
  deriving FromJson

structure Request where
  table : String
  queries : List Query
  deriving FromJson

private def propose (f : Run) (result interval : Band) : Part :=
  let points := List.range (interval.2 - interval.1 + 1)
  let bad := points.find? fun k => !good result (f [interval.1 + k])
  (interval, bad.map fun k =>
    let xs := [interval.1 + k]
    (xs, I6.encode (f xs)))

private def proofFor (q : Query) (rows image typed : Expr) (ps : Sheet) : Expr × Expr :=
  let args := #[rows, image, toExpr q.index, toExpr q.input, toExpr q.result, toExpr ps]
  let claim := mkAppN (mkConst ``Certified) args
  let yes := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Bool) (mkConst ``Bool.true)
  let binding := mkApp2 (mkConst ``Eq.refl [Level.succ Level.zero]) (mkConst ``Program) image
  let proof := mkAppN (mkConst ``certify) (args ++ #[typed, binding, yes, yes, yes])
  (mkApp2 (mkConst ``Bound) (mkStrLit q.key) claim, mkApp3 (mkConst ``Bound.mk) (mkStrLit q.key) claim proof)

run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let req ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Request)))
  unless 0 < req.queries.length && req.queries.length ≤ 4 do throwError "invalid I7 batch"
  let (rows, _, proof, _) ← checkSource req.table
  let .ok target := readImage (← IO.FS.readFile "scalar.f3") | throwError "invalid F3 encoding"
  let mut reports := #[]
  for q in req.queries do
    let some (name, _, _) := (rows.drop q.index).head? | throwError "missing I7 entry"
    unless name == q.entry && unary rows q.index && q.intervals.length ≤ 16 &&
        valid q.input q.result (q.intervals.map fun p => (p, none)) do throwError "invalid I7 scope"
    let ps := q.intervals.map (propose (run rows q.index false) q.result)
    let build := fun query => proofFor query (toExpr rows) (toExpr target) proof
    let (goal, complete) := build q ps
    let used ← match ← ProofReplay.checkOne `Replay.partitions goal complete with
      | .ok axs => pure axs
      | .error reason => throwError "I7 partitions: {reason}"
    let (wrong, _) := build { q with key := q.key ++ "!" } ps
    let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.partitions wrong complete
      | throwError "I7 cross-subject proof"
    let (p, _) :: rest := ps | throwError "empty I7 sheet"
    let falseResult := if I6.encode (run rows q.index false [p.1]) == [1] then [2] else [1]
    let corrupt := (p, some ([p.1], falseResult)) :: rest
    let invalid := [rest, ps ++ ps, corrupt]
    let controls := if (finding ps).isSome then (ps.map fun p => (p.1, none)) :: invalid else invalid
    for bad in controls do
      let (other, attempt) := build q bad
      let .error "kernel rejected proof" ← ProofReplay.checkOne `Replay.partitions other attempt
        | throwError "invalid I7 partition accepted"
    reports := reports.push (Json.mkObj [("key", toJson q.key), ("axioms", toJson (used.map Name.toString)),
      ("parts", toJson ps), ("witness", toJson (finding ps))])
  IO.FS.writeFile "inventory.json" (Json.arr reports).compress
  IO.FS.writeFile "checked.json" data

end I7
