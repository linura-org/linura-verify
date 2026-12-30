import FifoProgress

open Lean FifoProgress

run_cmd do
  for root in [``refines, ``bounded, ``firstExact, ``checkExact, ``waiting,
      ``progress, ``afterPush, ``monitored, ``starvation] do
    for ax in (← Lean.collectAxioms root) do
      if ax != ``propext then throwError "disallowed axiom {ax} in {root}"

private def clock (ticks : List Tick) : Clock := fun t => ticks[t]?.getD .idle

-- Both disjoint pairs contain a service. The middle sliding window does not.
example : check (clock [.service, .idle, .idle, .service]) 2 4 = false := rfl
example : check (clock [.idle]) 2 1 = true := rfl
example : check (clock [.idle, .idle]) 2 2 = false := rfl

-- All three items compare equal. The last occurrence needs all six ticks.
private def slow : Machine :=
  ⟨3, [7, 7, 7], clock [.offer 8, .service, .offer 9, .service, .idle, .service]⟩
example : check slow.clock 2 6 = true := rfl
example : Delivered slow 2 7 5 := ⟨rfl, rfl, rfl⟩
example : ¬ Delivered slow 2 7 1 := fun h => (by decide : (0 : Nat) ≠ 2) h.1
example : (state slow 6).queue = [9] := rfl

private structure Trial where
  capacity : Nat
  ahead : List Nat
  item : Nat
  gap : Nat
  ticks : List Tick
  deriving FromJson

private def observe (trial : Trial) : IO (String × Option Nat × List Nat × List Nat) := do
  let cap := trial.capacity
  let rank := trial.ahead.length
  if cap = 0 || rank > cap || trial.gap = 0 then return ("invalid", none, [], [])
  let seed := advance cap ⟨trial.ahead, 0⟩ (.offer trial.item)
  if rank = cap then return ("full", none, [], seed.queue)
  let m : Machine := ⟨cap, seed.queue, clock trial.ticks⟩
  let deadline := (rank + 1) * trial.gap
  let horizon := min trial.ticks.length deadline
  let result := if horizon < deadline then "short" else
    if check m.clock trial.gap horizon then "covered" else "gap"
  let mut served := none
  let mut popped : Array Nat := #[]
  for t in [:horizon] do
    let s := state m t
    let next := state m (t + 1)
    if s.queue.length > cap || s.popped != popped.size then throw (IO.userError "bad FIFO state")
    if let some a := action cap s (m.clock t) then
      unless FifoHistory.step cap s.queue a == some next.queue do
        throw (IO.userError "not a C1 transition")
      if let .pop (some x) := a then
        if s.popped == rank then
          if x != trial.item then throw (IO.userError "wrong target occurrence")
          served := some (t + 1)
        popped := popped.push x
  let last := state m horizon
  if last.queue.length > cap || last.popped != popped.size then throw (IO.userError "bad final state")
  if result == "covered" && served.isNone then throw (IO.userError "missed service deadline")
  return (result, served, popped.toList, last.queue)

def main : IO Unit := do
  let data ← IO.FS.readFile "progress.json"
  let inputs ← IO.ofExcept (Json.parse data >>= (fromJson? (α := Array Trial)))
  for i in [:inputs.size] do
    let some input := inputs[i]? | throw (IO.userError "missing schedule")
    let (result, served, popped, queue) ← observe input
    IO.println (Json.mkObj [("caseId", toJson i), ("result", toJson result),
      ("served", toJson served), ("popped", toJson popped), ("queue", toJson queue)]).compress
