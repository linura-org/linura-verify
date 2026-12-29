import A1Entries

namespace Fixtures
open M0 A1

theorem thresholdCorrect : Correct thresholdEntry.model threshold := by
  intro value limit
  change ∃ v : Byte, (if value.val > limit.val then (.ok value : Outcome) else .ok 0) =
    .ok v ∧ v.val = threshold value.val limit.val
  unfold threshold
  cases Nat.decLt limit.val value.val with
  | isTrue over =>
    rw [ite_eq_left over, ite_eq_left over]
    exact ⟨value, rfl, rfl⟩
  | isFalse over =>
    rw [ite_eq_right over, ite_eq_right over]
    exact ⟨0, rfl, rfl⟩

theorem thresholdClaims : Claims thresholdEntry.model thresholdEntry.spec thresholdEntry.cases :=
  thresholdCorrect.claims ⟨byteDomain, _, rfl, ⟨rfl, rfl⟩, ⟨rfl, rfl⟩⟩

end Fixtures
