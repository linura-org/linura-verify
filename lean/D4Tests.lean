import D4

namespace D4.Tests

example : reserve 0 (1, 1) = .error .zero := rfl
example : reserve 32 (0, 1) = .error .zero := rfl
example : reserve 32 (1, 0) = .error .zero := rfl
example : reserve (maxOffset + 1) (1, 1) = .error .overflow := rfl
-- Each region separately fits the address space. The end of the second does not.
example : reserve maxOffset (268435454, 1) = .ok (4294967264, 4294967280) := rfl
example : reserve maxOffset (268435455, 1) = .error .overflow := rfl
example : reserve maxOffset (1, 268435455) = .error .overflow := rfl
example : reserve 207 (6, 7) = .error .overBudget := rfl
example : reserve 208 (6, 7) = .ok (96, 208) := rfl
example : reserve 208 (3, 8) = .ok (48, 176) := rfl
example : ready 208 [(1, 1), (6, 7), (1, 13)] = false := rfl
example : stop 5 = start 6 ∧ stop 12 = 208 := ⟨rfl, rfl⟩

-- The two peaks can have the same sum and still require different layouts.
example : (layout (3, 8)).2 = (layout (8, 3)).2 := rfl
example : layout (3, 8) ≠ layout (8, 3) := by decide

end D4.Tests
