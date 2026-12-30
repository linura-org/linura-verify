import A4Check

open Lean Elab Command

/- The consumer chooses an ordered batch of independent root closures.
   Rebuild each image unless the caller supplied exact bytes for comparison.
   Publish nothing until every individual kernel and axiom check succeeds. -/
run_cmd do
  let data ← IO.FS.readFile "proofs.json"
  let .ok rows := Json.parse data >>= (fromJson? (α := Array (Json × Option String)))
    | throwError "invalid graph batch"
  unless 0 < rows.size && rows.size ≤ 128 do throwError "wrong graph batch size"
  let mut reports := #[]
  for i in [:rows.size] do
    let some (table, supplied) := rows[i]? | throwError "missing graph table"
    let .ok (names, ⟨_, program⟩) := A4.decode table.compress | throwError "invalid graph table"
    let image := match supplied with
      | none => A4.image program names
      | some submitted => submitted
    match ← A4.checkImage program names image with
    | .error reason => throwError "graph table {i}: {reason}"
    | .ok audit => reports := reports.push (Json.mkObj [("image", toJson (image.toUTF8.data.map UInt8.toNat)), ("audit", audit)])
  IO.FS.writeFile "inventory.json" (toJson reports).compress
  IO.FS.writeFile "checked.json" data
