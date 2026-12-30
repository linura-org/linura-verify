import Lean
import PrefixLog

open Lean PrefixLog

namespace PrefixLogTests

def exposed : Disk Nat :=
  restart (append [9] [4, 5, 6] (.during 3)) [1, 1]

-- A reader ignoring the watermark exposes a record even after two trims.
theorem repeatedCrash :
    exposed.data = [9, 4] ∧ observe exposed = [9] ∧ exposed.data ≠ observe exposed := by
  decide

-- Publishing a watermark before the final record persists violates fits.
theorem torn : ¬ (3 ≤ ([8, 9] : List Nat).length) := by decide

run_cmd do
  for root in [``written, ``unchanged, ``remaining, ``interrupted, ``finish, ``idempotent,
               ``repeated, ``atomicAppend, ``repeatedCrash, ``torn] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

structure Trial where
  old : List Nat
  batch : List Nat
  staged : Nat
  published : Bool
  steps : List Nat
  deriving FromJson

def inspect (t : Trial) : Json :=
  let cut := if t.published then Cut.published else Cut.during t.staged
  let d := append t.old t.batch cut
  let interruptedDisk := restart d t.steps
  let done := recover interruptedDisk
  toJson [d.data, observe d, interruptedDisk.data, observe interruptedDisk,
          done.data, (recover done).data]

end PrefixLogTests

def main : IO Unit := do
  let data ← IO.FS.readFile "cuts.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array PrefixLogTests.Trial)))
  for t in trials do
    IO.println (PrefixLogTests.inspect t).compress
