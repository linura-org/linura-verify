import ReplicatedRetry
import Lean

/- All members must converge to the same pinned history before publication.
   The transport supplies the membership and the observed publication cuts. -/
namespace DistributedProtocol
open LogRetry ReplicatedRetry

def tagged (epoch : Nat) (body : Payload) : Payload := epoch :: body

theorem identity (e f : Nat) (x y : Payload) :
    tagged e x = tagged f y ↔ e = f ∧ x = y := by
  simp only [tagged, List.cons.injEq]

structure Peer where
  prior : Log
  ready : List Bool
  deriving Lean.FromJson

structure Batch where
  history : Log
  peers : List Peer
  deriving Lean.FromJson

def plan (p : Peer) : Plan := fun i =>
  if (p.ready.drop i).head?.getD false then [⟨⟨.published, [0,1]⟩, true⟩]
  else [⟨⟨.during 1, [0]⟩, true⟩]

variable {α : Type} (step : α → Payload → α) (initial : α)

def eligible (history : Log) (p : Peer) : Bool :=
  applicable step initial history p.prior [] (plan p)

def recover (history : Log) (p : Peer) : Replica α :=
  repair step initial history (plan p) (restore step initial p.prior)

def publish (b : Batch) : Option (List (Replica α)) :=
  if !b.peers.isEmpty && b.peers.all (eligible step initial b.history) then
    some (b.peers.map (recover step initial b.history))
  else none

private theorem each {ps : List Peer} {test : Peer → Bool} (h : ps.all test = true)
    (p : Peer) (m : p ∈ ps) : test p = true := by
  induction ps with
  | nil => contradiction
  | cons x xs ih =>
    rw [List.all_cons, Bool.and_eq_true_iff] at h
    cases m with
    | head => exact h.1
    | tail _ rest => exact ih h.2 rest

theorem unanimous (b : Batch) (out : List (Replica α))
    (ok : publish step initial b = some out) :
    b.peers.isEmpty = false ∧ out = b.peers.map (recover step initial b.history) ∧
    ∀ p ∈ b.peers, p.prior <+: b.history ∧
      recover step initial b.history p = restore step initial b.history := by
  unfold publish at ok
  split at ok
  · rename_i h
    simp only [Bool.and_eq_true, Bool.not_eq_true'] at h
    refine ⟨h.1, (Option.some.inj ok).symm, ?_⟩
    intro p mem
    have checked := each h.2 p mem
    have exactRepair := checkedRepair step initial b.history p.prior [] (plan p) checked
    simp only [eligible, applicable, Bool.and_eq_true, decide_eq_true_eq] at checked
    have shorter := List.take_prefix p.prior.length b.history
    exact ⟨checked.1.1.symm ▸ shorter, exactRepair⟩
  · contradiction

theorem refusal (b : Batch) (p : Peer) (mem : p ∈ b.peers)
    (blocked : eligible step initial b.history p = false) :
    publish step initial b = none := by
  unfold publish
  split
  · rename_i h
    have yes := each (Bool.and_eq_true_iff.mp h).2 p mem
    rw [blocked] at yes
    contradiction
  · rfl

-- The typed wire contains epoch/payload pairs, not bare application bytes.
structure WirePeer where
  prior : List (Nat × Payload)
  ready : List Bool
  deriving Lean.FromJson

structure Wire where
  history : List (Nat × Payload)
  peers : List WirePeer
  deriving Lean.FromJson

def decode (w : Wire) : Batch :=
  let encode := fun (rows : List (Nat × Payload)) => rows.map fun row => tagged row.1 row.2
  ⟨encode w.history, w.peers.map fun p => ⟨encode p.prior, p.ready⟩⟩

end DistributedProtocol

open Lean DistributedProtocol

run_cmd do
  for root in [``DistributedProtocol.identity, ``decode, ``publish, ``unanimous, ``refusal] do
    for ax in (← collectAxioms root) do
      if ax != ``propext then throwError "unexpected axiom {ax} in {root}"

def main : IO Unit := do
  let text ← IO.FS.readFile "distributed.json"
  let trials ← IO.ofExcept (Json.parse text >>= (fromJson? (α := List Wire)))
  let observe := fun b =>
    (publish (fun n _ => n + 1) 0 (decode b)).map (fun states => states.map fun s => (s.log, s.value))
  IO.println (toJson (trials.map observe)).compress
