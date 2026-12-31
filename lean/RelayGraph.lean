import Relay
import A3Integration

namespace A3.Relay
open M0 F2

def low : A2.Spec := fun x y => x - (x - y)
def high : A2.Spec := fun x y => y + (x - y)

theorem bounded (x y : Byte) : high x.val y.val ≤ 255 := by
  unfold high
  cases Nat.le_total y.val x.val with
  | inl h => rw [Nat.add_sub_of_le h]; exact Nat.le_of_lt_succ x.isLt
  | inr h => rw [Nat.sub_eq_zero_of_le h]; exact Nat.le_of_lt_succ y.isLt

theorem spread (x y : Nat) : high x y - low x y = distance x y := by
  unfold high low distance
  cases Nat.decLt y x with
  | isTrue h =>
    have le := Nat.le_of_lt h
    rw [ite_eq_left h, Nat.add_sub_of_le le, Nat.sub_sub_self le]
  | isFalse h =>
    rw [ite_eq_right h, Nat.sub_eq_zero_of_le (Nat.le_of_not_gt h)]
    rfl

def providers : Source 3 :=
  .leaf (.leaf (.leaf .empty Sources.remaining) A2.strictUnit) Sources.credit

def promises : Offers 3 :=
  append (append (append Fin.elim0 (totalContract A2.v1)) (totalContract A2.v1))
    (totalContract Fixtures.credit)

def minimumBody : F2.Body Slots 3 2 := .call 0 (0,1) (.tail 1 (0,2))
def maximumBody (joiner : Fin 4) : F2.Body Slots 4 2 := .call 0 (0,1) (.tail joiner (1,2))
def spreadBody (subtract : Fin 5) : F2.Body Slots 5 2 :=
  .call 4 (0,1) (.call 3 (0,1) (.tail subtract (2,3)))

def graph (joiner : Fin 4) (subtract : Fin 5) : Source 6 :=
  .link (.link (.link providers minimumBody) (maximumBody joiner)) (spreadBody subtract)

def middle (upper : A2.Spec) : Offers 5 :=
  append (append promises (totalContract low)) (totalContract upper)

def contracts (upper goal : A2.Spec) : Offers 6 := append (middle upper) (totalContract goal)

theorem connect (localProofs : Linked providers promises) (joiner : Fin 4) (subtract : Fin 5)
    (upper goal : A2.Spec)
    (intermediate : ∀ x y, Route (append promises (totalContract low)) (maximumBody joiner)
      (fun i => A2.arg i x y) (Yields (upper x.val y.val)))
    (compatible : Refines (middle upper subtract) (totalContract A2.v1))
    (endToEnd : ∀ x y, upper x y - low x y = goal x y) :
    Linked (graph joiner subtract) (contracts upper goal) := by
  refine .link (.link (.link localProofs ?_) (fun x y _ => intermediate x y)) ?_
  · intro x y _
    apply call A2.v1 (same _)
    intro v hv
    apply finish A2.v1 (same _)
    change v.val = x.val - y.val at hv
    change x.val - v.val = low x.val y.val
    rw [hv]
    rfl
  · intro x y _
    apply call upper (same _)
    intro a ha
    apply call low (same _)
    intro b hb
    apply finish A2.v1 compatible
    change a.val = upper x.val y.val at ha
    change b.val = low x.val y.val at hb
    change a.val - b.val = goal x.val y.val
    rw [ha, hb, endToEnd]

theorem maximum (edge : Refines (totalContract Fixtures.credit) exactSum) (x y : Byte) :
    Route (append promises (totalContract low)) (maximumBody 2)
      (fun i => A2.arg i x y) (Yields (high x.val y.val)) := by
  apply call A2.v1 (same _)
  intro v hv
  change v.val = x.val - y.val at hv
  refine ⟨_, edge, ?_, ?_⟩
  · change y.val + v.val ≤ 255
    rw [hv]
    exact bounded x y
  · intro r t step
    change Yields (y.val + v.val) r t at step
    rw [hv] at step
    exact step

def changed : A2.Spec := fun x y => y - (x - y)
def altered : A2.Spec := fun x y => changed x y - low x y

theorem rerouted (x y : Byte) :
    Route (append promises (totalContract low)) (maximumBody 1)
      (fun i => A2.arg i x y) (Yields (changed x.val y.val)) := by
  apply call A2.v1 (same _)
  intro v hv
  apply finish A2.v1 (same _)
  change v.val = x.val - y.val at hv
  change y.val - v.val = changed x.val y.val
  rw [hv]
  rfl

def target (g : Source 6) (i : Fin 6) := steps (run (compile g) i)
def image (g : Source 6) := "Relay/v1\n" ++ F2.render (compile g)
def candidate := graph 1 0

/-- All six entries still satisfy their actual local contracts. The
    original upper bound computation and the external distance do not. -/
structure Failure : Prop where
  localClaims : Linked candidate (contracts changed altered)
  reached : target candidate 0 8 5 (.ok 3) [] ∧ target candidate 3 8 5 (.ok 5) []
  legal : exactSum.pre 5 3
  supplied : target candidate 1 5 3 (.ok 2) []
  incompatible : ¬ Refines (totalContract A2.v1) exactSum
  middleResult : target candidate 4 8 5 (.ok 2) []
  middleFailure : ¬ R0.Behavior (target candidate 4) high
  actual : target candidate 5 8 5 (.ok 0) []
  refuted : ¬ R0.Behavior (target candidate 5) distance
  sourceRefuted : ¬ R0.Behavior (interpret candidate 5) distance

private theorem refute {f : Component} {s : A2.Spec} {x y v : Byte}
    (ran : f x y (.ok v) []) (wrong : v.val ≠ s x.val y.val) : ¬ R0.Behavior f s := by
  intro valid
  obtain ⟨_, value, obs⟩ := valid x y
  exact wrong ((congrArg Fin.val (Except.ok.inj ((obs _ _).mp ran).1)).trans value)

theorem failure (parts : Linked providers promises) : Failure := by
  have checks : Linked candidate (contracts changed altered) :=
    connect parts 1 0 changed altered rerouted (same _) (fun _ _ => rfl)
  have legal : exactSum.pre 5 3 := (by decide : 5 + 3 ≤ (255 : Nat))
  have supplied := Integration.returns (behavior (spec := A2.v1) (checks.target 1)) 5 3 2 rfl
  have mid := Integration.returns (behavior (spec := changed) (checks.target 4)) 8 5 2 rfl
  have actual := Integration.returns (behavior (spec := altered) (checks.target 5)) 8 5 0 rfl
  have diff := Integration.returns (behavior (spec := A2.v1) (checks.target 0)) 8 5 3 rfl
  have lower := Integration.returns (behavior (spec := low) (checks.target 3)) 8 5 5 rfl
  have wrong : (0 : Byte).val ≠ distance (8 : Byte).val (5 : Byte).val := by decide
  refine ⟨checks, ⟨diff, lower⟩, legal, supplied, ?_, mid,
    refute mid (by decide), actual, refute actual wrong, refute ((preserves candidate 5 _ _ _ _).mp actual) wrong⟩
  intro edge
  have post := (checks.target 1 5 3 True.intro).2 _ _ supplied
  obtain ⟨_, value, sameResult, _⟩ := edge.preserves 5 3 legal _ _ post
  have impossible : (2 : Nat) = 8 := (congrArg Fin.val (Except.ok.inj sameResult)).trans value
  cases impossible

structure Locals (remaining strict credit : String) : Prop where
  debit : R0.Guarantee remaining Sources.remaining A2.v1
  alternate : R0.Guarantee strict A2.strictUnit A2.v1
  add : R0.Guarantee credit Sources.credit Fixtures.credit

structure Delivered (g : Source 6) : Prop where
  linked : Linked g (contracts high distance)
  source : R0.Behavior (interpret g 5) distance
  external : R0.Behavior (target g 5) distance

private theorem deliver {g} (h : Linked g (contracts high distance)) : Delivered g :=
  ⟨h, behavior (h.source 5), behavior (h.target 5)⟩

structure Comparison (remaining strict credit original replacement broken : String) : Prop where
  locals : Locals remaining strict credit
  images : image (graph 2 0) = original ∧ image (graph 2 1) = replacement ∧ image candidate = broken
  first : Delivered (graph 2 0)
  second : Delivered (graph 2 1)
  counterexample : Failure
  restored : target (graph 2 0) 4 8 5 (.ok 8) [] ∧ target (graph 2 0) 5 8 5 (.ok 3) []

theorem compare (remaining strict credit original replacement broken : String)
    (locals : Locals remaining strict credit)
    (edge : Refines (totalContract Fixtures.credit) exactSum)
    (one : image (graph 2 0) = original) (two : image (graph 2 1) = replacement)
    (three : image candidate = broken) :
    Comparison remaining strict credit original replacement broken := by
  have base : Linked providers promises := .leaf (.leaf (.leaf .empty
    (fromBehavior locals.debit.2)) (fromBehavior locals.alternate.2)) (fromBehavior locals.add.2)
  have first := connect base 2 0 high distance (maximum edge) (same _) spread
  have second := connect base 2 1 high distance (maximum edge) (same _) spread
  exact ⟨locals, ⟨one,two,three⟩, deliver first, deliver second, failure base,
    Integration.returns (behavior (spec := high) (first.target 4)) 8 5 8 rfl,
    Integration.returns (behavior (spec := distance) (first.target 5)) 8 5 3 rfl⟩

end A3.Relay
