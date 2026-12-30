import FifoHistory

open Lean FifoHistory

run_cmd do
  for name in [``FifoHistory.valid, ``FifoHistory.diagnose, ``FifoHistory.stepExact, ``replayExact,
      ``bounded, ``fifo, ``noExtraRemoval, ``ordersExact, ``searchExact, ``witness, ``precedence,
      ``feasibleOrder, ``feasibleExact, ``impossibleExact] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

private structure Trial where
  capacity : Nat
  calls : List Call
  deriving FromJson

def main : IO Unit := do
  let data ← IO.FS.readFile "histories.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  for i in [:trials.size] do
    let some t := trials[i]? | throw (IO.userError "missing FIFO history")
    let (result, order) := match diagnose t.capacity t.calls with
      | .unsupported => ("unsupported", [])
      | .invalid => ("invalid", [])
      | .feasible xs => ("feasible", xs.map Call.id)
      | .impossible => ("impossible", [])
    IO.println (Json.mkObj [("caseId", toJson i), ("result", toJson result), ("order", toJson order)]).compress
