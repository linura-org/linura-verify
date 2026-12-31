import FifoCancellation

open Lean FifoCancellation

run_cmd do
  for name in [``FifoCancellation.check, ``settledExact, ``exactCheck, ``canceled,
      ``retained, ``linearizable, ``conservation] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

private structure Trial where
  capacity : Nat
  attempts : List Attempt
  deriving FromJson

def main : IO Unit := do
  let data ← IO.FS.readFile "cancellation.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  for i in [:trials.size] do
    let some t := trials[i]? | throw (IO.userError "missing cancellation trace")
    IO.println (Json.mkObj [("caseId", toJson i),
      ("queue", toJson (FifoCancellation.check t.capacity t.attempts))]).compress
