import LaunchUse
import Lean

namespace LaunchReplay
open Lean Workgroup LaunchUse

deriving instance FromJson for Launch
deriving instance FromJson for Lane
deriving instance FromJson for Event
deriving instance FromJson for Request
deriving instance FromJson for Snapshot

structure Trial where
  approved : Request Nat
  request : Request Nat
  checked : Snapshot
  current : Snapshot
  deriving FromJson

structure Batch where
  history : List (Request Nat)
  trials : List Trial
  deriving FromJson

def outputs (r : Request Nat) (s : Option (State Nat)) : Option (List (Option Nat)) :=
  s.map fun t => (List.range r.launch.capacity).map t.output

-- Replay the original semantics without reading an observation.
def replay (r : Request Nat) :=
  outputs r (Workgroup.run r.launch r.events).toOption

def inspect (t : Trial) :=
  (outputs t.approved (simulate t.approved t.approved t.checked t.checked),
   outputs t.request (simulate t.approved t.request t.checked t.current))

run_cmd do
  for root in [``replay, ``inspect, ``Workgroup.scheduleExact, ``Workgroup.outputExact,
      ``exactUse, ``checkedFirst, ``currentSlots, ``withdrawal, ``absent, ``safeUse, ``LaunchUse.output] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"
  let data ← IO.FS.readFile "requests.json"
  let batch ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Batch)))
  let result := (batch.history.map replay, batch.trials.map inspect)
  IO.FS.writeFile "answers.json" ((toJson result).compress ++ "\n")

end LaunchReplay
