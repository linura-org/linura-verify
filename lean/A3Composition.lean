import A2Contracts

namespace A3
open M0

abbrev Observation := Outcome → List String → Prop
abbrev Component := Byte → Byte → Observation

structure Contract where
  pre : Byte → Byte → Prop
  post : Byte → Byte → Observation

/-- Every required call must remain legal. Every allowed result and trace on
    such a call must satisfy the caller, including fault observations. -/
structure Refines (offered required : Contract) : Prop where
  accepts : ∀ x y, required.pre x y → offered.pre x y
  preserves : ∀ x y, required.pre x y → ∀ r t, offered.post x y r t → required.post x y r t

theorem Refines.trans {a b c : Contract} (ab : Refines a b) (bc : Refines b c) :
    Refines a c :=
  ⟨fun x y h => ab.accepts x y (bc.accepts x y h),
   fun x y h r t step => bc.preserves x y h r t (ab.preserves x y (bc.accepts x y h) r t step)⟩

/-- Progress is an obligation even if the postcondition holds vacuously. -/
def Meets (f : Component) (c : Contract) : Prop :=
  ∀ x y, c.pre x y → (∃ r t, f x y r t) ∧ ∀ r t, f x y r t → c.post x y r t

theorem Refines.use {offered required : Contract} {f : Component}
    (edge : Refines offered required) (proof : Meets f offered) : Meets f required := by
  intro x y h
  obtain ⟨progress, valid⟩ := proof x y (edge.accepts x y h)
  exact ⟨progress, fun r t step => edge.preserves x y h r t (valid r t step)⟩

def Yields (n : Nat) (r : Outcome) (t : List String) : Prop :=
  ∃ v : Byte, v.val = n ∧ r = .ok v ∧ t = []

def totalContract (s : A2.Spec) : Contract :=
  ⟨fun _ _ => True, fun x y => Yields (s x.val y.val)⟩

theorem fromBehavior {f : Component} {s : A2.Spec} (proof : R0.Behavior f s) :
    Meets f (totalContract s) := by
  intro x y _
  obtain ⟨v, value, obs⟩ := proof x y
  exact ⟨⟨.ok v, [], (obs _ _).mpr ⟨rfl, rfl⟩⟩, fun r t step => ⟨v, value, (obs r t).mp step⟩⟩

/-- Evaluate in order, stop on a fault and keep both trace fragments. -/
def chain (first : Observation) (next : Byte → Observation) (r : Outcome) (t : List String) : Prop :=
  (∃ fault, first (.error fault) t ∧ r = .error fault) ∨
  ∃ v before after, first (.ok v) before ∧ next v r after ∧ t = before ++ after

theorem chain_ok {first : Observation} {v : Byte}
    (obs : ∀ r t, first r t ↔ r = .ok v ∧ t = [])
    (next : Byte → Observation) (r : Outcome) (t : List String) :
    chain first next r t ↔ next v r t := by
  constructor
  · rintro (⟨fault, failed, _⟩ | ⟨w, before, after, ran, rest, rfl⟩)
    · cases ((obs _ _).mp failed).1
    · obtain ⟨same, rfl⟩ := (obs _ _).mp ran
      cases Except.ok.inj same
      exact rest
  · intro rest
    exact .inr ⟨v, [], t, (obs _ _).mpr ⟨rfl, rfl⟩, rest, rfl⟩

def combine (left right finish : Component) : Component :=
  fun x y => chain (left x y) fun a => chain (right x y) (finish a)

/-- Both intermediate results are established independently of the final
    call. The caller must justify its input domain and the external goal. -/
def Connects (left right : A2.Spec) (required : Contract) (goal : A2.Spec) : Prop :=
  ∀ x y a b : Byte, a.val = left x.val y.val → b.val = right x.val y.val →
    required.pre a b ∧ ∀ r t, required.post a b r t → Yields (goal x.val y.val) r t

theorem compose {l r f : Component} {a b goal : A2.Spec} {required : Contract}
    (left : R0.Behavior l a) (right : R0.Behavior r b) (finish : Meets f required)
    (edges : Connects a b required goal) : R0.Behavior (combine l r f) goal := by
  intro x y
  obtain ⟨u, hu, first⟩ := left x y
  obtain ⟨v, hv, second⟩ := right x y
  obtain ⟨ready, sufficient⟩ := edges x y u v hu hv
  obtain ⟨⟨result, events, ran⟩, valid⟩ := finish u v ready
  obtain ⟨w, value, rfl, rfl⟩ := sufficient _ _ (valid _ _ ran)
  refine ⟨w, value, ?_⟩
  intro out trace
  unfold combine
  rw [chain_ok first, chain_ok second]
  constructor
  · intro other
    obtain ⟨w', value', same, empty⟩ := sufficient _ _ (valid _ _ other)
    have eq : w' = w := Fin.ext (value'.trans value.symm)
    exact ⟨same.trans (congrArg Except.ok eq), empty⟩
  · rintro ⟨rfl, rfl⟩
    exact ran

end A3
