import R0
import M0Claims

namespace R0

/-- One source unit and one specification, with all six obligations. -/
structure Verified (text : String) (f : Function) (p : M0.Program)
    (spec : Nat → Nat → Nat) (cases : M0.BranchCases) : Prop where
  mapping : Corresponds text f p
  model : M0.Claims p spec cases
  returns : ∀ x y, ∃ v : M0.Byte, Executes f x y (.ok v) [] ∧ v.val = spec x.val y.val

theorem compose (text : String) (f : Function) (p : M0.Program)
    (spec : Nat → Nat → Nat) (cases : M0.BranchCases)
    (mapping : Corresponds text f p) (model : M0.Claims p spec cases) :
    Verified text f p spec cases := by
  refine ⟨mapping, model, ?_⟩
  intro x y
  obtain ⟨v, hv, correct⟩ := model.functional x y
  obtain ⟨result, events, execution⟩ := mapping.progress x y
  have same := (mapping.preservation x y result events execution).1
  exact ⟨v, ⟨execution.1.trans (same.trans hv), rfl⟩, correct⟩

/-- The complete set of observations, including progress. The reverse
    implication requires a real execution even if the relation is empty. -/
def Behavior (step : M0.Byte → M0.Byte → M0.Outcome → List String → Prop)
    (spec : Nat → Nat → Nat) : Prop :=
  ∀ x y : Fin 256, ∃ v : Fin 256, v.val = spec x.val y.val ∧
    ∀ result events, step x y result events ↔ result = .ok v ∧ events = []

/-- A caller needs no model, proof packet, branch cases or internal premises. -/
def Guarantee (text : String) (f : Function) (spec : Nat → Nat → Nat) : Prop :=
  f.render = text ∧ Behavior (Executes f) spec

theorem observable (text : String) (f : Function) (p : M0.Program)
    (spec : Nat → Nat → Nat) (cases : M0.BranchCases)
    (verified : Verified text f p spec cases) : Guarantee text f spec := by
  refine ⟨verified.mapping.exactSource, ?_⟩
  intro x y
  obtain ⟨v, execution, correct⟩ := verified.returns x y
  refine ⟨v, correct, ?_⟩
  intro result events
  constructor
  · intro other
    have actual := verified.mapping.preservation x y result events other
    have expected := verified.mapping.preservation x y (.ok v) [] execution
    exact ⟨actual.1.trans expected.1.symm, actual.2⟩
  · rintro ⟨rfl, rfl⟩
    exact execution

end R0
