import A3Distance

namespace A3.Tests

-- The converse would require defined behavior even outside the old domain.
example : ¬ Refines exactSum (totalContract Fixtures.credit) := by
  intro edge
  exact (by decide : ¬ 254 + 2 ≤ (255 : Nat)) (edge.accepts 254 2 True.intro)

-- Both original arguments are legal bytes. Feeding the first result to
-- both slots instead of using the complementary difference breaks the bound.
example : ¬ Connects A2.availableSpec A2.availableSpec exactSum distance := by
  intro h
  exact (by decide : ¬ 255 + 255 ≤ (255 : Nat)) (h 255 0 255 255 rfl rfl).1

-- Preserving only the domain does not justify a provider with extra effects.
private def writes : Contract :=
  ⟨exactSum.pre, fun _ _ _ events => events = ["write"]⟩

example : ¬ Refines writes exactSum := by
  intro edge
  obtain ⟨_, _, _, impossible⟩ := edge.preserves 0 0 (by decide : 0 + 0 ≤ (255 : Nat)) (.ok 0) ["write"] rfl
  cases impossible

-- An empty implementation cannot discharge a nonempty contract.
example : ¬ Meets (fun _ _ _ _ => False) exactSum := by
  intro h
  obtain ⟨_, _, impossible⟩ := (h 0 0 (by decide : 0 + 0 ≤ (255 : Nat))).1
  exact impossible

-- Propagate the first fault without running the continuation.
example : chain (fun r t => r = .error .overflow ∧ t = ["first"])
    (fun _ _ _ => False) (.error .overflow) ["first"] :=
  .inl ⟨.overflow, ⟨rfl, rfl⟩, rfl⟩

end A3.Tests
