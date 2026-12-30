import LogRetry
import Lean

open Lean LogRetry PrefixLog

namespace LogRetryTests

def lost : Attempt := ⟨.published, [1, 0]⟩

theorem lostReply : attempts [[7]] 1 [4] [lost, lost] = [[7], [4]] ∧
    attempts [[7]] 1 [4] [lost, lost] ≠ [[7], [4], [4]] := by decide

theorem changed : (submit [[7], [4]] 1 [3] lost).1 = .conflict := by decide

run_cmd do
  for root in [``nextSlot, ``stale, ``replay, ``LogRetry.unchanged, ``once, ``lostReply, ``changed] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

structure Trial where
  old : Log
  slot : Nat
  payload : Payload
  cuts : List Nat
  deriving FromJson

def response : Reply → Nat
  | .stored => 0
  | .pending => 1
  | .duplicate => 2
  | .conflict => 3
  | .gap => 4

def trace (t : Trial) : Json := Id.run do
  let mut xs := t.old
  let mut replies := #[]
  for c in t.cuts do
    let cut := if c = 2 then Cut.published else Cut.during c
    let (answer, disk) := submit xs t.slot t.payload ⟨cut, [0, 1, 0]⟩
    xs := observe disk
    replies := replies.push (toJson (response answer, xs))
  return toJson replies

end LogRetryTests

def main : IO Unit := do
  let data ← IO.FS.readFile "retries.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array LogRetryTests.Trial)))
  for t in trials do IO.println (LogRetryTests.trace t).compress
