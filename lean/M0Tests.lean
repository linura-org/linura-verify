import ArithmeticProofs

namespace M0.Tests

private def overflow : Expr 2 := .add (.byte 255) (.byte 1)
private def underflow : Expr 2 := .sub (.byte 0) (.byte 1)

-- The first fault wins, even when the expression as a whole would fit.
example : run (.result (.sub overflow (.byte 1))) 0 0 = .error .overflow := by rfl
example : run (.result (.add underflow overflow)) 0 0 = .error .underflow := by rfl
example : run (.result (.ifGt overflow underflow (.byte 1) (.byte 2))) 0 0 =
    .error .overflow := by rfl
example : run (.result (.sub underflow overflow)) 0 0 = .error .underflow := by rfl
example : run (.result (.ifGt (.byte 255) underflow overflow overflow)) 0 0 =
    .error .underflow := by rfl

-- The comparison is strict. Only the selected arm executes.
example : run (.result (.ifGt (.slot 0) (.slot 1) overflow (.byte 7))) 9 9 = .ok 7 := by rfl
example : run (.result (.ifGt (.slot 0) (.slot 1) (.byte 8) underflow)) 9 4 = .ok 8 := by rfl

-- An unused binding still evaluates. Later bindings see earlier slots in order.
example : run (.bind underflow (.result (.byte 0))) 2 3 = .error .underflow := by rfl
example : run (.bind (.sub (.slot 0) (.slot 1))
    (.bind (.add (.slot 2) (.slot 1)) (.result (.sub (.slot 3) (.slot 2))))) 5 2 =
    .ok 2 := by rfl

-- Keep these types fixed even if the proof scripts change.
example : Claims Fixtures.creditModel Fixtures.credit Fixtures.creditCases :=
  Fixtures.creditClaims
example : Claims Fixtures.remainingModel Fixtures.remaining Fixtures.remainingCases :=
  Fixtures.remainingClaims
example : ¬ Safe Fixtures.badGuard := Fixtures.badGuard_unsafe

-- A missing or unreachable final guard cannot establish branch coverage.
example : (Body.result (.slot 0) : Program).guardProbe = none := by rfl
example (w : BranchCases) :
    ¬ Domain (.result (.ifGt (.byte 0) (.byte 0) (.byte 1) (.byte 0))) w := by
  rintro ⟨_, probe, hp, ⟨selected, _⟩, _⟩
  change some (.result (.ifGt (.byte 0) (.byte 0) (.byte 1) (.byte 0)) : Program) =
    some probe at hp
  cases hp
  change (Except.ok 0 : Outcome) = .ok 1 at selected
  exact (by decide : (0 : Byte) ≠ 1) (Except.ok.inj selected)

-- Swapping the cases preserves both credit outputs (255) but loses D.
example : ¬ Domain Fixtures.creditModel
    ⟨Fixtures.creditCases.onFalse, Fixtures.creditCases.onTrue⟩ := by
  rintro ⟨_, probe, hp, ⟨selected, _⟩, _⟩
  obtain ⟨_, original, ho, _, ⟨other, _⟩⟩ := Fixtures.creditClaims.domain
  rw [ho] at hp
  cases hp
  have eq : (Except.ok 0 : Outcome) = .ok 1 := other.symm.trans selected
  exact (by decide : (0 : Byte) ≠ 1) (Except.ok.inj eq)

-- A safe, total program can still implement the wrong contract.
example : ¬ Correct Fixtures.remainingModel Fixtures.credit := by
  intro correct
  obtain ⟨v, returned, value⟩ := correct 5 2
  change (Except.ok 3 : Outcome) = .ok v at returned
  cases returned
  exact (by decide : (3 : Byte).val ≠ Fixtures.credit 5 2) value

-- Diagnostic output for review. No admission decision depends on this text.
#print axioms M0.Expr.guardProbe
#print axioms M0.Body.guardProbe
#print axioms Fixtures.creditClaims
#print axioms Fixtures.remainingClaims
#print axioms Fixtures.badGuard_unsafe

end M0.Tests
