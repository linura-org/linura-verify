import A3Composition

namespace A3
open M0

def exactSum : Contract :=
  ⟨fun a b => a.val + b.val ≤ 255, fun a b => Yields (a.val + b.val)⟩

theorem creditRefines : Refines (totalContract Fixtures.credit) exactSum := by
  refine ⟨fun _ _ _ => True.intro, ?_⟩
  intro a b bound r t obs
  change a.val + b.val ≤ 255 at bound
  obtain ⟨v, value, same, empty⟩ := obs
  exact ⟨v, value.trans (Nat.min_eq_right bound), same, empty⟩

theorem narrowCreditFails : ¬ Refines exactSum (totalContract Fixtures.credit) := by
  intro edge
  exact (by decide : ¬ 254 + 2 ≤ (255 : Nat)) (edge.accepts 254 2 True.intro)

def distance : A2.Spec := fun x y => if x > y then x - y else y - x

theorem routes : Connects A2.availableSpec A2.shortfallSpec exactSum distance := by
  intro x y a b ha hb
  have sum : a.val + b.val = distance x.val y.val ∧ a.val + b.val ≤ 255 := by
    rw [ha, hb]
    unfold A2.availableSpec A2.shortfallSpec distance
    cases Nat.decLt y.val x.val with
    | isTrue h =>
      rw [ite_eq_left h, Nat.sub_eq_zero_of_le (Nat.le_of_lt h), Nat.add_zero]
      exact ⟨rfl, Nat.le_trans (Nat.sub_le _ _) (Nat.le_of_lt_succ x.isLt)⟩
    | isFalse h =>
      rw [ite_eq_right h, Nat.sub_eq_zero_of_le (Nat.le_of_not_gt h), Nat.zero_add]
      exact ⟨rfl, Nat.le_trans (Nat.sub_le _ _) (Nat.le_of_lt_succ y.isLt)⟩
  refine ⟨sum.2, ?_⟩
  intro r t obs
  rw [← sum.1]
  exact obs

def render : String :=
  "pub fn distance(x: u8, y: u8) -> u8 {\n" ++
  "    let above: u8 = crate::available(x, y);\n" ++
  "    let below: u8 = crate::shortfall(x, y);\n" ++
  "    crate::credit(above, below)\n}\n"

/-- The external claim contains only exact source bindings and behavior.
    No contract or intermediate proof remains a premise. -/
def System (top provider left right finish : String) (f : R0.Function) : Prop :=
  render = top ∧ f.render = provider ∧ A2.available.render = left ∧ A2.shortfall.render = right ∧
  Sources.credit.render = finish ∧
  R0.Behavior (combine (A2.available.exec f) (A2.shortfall.exec f) (R0.Executes Sources.credit)) distance

theorem assemble (top provider left right finish : String) (f : R0.Function)
    (binding : render = top)
    (base : R0.Guarantee provider f A2.v1)
    (a : A2.Linked left A2.available f A2.availableSpec)
    (b : A2.Linked right A2.shortfall f A2.shortfallSpec)
    (c : R0.Guarantee finish Sources.credit Fixtures.credit)
    (compatibility : Refines (totalContract Fixtures.credit) exactSum)
    (wiring : Connects A2.availableSpec A2.shortfallSpec exactSum distance) :
    System top provider left right finish f :=
  ⟨binding, base.1, a.1, b.1, c.1, compose a.2 b.2 (compatibility.use (fromBehavior c.2)) wiring⟩

end A3
