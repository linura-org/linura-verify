import ReleaseCoverage

open Lean ReleaseCoverage

run_cmd do
  for name in [``ReleaseCoverage.key, ``ReleaseCoverage.keys, ``ReleaseCoverage.align,
      ``ReleaseCoverage.check, ``aligned, ``exactCoverage, ``sameScope, ``withheld] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

def main : IO Unit := do
  let data ← IO.FS.readFile "coverage.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  for i in [:trials.size] do
    let some t := trials[i]? | throw (IO.userError "missing coverage case")
    IO.println (Json.mkObj [("caseId", toJson i), ("complete", toJson (ReleaseCoverage.check t))]).compress
