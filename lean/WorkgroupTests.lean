import Workgroup
import Lean

open Lean Workgroup

deriving instance FromJson for Launch
deriving instance FromJson for Lane
deriving instance FromJson for Event

namespace WorkgroupTests

structure Trial where
  launch : Launch Nat
  events : List Event
  deriving FromJson

private def reason : Fault → String
  | .launch => "launch"
  | .budget => "budget"
  | .lane => "lane"
  | .duplicate => "duplicate"
  | .barrier => "barrier"
  | .incomplete => "incomplete"

def inspect (t : Trial) : String × List (Option Nat) :=
  match Workgroup.run t.launch t.events with
  | .error e => (reason e, [])
  | .ok s => ("ok", (List.range t.launch.capacity).map s.output)

def tile : Launch Nat := ⟨[2], 99, 2, 1, 2, 2⟩
def load (id : Nat) : Event := ⟨⟨0, id⟩, false⟩
def store (id : Nat) : Event := ⟨⟨0, id⟩, true⟩

-- The first output must read the padded second slot. Spare capacity stays untouched.
theorem partialGroup :
    inspect ⟨tile, [load 1, load 0, store 0, store 1]⟩ =
      ("ok", [some 99, none]) := by decide

-- Lane 0's peer already arrived. The missing padded lane still blocks release.
theorem divergent :
    inspect ⟨⟨[2, 4], 99, 2, 1, 3, 3⟩, [load 0, load 1, store 0, load 2, store 1, store 2]⟩ =
      ("barrier", []) := by decide

theorem undersized :
    inspect ⟨{tile with slots := 1}, []⟩ = ("launch", []) := by decide

run_cmd do
  for root in [``Workgroup.run, ``Workgroup.safe, ``coverage, ``Workgroup.unique,
      ``padded, ``invalidLaunch, ``mustWait, ``stepExact, ``runExact, ``Workgroup.sound, ``outputExact,
      ``barrier, ``participation, ``completeEvents, ``scheduleExact, ``scheduleIndependent,
      ``partialGroup, ``divergent, ``undersized] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

end WorkgroupTests

def main : IO Unit := do
  let data ← IO.FS.readFile "grid.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array WorkgroupTests.Trial)))
  for i in [:trials.size] do
    let some t := trials[i]? | throw (IO.userError "incomplete grid corpus")
    IO.println (toJson (i, WorkgroupTests.inspect t)).compress
