import SourceClaims
import SourceUnits
import Arithmetic

namespace R0.Tests

-- Q03. A byte-valued implementation satisfies the range check everywhere.
-- Its single return at the lower endpoint contradicts the required value.
example : ¬ Behavior (fun _ _ r e => r = .ok 255 ∧ e = []) Fixtures.credit := by
  intro h
  obtain ⟨_, value, obs⟩ := h 0 0
  have eq := Except.ok.inj ((obs (.ok 255) []).mp ⟨rfl, rfl⟩).1
  exact (by decide : (255 : M0.Byte).val ≠ Fixtures.credit 0 0) ((congrArg Fin.val eq).trans value)

-- Q04. Deleting even one input pair is observable, including a boundary.
example (f : Function) (spec : Nat → Nat → Nat) (a b : M0.Byte) :
    ¬ Behavior (fun x y r e => (x ≠ a ∨ y ≠ b) ∧ Executes f x y r e) spec := by
  intro h
  obtain ⟨v, _, obs⟩ := h a b
  have missing := ((obs (.ok v) []).mpr ⟨rfl, rfl⟩).1
  exact missing.elim (fun ne => ne rfl) (fun ne => ne rfl)

-- Q21. Universal preservation alone would be vacuous for the empty relation.
example (spec : Nat → Nat → Nat) : ¬ Behavior (fun _ _ _ _ => False) spec := by
  intro h
  obtain ⟨v, _, obs⟩ := h 255 255
  exact (obs (.ok v) []).mpr ⟨rfl, rfl⟩

-- An execution with reversed operands is distinguishable at (5, 2).
example : ¬ Behavior (fun x y => Executes Sources.remaining y x) Fixtures.remaining := by
  intro h
  obtain ⟨_, value, obs⟩ := h 5 2
  have eq := Except.ok.inj ((obs (.ok 0) []).mp ⟨rfl, rfl⟩).1
  exact (by decide : (0 : M0.Byte).val ≠ Fixtures.remaining 5 2) ((congrArg Fin.val eq).trans value)

-- Keeping every normal execution is insufficient if a second outcome is possible.
example (f : Function) (spec : Nat → Nat → Nat) :
    ¬ Behavior (fun x y r e => Executes f x y r e ∨ r = .error .overflow) spec := by
  intro h
  obtain ⟨_, _, obs⟩ := h 254 2
  cases ((obs (.error .overflow) []).mp (.inr rfl)).1

example (f : Function) (spec : Nat → Nat → Nat) :
    ¬ Behavior (fun x y r e => Executes f x y r e ∨ e = ["write"]) spec := by
  intro h
  obtain ⟨v, _, obs⟩ := h 0 0
  cases ((obs (.ok v) ["write"]).mp (.inr rfl)).2

end R0.Tests
