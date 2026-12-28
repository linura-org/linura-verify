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

-- Diagnostic output for review. No admission decision depends on this text.
#print axioms Fixtures.creditCorrect
#print axioms Fixtures.remainingCorrect
#print axioms Fixtures.creditClaims
#print axioms Fixtures.remainingClaims
#print axioms Fixtures.badGuard_unsafe

end M0.Tests
