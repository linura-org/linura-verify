import A2Contracts

namespace A2
open M0

/-- The replacement takes the zero arm at equality, unlike the original. -/
theorem strictCorrect : Correct replacement.model replacement.spec := by
  intro x y
  change ∃ v : Byte, (if x.val > y.val then checkedSub x y else .ok 0) = .ok v ∧
    v.val = x.val - y.val
  cases Nat.decLt y.val x.val with
  | isTrue h =>
    have safe : ¬ y.val > x.val := Nat.not_lt_of_ge (Nat.le_of_lt h)
    rw [ite_eq_left h, checkedSub, ite_eq_right safe]
    exact ⟨_, rfl, rfl⟩
  | isFalse h =>
    rw [ite_eq_right h]
    exact ⟨0, rfl, (Nat.sub_eq_zero_of_le (Nat.le_of_not_gt h)).symm⟩

theorem strictClaims : Claims replacement.model replacement.spec replacement.cases :=
  strictCorrect.claims ⟨byteDomain, _, rfl, ⟨rfl, rfl⟩, ⟨rfl, rfl⟩⟩

end A2
