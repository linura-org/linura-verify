import F2Artifact

namespace F2.Tests

-- A nested, noncommutative caller retains the first return and both inputs.
private def minus : R0.Function :=
  ⟨"minus", "x", "y", .tail (.minus (.use 0) (.use 1))⟩
private def plus : R0.Function :=
  ⟨"plus", "x", "y", .tail (.plus (.use 0) (.use 1))⟩
private def units : Source 2 := .leaf (.leaf .empty minus) plus
private def nested : Source 3 :=
  .link units (.call 0 (0, 1) (.call 1 (0, 0) (.tail 0 (3, 2))))

example : run (compile nested) 2 10 3 = .ok 13 := rfl
example : run (compile nested) 2 200 250 = .error .underflow := rfl
example : run (compile nested) 2 200 2 = .error .overflow := rfl
example : run (compile (.link units (.tail 0 (1, 0)))) 2 9 3 = .error .underflow := rfl
example : run (compile (.link units (.tail 0 (1, 1)))) 2 9 3 = .ok 0 := rfl

-- The top result alone cannot distinguish a swap of the two exports.
private def original := compile (graph Sources.remaining)
example : run original 1 7 2 = .ok 5 := rfl
example : run original 2 7 2 = .ok 0 := rfl
example : run original 4 7 2 = .ok 5 := rfl
example : ¬ steps (run original 4) 7 2 (.ok 5) ["extra"] := by
  intro h
  cases h.2

end F2.Tests
