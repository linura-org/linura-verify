import ReplicatedRetry
import Lean

open Lean LogRetry ReplicatedRetry

namespace ReplicaTests

-- Count commands and run a noncommutative register. Empty commands reset it.
abbrev Machine := Nat × Nat

def update (s : Machine) (body : Payload) : Machine :=
  (s.1 + 1, match body with
    | [] => 0
    | factor :: terms => factor * s.2 + terms.sum)

def initial : Machine := (0, 0)
def write (body : Payload) : Delivery := ⟨0, body, ⟨.published, [0, 1]⟩, false⟩
def start := restore update initial []

-- Progress alone cannot show agreement without a single authentic writer.
theorem fork :
    (run update initial start [write [1, 2]]).log.length =
      (run update initial start [write [1, 3]]).log.length ∧
    (run update initial start [write [1, 2]]).value ≠
      (run update initial start [write [1, 3]]).value := by decide

theorem lost :
    (run update initial start [write [1, 2], write [1, 2]]).value = (1, 2) ∧
    (run update initial start [write [1, 2], write [1, 2]]).value ≠ (2, 4) := by decide

structure Action where
  cut : Nat
  restarts : List Nat
  reboot : Bool
  deriving FromJson

structure Message where
  slot : Nat
  body : Payload
  action : Action
  deriving FromJson

structure Peer where
  old : Log
  messages : List Message
  retries : List (List Action)
  deriving FromJson

structure Trial where
  history : Log
  peers : List Peer
  deriving FromJson

def attempt (a : Action) : Attempt :=
  ⟨if a.cut = 2 then .published else .during a.cut, a.restarts⟩

def delivery (m : Message) : Delivery :=
  ⟨m.slot, m.body, attempt m.action, m.action.reboot⟩

def response : Reply → Nat
  | .stored => 0
  | .pending => 1
  | .duplicate => 2
  | .conflict => 3
  | .gap => 4

def view (s : Replica Machine) := (s.log, s.value)

def trace (s : Replica Machine) : List Delivery → List (Nat × Log × Machine)
  | [] => []
  | m :: rest =>
    let next := receive update initial s m
    (response (answer s.log m), view next) :: trace next rest

def inspect (history : Log) (p : Peer) :=
  let messages := p.messages.map delivery
  let plan : Plan := fun i =>
    ((p.retries.drop i).head?.getD []).map fun a => ⟨attempt a, a.reboot⟩
  let original := restore update initial p.old
  let before := run update initial original messages
  let after := repair update initial history plan before
  let eligible := applicable update initial history p.old messages plan
  let fixes := resend plan before.log.length (history.drop before.log.length)
  (view original, trace original messages, view before, eligible, view after, trace before fixes)

-- JSON transport is outside the simulated transition and theorem dependency closure.
def encode (history : Log) (p : Peer) : Json :=
  let (original, replies, before, eligible, after, fixes) := inspect history p
  .arr #[toJson original, toJson replies, toJson before, toJson eligible, toJson after, toJson fixes]

run_cmd do
  for root in [``ReplicatedRetry.receive, ``ReplicatedRetry.stored, ``effect, ``one, ``keepsPrefix,
      ``preserved, ``agreement, ``batchEffect, ``catchUp, ``convergence, ``checkedRepair,
      ``fork, ``lost, ``inspect] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

end ReplicaTests

def main : IO Unit := do
  let data ← IO.FS.readFile "replicas.json"
  let trials ← IO.ofExcept (Json.parse data >>= (fromJson? (α := List ReplicaTests.Trial)))
  for t in trials do
    IO.println (toJson (t.peers.map (ReplicaTests.encode t.history))).compress
