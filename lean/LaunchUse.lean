import Workgroup

/- A CPU simulation is the only modeled action. No observation participates
   in replay of the underlying G1 launch or its output theorem. -/
namespace LaunchUse
open Workgroup

deriving instance DecidableEq for Launch

structure Request (α : Type) where
  scope : String
  action : String
  launch : Launch α
  events : List Event
  deriving DecidableEq

-- The consumer supplies the observation and the current time. Treat each
-- snapshot as authoritative for one atomic transition, never as a lease.
structure Snapshot where
  scope : String
  epoch : Nat
  now : Nat
  issued : Nat
  expires : Nat
  available : Option Nat

variable {α : Type}

def Live (r : Request α) (s : Snapshot) : Prop :=
  r.action = "simulate" ∧ s.scope = r.scope ∧ 0 < s.epoch ∧
  s.issued ≤ s.now ∧ s.now < s.expires ∧ r.launch.slots ≤ s.available.getD 0

instance (r : Request α) (s : Snapshot) : Decidable (Live r s) := by
  unfold Live
  infer_instance

variable [DecidableEq α]

def Stable (approved request : Request α) (checked current : Snapshot) : Prop :=
  approved = request ∧ checked.epoch = current.epoch ∧ checked.now ≤ current.now ∧
  checked.issued ≤ current.issued ∧ Live approved checked ∧ Live request current

instance (a r : Request α) (b c : Snapshot) : Decidable (Stable a r b c) := by
  unfold Stable
  infer_instance

-- Reconstruct the run under the exact current request. Never take a
-- recorded success or a stored output as input.
def simulate (approved request : Request α) (checked current : Snapshot) : Option (State α) :=
  if Stable approved request checked current then
    (Workgroup.run request.launch request.events).toOption
  else none

variable {a r : Request α} {b c : Snapshot} {t : State α}

theorem exactUse :
    simulate a r b c = some t ↔ Stable a r b c ∧ Workgroup.run r.launch r.events = .ok t := by
  unfold simulate
  split
  · rename_i h
    cases Workgroup.run r.launch r.events <;> simp [h, Except.toOption]
  · rename_i h
    simp [h]

-- Every exposed state was already justified at check time.
theorem checkedFirst (success : simulate a r b c = some t) : simulate a a b b = some t := by
  obtain ⟨⟨same, _, _, _, live, _⟩, ran⟩ := exactUse.mp success
  rw [← same] at ran
  exact exactUse.mpr ⟨⟨rfl, rfl, Nat.le_refl _, Nat.le_refl _, live, live⟩, ran⟩

omit [DecidableEq α] in
theorem currentSlots (stable : Stable a r b c) : r.launch.slots ≤ c.available.getD 0 := by
  obtain ⟨_, _, _, _, _, _, _, _, _, _, granted⟩ := stable
  exact granted

theorem withdrawal (lost : c.available.getD 0 < r.launch.slots) :
    simulate a r b c = none := by
  have bad : ¬ Stable a r b c := fun ok => Nat.not_le_of_lt lost (currentSlots ok)
  exact ite_eq_right bad

theorem absent (missing : c.available = none) : simulate a r b c = none := by
  cases h : simulate a r b c with
  | none => rfl
  | some t =>
    have valid := (runExact.mp (exactUse.mp h).2).1
    have lost : c.available.getD 0 < r.launch.slots := by
      rw [missing]
      exact Nat.lt_of_lt_of_le valid.1 valid.2.1
    rw [withdrawal lost] at h
    contradiction

theorem safeUse (success : simulate a r b c = some t) (lane : Lane) (owns : Owns r.launch lane) :
    lane.localId < c.available.getD 0 ∧ (peer r.launch lane).localId < c.available.getD 0 := by
  obtain ⟨stable, ran⟩ := exactUse.mp success
  obtain ⟨_, localSlot, neighbour, _⟩ := Workgroup.safe (runExact.mp ran).1 owns
  have granted := currentSlots stable
  exact ⟨Nat.lt_of_lt_of_le localSlot granted, Nat.lt_of_lt_of_le neighbour granted⟩

theorem output (success : simulate a r b c = some t) (i : Nat) :
    t.output i = if i < r.launch.input.length then
      some (payload r.launch (peer r.launch (owner r.launch i))) else none :=
  outputExact (exactUse.mp success).2 i

end LaunchUse
