import Arithmetic
import ArithmeticModels

namespace Fixtures
open M0

theorem creditCorrect : Correct creditModel credit := by
  intro used amount
  have bound : used.val ≤ 255 := Nat.le_of_lt_succ used.isLt
  have fill : used.val + (255 - used.val) = 255 := Nat.add_sub_of_le bound
  let room : Byte := ⟨255 - used.val, Nat.lt_of_le_of_lt (Nat.sub_le _ _) (by decide)⟩
  have fits : checkedSub 255 used = .ok room := by
    have h : ¬ used.val > (255 : Byte).val := Nat.not_lt_of_ge bound
    rw [checkedSub, ite_eq_right h]
    rfl
  let env : Env 2 := fun i => if i.val = 0 then used else amount
  have init : Expr.eval env (.sub (.byte 255) (.slot 0)) = .ok room := fits
  unfold run creditModel creditWithLimit
  rw [Body.eval_bind_ok init]
  change ∃ v : Byte, (if amount.val > 255 - used.val then (.ok 255 : Outcome)
    else checkedAdd used amount) = .ok v ∧ v.val = min 255 (used.val + amount.val)
  cases Nat.decLt (255 - used.val) amount.val with
  | isTrue over =>
    rw [ite_eq_left over]
    have large : 255 ≤ used.val + amount.val := calc
      255 = used.val + (255 - used.val) := fill.symm
      _ ≤ _ := Nat.add_le_add (Nat.le_refl _) (Nat.le_of_lt over)
    exact ⟨255, rfl, (Nat.min_eq_left large).symm⟩
  | isFalse over =>
    have small : used.val + amount.val ≤ 255 := calc
      used.val + amount.val ≤ used.val + (255 - used.val) :=
        Nat.add_le_add (Nat.le_refl _) (Nat.le_of_not_gt over)
      _ = 255 := fill
    have h := Nat.lt_succ_of_le small
    rw [ite_eq_right over, checkedAdd, dite_eq_left h]
    exact ⟨⟨_, h⟩, rfl, (Nat.min_eq_right small).symm⟩

theorem remainingCorrect : Correct remainingModel remaining := by
  intro balance debit
  change ∃ v : Byte, (if debit.val > balance.val then (.ok 0 : Outcome)
    else checkedSub balance debit) = .ok v ∧ v.val = balance.val - debit.val
  cases Nat.decLt balance.val debit.val with
  | isTrue under =>
    rw [ite_eq_left under]
    exact ⟨0, rfl, (Nat.sub_eq_zero_of_le (Nat.le_of_lt under)).symm⟩
  | isFalse under =>
    rw [ite_eq_right under, checkedSub, ite_eq_right under]
    exact ⟨_, rfl, rfl⟩

theorem creditClaims : Claims creditModel credit creditCases where
  domain := ⟨byteDomain, _, rfl, ⟨rfl, rfl⟩, ⟨rfl, rfl⟩⟩
  total := total _
  safe := creditCorrect.safe
  functional := creditCorrect
  effectFree := by unfold creditModel creditWithLimit; repeat constructor

theorem remainingClaims : Claims remainingModel remaining remainingCases where
  domain := ⟨byteDomain, _, rfl, ⟨rfl, rfl⟩, ⟨rfl, rfl⟩⟩
  total := total _
  safe := remainingCorrect.safe
  functional := remainingCorrect
  effectFree := by unfold remainingModel; repeat constructor

theorem badGuard_overflows : run badGuard 0 0 = .error .overflow := by rfl

theorem badGuard_unsafe : ¬ Safe badGuard :=
  fun safe => safe 0 0 .overflow badGuard_overflows

end Fixtures
