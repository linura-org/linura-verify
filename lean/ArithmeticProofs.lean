import Arithmetic
import ArithmeticModels
import M0Claims

namespace Fixtures
open M0

theorem creditCorrect : Correct creditModel credit := by
  intro used amount
  let room : Byte := ⟨255 - used.val, by omega⟩
  have fits : checkedSub 255 used = .ok room := by
    have h : ¬ used.val > (255 : Byte).val := by
      change ¬ used.val > 255
      omega
    rw [checkedSub, ite_eq_right h]
    rfl
  let env : Env 2 := fun i => if i.val = 0 then used else amount
  have init : Expr.eval env (.sub (.byte 255) (.slot 0)) = .ok room := fits
  unfold run creditModel creditWithLimit
  rw [Body.eval_bind_ok init]
  change ∃ v : Byte, (if amount.val > 255 - used.val then (.ok 255 : Outcome)
    else checkedAdd used amount) = .ok v ∧ v.val = min 255 (used.val + amount.val)
  by_cases over : amount.val > 255 - used.val
  · rw [ite_eq_left over]
    refine ⟨255, rfl, ?_⟩
    change 255 = min 255 (used.val + amount.val)
    omega
  · have h : used.val + amount.val < 256 := by omega
    rw [ite_eq_right over, checkedAdd, dite_eq_left h]
    refine ⟨⟨_, h⟩, rfl, ?_⟩
    change used.val + amount.val = min 255 (used.val + amount.val)
    omega

theorem remainingCorrect : Correct remainingModel remaining := by
  intro balance debit
  change ∃ v : Byte, (if debit.val > balance.val then (.ok 0 : Outcome)
    else checkedSub balance debit) = .ok v ∧ v.val = balance.val - debit.val
  by_cases under : debit.val > balance.val
  · rw [ite_eq_left under]
    refine ⟨0, rfl, ?_⟩
    change 0 = balance.val - debit.val
    omega
  · rw [ite_eq_right under, checkedSub, ite_eq_right under]
    exact ⟨_, rfl, rfl⟩

theorem creditClaims : Claims creditModel credit where
  domain := ⟨byteDomain, _, rfl, ⟨254, 2, rfl⟩, ⟨254, 1, rfl⟩⟩
  total := total _
  safe := creditCorrect.safe
  functional := creditCorrect
  effectFree := by unfold creditModel creditWithLimit; repeat constructor

theorem remainingClaims : Claims remainingModel remaining where
  domain := ⟨byteDomain, _, rfl, ⟨2, 5, rfl⟩, ⟨5, 2, rfl⟩⟩
  total := total _
  safe := remainingCorrect.safe
  functional := remainingCorrect
  effectFree := by unfold remainingModel; repeat constructor

theorem badGuard_overflows : run badGuard 0 0 = .error .overflow := by rfl

theorem badGuard_unsafe : ¬ Safe badGuard :=
  fun safe => safe 0 0 .overflow badGuard_overflows

end Fixtures
