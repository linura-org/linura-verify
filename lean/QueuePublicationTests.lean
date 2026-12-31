import QueuePublication

open Lean QueuePublication

run_cmd do
  for name in [``Trial.checked, ``reachable, ``exactBounds, ``fresh, ``projected, ``Trial.matched, ``Trial.consistent,
               ``Trial.check, ``Trial.replay, ``stale, ``overwrite] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

-- A successful value-only replay can hide an overwritten occurrence.
example : Trial.check ⟨⟨true,false,true,true⟩,[0,7],[1],[0],[0]⟩ = "violation" := by rfl
example : Trial.check ⟨⟨true,true,false,true⟩,[0,7,9],[1,2],[0,1],[2,2]⟩ = "violation" := by rfl
example : Trial.check ⟨⟨true,true,false,true⟩,[0,7,7],[1,2],[0,1],[2,2]⟩ = "alias" := by rfl
example : Trial.check ⟨⟨true,true,true,true⟩,[0,7,7],[1,2],[0,1],[2,2]⟩ = "forbidden" := by rfl

def main : IO Unit := do
  let data ← IO.FS.readFile "publication.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  for t in trials do
    IO.println t.check
