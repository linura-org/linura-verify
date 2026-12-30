import StatementConstruction

open Lean Admission Admission.StatementConstruction

-- No expected statements or results in the transport. The digest answer
-- applies to just one exact framed request, as in AdmissionTests.
private structure ExampleInput where
  caseId : Nat
  intent : RequestBinding.Request
  formula : Formula
  frame : List Nat
  digest : List Nat
  deriving FromJson

def main : IO Unit := do
  let input ← IO.FS.readFile "projections.json"
  let examples ← IO.ofExcept (Json.parse input >>= (fromJson? (α := Array ExampleInput)))
  for item in examples do
    let hash := fun frame => if RecordBinding.same frame item.frame then item.digest else []
    let r := item.intent
    let f := item.formula
    let output := if supported f hash r then
        Json.mkObj [("contract", toJson (contractBytes f r)),
                    ("statements", toJson ((select f hash r).rows.map StatementBinding.Choice.statement))]
      else Json.null
    IO.println (Json.mkObj [("caseId", toJson item.caseId), ("projection", output)]).compress
