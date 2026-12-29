import A1Entries
import SourceClaims

namespace A2

abbrev Spec := Nat → Nat → Nat

/-- Resolved direct tail calls. The two slots may be exchanged or repeated. -/
structure Call where
  name : String
  left : Fin 2
  right : Fin 2

def arg {α : Type} (i : Fin 2) (x y : α) : α := if i.val = 0 then x else y

def Call.render (c : Call) : String :=
  "pub fn " ++ c.name ++ "(x: u8, y: u8) -> u8 {\n    crate::adjust(" ++
    arg c.left "x" "y" ++ ", " ++ arg c.right "x" "y" ++ ")\n}\n"

def Call.exec (c : Call) (f : R0.Function) (x y : M0.Byte) :=
  R0.Executes f (arg c.left x y) (arg c.right x y)

def Call.applySpec (c : Call) (s : Spec) : Spec :=
  fun x y => s (arg c.left x y) (arg c.right x y)

/-- Total deterministic contracts with identical byte domains and empty traces.
    No requirement on mathematical values outside the domain. -/
def Compatible (offered required : Spec) : Prop :=
  ∀ x y : M0.Byte, offered x.val y.val = required x.val y.val

theorem adapt (text : String) (f : R0.Function) (offered required : Spec)
    (h : R0.Guarantee text f offered) (agreement : Compatible offered required) :
    R0.Guarantee text f required := by
  refine ⟨h.1, ?_⟩
  intro x y
  obtain ⟨v, value, observations⟩ := h.2 x y
  exact ⟨v, value.trans (agreement x y), observations⟩

def Linked (text : String) (c : Call) (f : R0.Function) (required : Spec) : Prop :=
  c.render = text ∧ R0.Behavior (c.exec f) required

theorem link (provider : String) (f : R0.Function) (s : Spec) (text : String) (c : Call)
    (h : R0.Guarantee provider f s) (source : c.render = text) :
    Linked text c f (c.applySpec s) := by
  refine ⟨source, ?_⟩
  intro x y
  have slot (i : Fin 2) : (arg i x y).val = arg i x.val y.val := by
    unfold arg
    split <;> rfl
  obtain ⟨v, value, observations⟩ := h.2 (arg c.left x y) (arg c.right x y)
  rw [slot c.left, slot c.right] at value
  exact ⟨v, value, observations⟩

def strictUnit : R0.Function := ⟨"strict", "x", "y",
  .tail (.branch (.use 0) (.use 1) (.minus (.use 0) (.use 1)) (.literal 0))⟩

def replacement : A1.Entry :=
  ⟨strictUnit, strictUnit.body.lower, Fixtures.remaining, ⟨⟨5, 2, 3⟩, ⟨2, 2, 0⟩⟩⟩

def available : Call := ⟨"available", 0, 1⟩
def shortfall : Call := ⟨"shortfall", 1, 0⟩

def v1 : Spec := Fixtures.remaining
def v2 : Spec := fun x y => if y > x then 0 else x - y

theorem unchanged : Compatible v1 v1 := fun _ _ => rfl

theorem upgrade : Compatible v1 v2 := by
  intro x y
  unfold v1 Fixtures.remaining v2
  cases Nat.decLt x.val y.val with
  | isTrue h =>
    rw [ite_eq_left h]
    exact Nat.sub_eq_zero_of_le (Nat.le_of_lt h)
  | isFalse h => rw [ite_eq_right h]

theorem restore : Compatible v2 v1 := fun x y => (upgrade x y).symm

-- Caller requirements stay fixed across provider and import revisions.
def availableSpec : Spec := fun x y => x - y
def shortfallSpec : Spec := fun x y => y - x

end A2
