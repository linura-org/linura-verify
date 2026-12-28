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

end R0
