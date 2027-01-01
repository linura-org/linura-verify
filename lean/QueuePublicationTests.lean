import QueuePublication

open Lean QueuePublication

run_cmd do
  for name in [``Trial.checked, ``reachable, ``exactBounds, ``fresh, ``projected, ``Trial.matched, ``Trial.consistent,
               ``Trial.check, ``Trial.replay, ``freshnessIff, ``stale, ``overwrite] do
    for ax in (← Lean.collectAxioms name) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {name}"

-- A successful value-only replay can hide an overwritten occurrence.
example : Trial.check ⟨⟨true,false,true,true⟩,[0,7],[1],[0],[0]⟩ = "violation" := by rfl
example : Trial.check ⟨⟨true,true,false,true⟩,[0,7,9],[1,2],[0,1],[2,2]⟩ = "violation" := by rfl
example : Trial.check ⟨⟨true,true,false,true⟩,[0,7,7],[1,2],[0,1],[2,2]⟩ = "alias" := by rfl
example : Trial.check ⟨⟨true,true,true,true⟩,[0,7,7],[1,2],[0,1],[2,2]⟩ = "forbidden" := by rfl

structure Probe where
  source : String
  distinct : Trial
  equal : Trial
  uniform : Bool
  deriving Lean.FromJson

def main : IO Unit := do
  let packet ← IO.FS.readFile "orders.json"
  let probes ← IO.ofExcept (Json.parse packet >>= (fromJson? (α := List Probe)))
  unless probes.length == 8 && (probes.filter (·.uniform)).length == 1 do
    throw <| IO.userError "incomplete order probes"
  for p in probes do
    let o := p.distinct.order
    let guarantee := forward o && reverseEdge o
    let current := p.equal.order
    unless guarantee == p.uniform && o.acquireFree == o.acquireReady &&
        o.acquireFree == current.acquireFree && o.acquireReady == current.acquireReady &&
        o.releaseFree == current.releaseFree && o.releaseReady == current.releaseReady &&
        p.distinct.check == (if guarantee then "forbidden" else "violation") &&
        p.equal.check == (if guarantee then "forbidden" else "alias") do
      throw <| IO.userError "changed source projection or witness"
  let data ← IO.FS.readFile "publication.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  for t in trials do
    IO.println t.check
