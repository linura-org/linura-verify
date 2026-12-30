import RelayGraph

namespace A3.Relay.Tests
open M0 F2

-- The imported contract cannot be allowed to leak events on the path to
-- a silent external guarantee.
private def writes : Contract := ⟨fun _ _ => True,
  fun _ _ r t => r = .ok 4 ∧ t = ["write"]⟩

example : ¬ Route (m := 1) (fun _ => writes) (.tail 0 (0,1))
    (fun _ : Fin 2 => 0) (Yields 4) := by
  rintro ⟨_, edge, pre, accepts⟩
  obtain ⟨_, _, _, h⟩ := accepts _ _ (edge.preserves _ _ pre _ _ ⟨rfl,rfl⟩)
  cases h

private def faults : Contract := ⟨fun _ _ => True,
  fun _ _ r t => r = .error .underflow ∧ t = ["stop"]⟩

-- A fault bypasses an unreachable second provider with an impossible precondition.
private def blocked : Contract := ⟨fun _ _ => False, fun _ _ _ _ => False⟩

example : Route (m := 2) (fun i => if i.val == 0 then faults else blocked)
    (.call 0 (0,1) (.tail 1 (1,2))) (fun _ : Fin 2 => 0) (faults.post 0 0) := by
  refine ⟨faults, same _, True.intro, fun _ _ h => h, ?_⟩
  intro _ _ bad
  cases bad.1

example : ¬ Refines (totalContract A2.v1) exactSum := by
  intro edge
  obtain ⟨_, h, eq, _⟩ := edge.preserves 5 3 (by decide : 5 + 3 ≤ (255 : Nat))
    (.ok 2) [] ⟨2,rfl,rfl,rfl⟩
  have wrong : (2 : Nat) = 8 := (congrArg Fin.val (Except.ok.inj eq)).trans h
  cases wrong

example : ¬ Refines exactSum (totalContract Fixtures.credit) := narrowCreditFails
example : (0 : Nat) = altered 8 5 := rfl
example : (3 : Nat) = distance 8 5 := rfl

end A3.Relay.Tests
