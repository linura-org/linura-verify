import F1Artifact

namespace F1.Tests
open M0

private def overflow : Expr 2 := .add (.byte 255) (.byte 1)
private def underflow : Expr 2 := .sub (.byte 0) (.byte 1)

example : slotText 0 = "0" := rfl
example : slotText 256 = "256" := rfl
example : artifact (compile Sources.credit) =
    "F1/v1\npush 255\nload 0\nsub.checked\nstore\nload 1\nload 2\nif.gt\npush 255\nelse\nload 0\nload 1\nadd.checked\nend\nreturn\n" := rfl

-- Prior operands survive nested evaluation. Order also fixes the first fault.
example : run (lower (.result (.sub overflow underflow))) 0 0 = .error .overflow := rfl
example : run (lower (.result (.add underflow overflow))) 0 0 = .error .underflow := rfl
example : run (lower (.bind underflow (.result (.byte 7)))) 0 0 = .error .underflow := rfl
example : run (lower (.result (.sub (.byte 10) (.sub (.byte 8) (.byte 5))))) 0 0 = .ok 7 := rfl
example : run (lower (.result (.ifGt (.byte 2) (.byte 2) overflow (.byte 6)))) 0 0 = .ok 6 := rfl
example : run (lower (.result (.ifGt (.byte 3) (.byte 2) (.byte 7) underflow))) 0 0 = .ok 7 := rfl
example : run (compile Sources.credit) 254 2 = .ok 255 := rfl
example : ¬ Executes (compile Sources.credit) 254 2 (.ok 255) ["write"] := by
  intro h
  cases h.2

end F1.Tests
